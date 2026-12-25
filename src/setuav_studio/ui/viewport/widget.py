from __future__ import annotations

import logging
import math
from array import array
from collections.abc import Callable, Hashable
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QImage,
    QMatrix4x4,
    QPalette,
    QSurfaceFormat,
    QVector3D,
    QVector4D,
)
from PySide6.QtOpenGL import (
    QOpenGLBuffer,
    QOpenGLFramebufferObject,
    QOpenGLFramebufferObjectFormat,
    QOpenGLFunctions_3_3_Core,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLVertexArrayObject,
)
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QLabel, QVBoxLayout

from setuav_studio.model.appearance import DEFAULT_COMPONENT_COLOR, hex_to_rgb
from setuav_studio.scene.primitives import Point3D, VisualPrimitive
from setuav_studio.scene.scene_object import SceneObject

from .constants import (
    FACE_COLORED,
    FACE_MONOCHROME,
    FACE_TRANSPARENT,
    WIRE_FEATURE,
    WIRE_FULL,
)
from .mesh import (
    PickMesh,
    build_envelope_wire_vertices,
    build_primitive_annotation_vertices,
    build_primitive_highlight_vertices,
    build_primitive_solid_vertices,
    build_primitive_wire_vertices,
    build_section_ring_vertices,
    hit_test_scene,
)

logger = logging.getLogger(__name__)


def _color_rgb(color: str) -> tuple[float, float, float]:
    from PySide6.QtGui import QColor

    value = QColor(color)
    return value.redF(), value.greenF(), value.blueF()


def _float_bytes(values: list[float]) -> bytes:
    """``values`` as the float32 bytes a vertex buffer takes."""
    return array("f", values).tobytes()


WIREFRAME = "wireframe"
SOLID = "solid"
SOLID_WIRE = "solid+wire"

_GL_COLOR_BUFFER_BIT = 0x00004000
_GL_DEPTH_BUFFER_BIT = 0x00000100
_GL_DEPTH_TEST = 0x0B71
_GL_LEQUAL = 0x0203
_GL_LESS = 0x0201
# Lines are drawn this many pixels' width towards the camera (see _line_depth_bias).
_LINE_DEPTH_BIAS_PX = 0.6
_GL_FLOAT = 0x1406
_FLOAT_SIZE = 4
_GL_LINES = 0x0001
_GL_TRIANGLES = 0x0004
_GL_BLEND = 0x0BE2
_GL_SRC_ALPHA = 0x0302
_GL_ONE_MINUS_SRC_ALPHA = 0x0303
_GL_ZERO = 0
_GL_ONE = 1
_GL_MULTISAMPLE = 0x809D

_WIRE_VERTEX_SHADER = """
#version 330 core
layout(location = 0) in vec3 position;
layout(location = 1) in vec3 color;
uniform mat4 mvp;
out vec3 vertexColor;
void main() {
    gl_Position = mvp * vec4(position, 1.0);
    vertexColor = color;
}
"""

_WIRE_FRAGMENT_SHADER = """
#version 330 core
in vec3 vertexColor;
uniform float alpha;
out vec4 fragmentColor;
void main() {
    fragmentColor = vec4(vertexColor, alpha);
}
"""

_AA_LINE_VERTEX_SHADER = """
#version 330 core
layout(location = 0) in vec3 position;
layout(location = 1) in vec3 color;
uniform mat4 mvp;
out vec3 vColor;
void main() {
    gl_Position = mvp * vec4(position, 1.0);
    vColor = color;
}
"""

_AA_LINE_GEOMETRY_SHADER = """
#version 330 core
layout(lines) in;
layout(triangle_strip, max_vertices = 4) out;

in vec3 vColor[];
uniform vec2 viewportSize;
uniform float lineWidth;
uniform float feather;
uniform float depthBias;

out float gDist;
out vec3 gColor;

void main() {
    vec4 p0 = gl_in[0].gl_Position;
    vec4 p1 = gl_in[1].gl_Position;
    vec3 c0 = vColor[0];
    vec3 c1 = vColor[1];

    const float wEps = 0.001;
    if (p0.w <= wEps && p1.w <= wEps) {
        return;
    }
    if (p0.w <= wEps) {
        float t = (wEps - p0.w) / (p1.w - p0.w);
        p0 = mix(p0, p1, t);
        c0 = mix(c0, c1, t);
    } else if (p1.w <= wEps) {
        float t = (wEps - p1.w) / (p0.w - p1.w);
        p1 = mix(p1, p0, t);
        c1 = mix(c1, c0, t);
    }

    vec2 halfVp = max(viewportSize * 0.5, vec2(1.0));
    vec2 s0 = (p0.xy / p0.w) * halfVp;
    vec2 s1 = (p1.xy / p1.w) * halfVp;
    vec2 delta = s1 - s0;
    float segLen = length(delta);
    if (segLen < 1e-4) {
        return;
    }

    vec2 dir = delta / segLen;
    vec2 perp = vec2(-dir.y, dir.x);
    float halfExt = 0.5 * (lineWidth + feather);
    float capExt = 0.25 * lineWidth;

    vec2 ndcPerp = (perp * halfExt) / halfVp;
    vec2 ndcCap = (dir * capExt) / halfVp;

    vec4 q0 = p0;
    q0.xy -= ndcCap * p0.w;
    q0.z -= depthBias;
    vec4 q1 = p1;
    q1.xy += ndcCap * p1.w;
    q1.z -= depthBias;

    vec2 off0 = ndcPerp * q0.w;
    vec2 off1 = ndcPerp * q1.w;

    gl_Position = vec4(q0.xy - off0, q0.z, q0.w);
    gDist = -halfExt;
    gColor = c0;
    EmitVertex();

    gl_Position = vec4(q0.xy + off0, q0.z, q0.w);
    gDist = halfExt;
    gColor = c0;
    EmitVertex();

    gl_Position = vec4(q1.xy - off1, q1.z, q1.w);
    gDist = -halfExt;
    gColor = c1;
    EmitVertex();

    gl_Position = vec4(q1.xy + off1, q1.z, q1.w);
    gDist = halfExt;
    gColor = c1;
    EmitVertex();

    EndPrimitive();
}
"""

_AA_LINE_FRAGMENT_SHADER = """
#version 330 core
in float gDist;
in vec3 gColor;
uniform float alpha;
uniform float lineWidth;
uniform float feather;
out vec4 fragmentColor;
void main() {
    float d = abs(gDist);
    float halfCore = 0.5 * lineWidth;
    float halfFeather = 0.5 * feather;
    float coverage = 1.0 - smoothstep(
        max(halfCore - halfFeather, 0.0),
        halfCore + halfFeather,
        d
    );
    float finalAlpha = alpha * coverage;
    if (finalAlpha < 0.005) {
        discard;
    }
    fragmentColor = vec4(gColor, finalAlpha);
}
"""

_SOLID_VERTEX_SHADER = """
#version 330 core
layout(location = 0) in vec3 position;
layout(location = 1) in vec3 normal;
layout(location = 2) in vec3 color;

uniform mat4 mvp;
uniform mat4 view;

out vec3 fragNormalView;
out vec3 fragPosView;
out vec3 vertexColor;

void main() {
    gl_Position = mvp * vec4(position, 1.0);
    vec4 viewPos = view * vec4(position, 1.0);
    fragPosView = viewPos.xyz;
    fragNormalView = mat3(view) * normal;
    vertexColor = color;
}
"""

_SOLID_FRAGMENT_SHADER = """
#version 330 core
in vec3 fragNormalView;
in vec3 fragPosView;
in vec3 vertexColor;

uniform float alpha;
uniform int isOrtho;

out vec4 fragmentColor;

void main() {
    vec3 N = normalize(fragNormalView);
    vec3 V = (isOrtho != 0) ? vec3(0.0, 0.0, 1.0) : normalize(-fragPosView);

    // Double-sided lighting: flip normal if viewing back face
    if (dot(N, V) < 0.0) {
        N = -N;
    }

    // CAD Studio 3-Point Lighting in View Space:
    // 1. Key Light: Upper-Right-Front (primary contour definition)
    vec3 keyDir = normalize(vec3(0.40, 0.65, 0.65));
    float diffKey = max(dot(N, keyDir), 0.0);
    vec3 H_key = normalize(keyDir + V);
    float specKey = pow(max(dot(N, H_key), 0.0), 32.0) * 0.16;

    // 2. Fill Light: Lower-Left-Front (softens underside/shadows)
    vec3 fillDir = normalize(vec3(-0.55, -0.35, 0.50));
    float diffFill = max(dot(N, fillDir), 0.0);

    // 3. Back / Rim Light: Top-Rear (aerodynamic silhouette separation)
    vec3 backDir = normalize(vec3(-0.25, 0.75, -0.60));
    float diffBack = max(dot(N, backDir), 0.0);

    // 4. Subtle Fresnel Rim (highlights curvature boundaries and leading edges)
    float nDotV = max(dot(N, V), 0.0);
    float fresnel = pow(1.0 - nDotV, 3.0) * 0.16;

    // Balanced ambient light
    vec3 ambient = vec3(0.38);
    vec3 diffuseLight = ambient + (diffKey * 0.42) + (diffFill * 0.16) + (diffBack * 0.10);

    vec3 shaded = vertexColor * diffuseLight + vec3(specKey + fresnel);
    fragmentColor = vec4(shaded, alpha);
}
"""


def _add_reference_line(vertices: list[float], start, end, color) -> None:
    vertices.extend((*start, *color, *end, *color))


# Gap between the lowest point of the model and the reference grid.
_GRID_CLEARANCE_MM = 20.0
# How far the minor and major grid lines move from the background toward the text color.
_GRID_MINOR_MIX = 0.08
_GRID_MAJOR_MIX = 0.18


def _grid_colors() -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Minor and major grid line colors, blended from the theme's background and text."""
    from PySide6.QtGui import QColor

    from setuav_studio.ui.style.theme import tokens

    colors = tokens()
    background, text = QColor(colors["viewer"]), QColor(colors["text"])

    def mix(amount: float) -> tuple[float, float, float]:
        return (
            background.redF() + (text.redF() - background.redF()) * amount,
            background.greenF() + (text.greenF() - background.greenF()) * amount,
            background.blueF() + (text.blueF() - background.blueF()) * amount,
        )

    return mix(_GRID_MINOR_MIX), mix(_GRID_MAJOR_MIX)


def _cross(left: Point3D, right: Point3D) -> Point3D:
    return (
        left[1] * right[2] - left[2] * right[1],
        left[2] * right[0] - left[0] * right[2],
        left[0] * right[1] - left[1] * right[0],
    )


@dataclass(frozen=True, slots=True)
class _WireShader:
    """Linked line shader and its uniform locations."""

    program: QOpenGLShaderProgram
    mvp: int
    alpha: int

    @classmethod
    def from_program(cls, program: QOpenGLShaderProgram) -> _WireShader:
        return cls(
            program=program,
            mvp=program.uniformLocation("mvp"),
            alpha=program.uniformLocation("alpha"),
        )


@dataclass(frozen=True, slots=True)
class _AALineShader:
    """Linked screen-space anti-aliased line shader and its uniform locations."""

    program: QOpenGLShaderProgram
    mvp: int
    viewport_size: int
    line_width: int
    feather: int
    alpha: int
    depth_bias: int

    @classmethod
    def from_program(cls, program: QOpenGLShaderProgram) -> _AALineShader:
        return cls(
            program=program,
            mvp=program.uniformLocation("mvp"),
            viewport_size=program.uniformLocation("viewportSize"),
            line_width=program.uniformLocation("lineWidth"),
            feather=program.uniformLocation("feather"),
            alpha=program.uniformLocation("alpha"),
            depth_bias=program.uniformLocation("depthBias"),
        )


@dataclass(frozen=True, slots=True)
class _SolidShader:
    """Linked shaded-surface shader and its uniform locations."""

    program: QOpenGLShaderProgram
    mvp: int
    view: int
    is_ortho: int
    alpha: int

    @classmethod
    def from_program(cls, program: QOpenGLShaderProgram) -> _SolidShader:
        return cls(
            program=program,
            mvp=program.uniformLocation("mvp"),
            view=program.uniformLocation("view"),
            is_ortho=program.uniformLocation("isOrtho"),
            alpha=program.uniformLocation("alpha"),
        )


@dataclass(frozen=True, slots=True)
class _GLResources:
    """OpenGL function table and shaders that belong to the current context."""

    functions: QOpenGLFunctions_3_3_Core
    wire: _WireShader
    aa_line: _AALineShader
    solid: _SolidShader


class OpenGLViewer(QOpenGLWidget):
    componentPicked = Signal(object)
    viewChanged = Signal(float, float)

    def __init__(self, parent=None) -> None:
        surface_format = QSurfaceFormat.defaultFormat()
        surface_format.setDepthBufferSize(24)
        surface_format.setStencilBufferSize(8)
        surface_format.setAlphaBufferSize(0)
        surface_format.setSamples(8)
        super().__init__(parent)
        self.setFormat(surface_format)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._initialization_error: str | None = None
        # Says why there is no 3D view. A widget of its own, as what cannot draw the
        # scene with OpenGL cannot be relied on to draw a text with it.
        self._error_label = QLabel(self)
        self._error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._error_label.setWordWrap(True)
        self._error_label.setMargin(24)
        self._error_label.setAutoFillBackground(True)
        self._error_label.setBackgroundRole(QPalette.ColorRole.Base)
        self._error_label.setForegroundRole(QPalette.ColorRole.Text)
        self._error_label.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._error_label)
        self._mesh_dirty = True

        self._gl: _GLResources | None = None
        self._grid_vao = QOpenGLVertexArrayObject()
        self._grid_vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._axis_vao = QOpenGLVertexArrayObject()
        self._axis_vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._highlight_vao = QOpenGLVertexArrayObject()
        self._highlight_vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._section_ring_vao = QOpenGLVertexArrayObject()
        self._section_ring_vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._envelope_vao = QOpenGLVertexArrayObject()
        self._envelope_vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._primitive_solid_vao = QOpenGLVertexArrayObject()
        self._primitive_solid_vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._primitive_wire_vao = QOpenGLVertexArrayObject()
        self._primitive_wire_vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._primitive_annotation_vao = QOpenGLVertexArrayObject()
        self._primitive_annotation_vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._on_top_vao = QOpenGLVertexArrayObject()
        self._on_top_vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._grid_count = 0
        self._axis_count = 0
        self._highlight_count = 0
        self._section_ring_count = 0
        self._envelope_count = 0
        self._primitive_solid_count = 0
        self._primitive_wire_count = 0
        self._primitive_annotation_count = 0
        self._on_top_count = 0
        self._overlays: dict[str, list[VisualPrimitive]] = {}
        self._on_top_overlays: set[str] = set()
        self._scene_objects: dict[str, SceneObject] = {}
        # Color of each project component, for the surfaces of the objects drawing it.
        self._component_colors: dict[str, tuple[float, float, float]] = {}
        # Vertices built for a scene object or an overlay, keyed by (kind, id): the
        # primitives they were built from, the drawing parameters, and the vertices.
        # Primitives are immutable, so equal primitives give equal vertices: a
        # selection, a hover or an edit of another component reuses the
        # tessellated model instead of rebuilding it.
        # The vertices are kept as the float32 bytes the buffers take, so an
        # upload only joins them.
        self._mesh_cache: dict[
            tuple[str, str], tuple[tuple[VisualPrimitive, ...], Hashable, bytes]
        ] = {}
        # What the mouse picks of each scene object, made when it is first looked for.
        self._pick_meshes: dict[str, PickMesh] = {}
        self._grid_z: float | None = None
        self._show_solid = True
        self._show_wireframe = True
        self._wire_mode = WIRE_FEATURE
        self._show_grid = True
        self._mode = SOLID_WIRE
        self._face_style = FACE_COLORED
        self._transparent = False
        # Aircraft inspection benefits from a distortion-free technical
        # view: parallel edges stay parallel and front/rear dimensions remain
        # visually comparable while orbiting the model.
        self._orthographic = True
        self._selected_component_id: str | None = None
        self._hovered_component_id: str | None = None
        self._section_selection: tuple[str, int, int] | None = None
        self._section_color: tuple[float, float, float] | str | None = None
        self._selected_envelope_component_id: str | None = None

        self._azimuth = 30.0
        self._elevation = 20.0
        self._distance = 1500.0
        self._target = QVector3D(400.0, 0.0, 0.0)
        self._last_mouse = QPoint()
        self._press_position = QPoint()
        self._press_button = Qt.MouseButton.NoButton

    def initializeGL(self) -> None:
        try:
            functions = QOpenGLFunctions_3_3_Core()
            if not functions.initializeOpenGLFunctions():
                raise RuntimeError("OpenGL 3.3 functions are unavailable")
            functions.glClearColor(0.12, 0.12, 0.12, 1.0)
            functions.glEnable(_GL_DEPTH_TEST)
            functions.glEnable(_GL_MULTISAMPLE)
            functions.glLineWidth(1.0)

            wire_program = self._create_program(
                _WIRE_VERTEX_SHADER,
                _WIRE_FRAGMENT_SHADER,
            )
            aa_line_program = self._create_program(
                _AA_LINE_VERTEX_SHADER,
                _AA_LINE_FRAGMENT_SHADER,
                _AA_LINE_GEOMETRY_SHADER,
            )
            solid_program = self._create_program(
                _SOLID_VERTEX_SHADER,
                _SOLID_FRAGMENT_SHADER,
            )
            for vao, vbo in (
                (self._grid_vao, self._grid_vbo),
                (self._axis_vao, self._axis_vbo),
                (self._highlight_vao, self._highlight_vbo),
                (self._section_ring_vao, self._section_ring_vbo),
                (self._envelope_vao, self._envelope_vbo),
                (self._primitive_wire_vao, self._primitive_wire_vbo),
                (self._primitive_annotation_vao, self._primitive_annotation_vbo),
                (self._on_top_vao, self._on_top_vbo),
            ):
                self._setup_buffer(vao, vbo, wire_program, 6, ((0, 0, 3), (1, 3, 3)))
            self._setup_buffer(
                self._primitive_solid_vao,
                self._primitive_solid_vbo,
                solid_program,
                9,
                ((0, 0, 3), (1, 3, 3), (2, 6, 3)),
            )
            self._upload_meshes()
            self._gl = _GLResources(
                functions=functions,
                wire=_WireShader.from_program(wire_program),
                aa_line=_AALineShader.from_program(aa_line_program),
                solid=_SolidShader.from_program(solid_program),
            )
            self._mesh_dirty = False
            self._initialization_error = None
            context = self.context()
            if context is not None:
                context.aboutToBeDestroyed.connect(self._release_resources)
        except Exception as exc:
            self._gl = None
            self._initialization_error = str(exc)
            logger.exception("Geometry OpenGL viewer initialization failed")
        QTimer.singleShot(0, self._show_initialization_error)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(250, self._check_context)

    def _check_context(self) -> None:
        if self.isVisible() and not self.isValid() and self._initialization_error is None:
            self._initialization_error = "OpenGL context could not be created"
            logger.error("Geometry OpenGL viewer context is invalid")
            self._show_initialization_error()

    def _show_initialization_error(self) -> None:
        self._error_label.setText(
            "3D viewer could not be initialized.\n"
            f"{self._initialization_error}\n\n"
            "OpenGL 3.3 or newer is required."
        )
        self._error_label.setVisible(self._initialization_error is not None)

    def resizeGL(self, width: int, height: int) -> None:
        if self._gl is not None:
            self._gl.functions.glViewport(0, 0, width, height)

    def paintGL(self) -> None:
        gl = self._gl
        if gl is None:
            return
        if self._mesh_dirty:
            self._upload_meshes()
            self._mesh_dirty = False
        from setuav_studio.ui.style.theme import tokens

        tok = tokens()
        bg_hex = tok["viewer"]
        from PySide6.QtGui import QColor

        qbg = QColor(bg_hex)
        gl.functions.glClearColor(qbg.redF(), qbg.greenF(), qbg.blueF(), 1.0)
        gl.functions.glClear(_GL_COLOR_BUFFER_BIT | _GL_DEPTH_BUFFER_BIT)
        mvp = self._projection() * self._view()

        dpr = max(1.0, float(self.devicePixelRatioF()))
        vp_size = (max(1.0, self.width() * dpr), max(1.0, self.height() * dpr))
        self._draw_grid(gl, mvp, vp_size, dpr)
        self._draw_solid_mesh(gl, mvp)
        self._draw_wire_mesh(gl, mvp, vp_size, dpr)
        self._draw_on_top_lines(gl, mvp, vp_size, dpr)

    def _draw_solid_mesh(self, gl: _GLResources, mvp: QMatrix4x4) -> None:
        if self._show_solid and self._primitive_solid_count > 0:
            self._draw_solid_batch(gl, self._primitive_solid_vao, self._primitive_solid_count, mvp)

    def _draw_solid_batch(
        self,
        gl: _GLResources,
        vao: QOpenGLVertexArrayObject,
        count: int,
        mvp: QMatrix4x4,
    ) -> None:
        functions = gl.functions
        shader = gl.solid
        shader.program.bind()
        shader.program.setUniformValue(shader.mvp, mvp)
        shader.program.setUniformValue(shader.view, self._view())
        functions.glUniform1i(shader.is_ortho, 1 if self._orthographic else 0)
        transparent = self._transparent or (self._face_style == FACE_TRANSPARENT)
        functions.glUniform1f(shader.alpha, 0.35 if transparent else 1.0)
        if transparent:
            functions.glEnable(_GL_BLEND)
            functions.glBlendFuncSeparate(_GL_SRC_ALPHA, _GL_ONE_MINUS_SRC_ALPHA, _GL_ZERO, _GL_ONE)
            functions.glColorMask(True, True, True, False)
            functions.glDepthMask(False)
        vao.bind()
        functions.glDrawArrays(_GL_TRIANGLES, 0, count)
        vao.release()
        shader.program.release()
        if transparent:
            functions.glDepthMask(True)
            functions.glColorMask(True, True, True, True)
            functions.glDisable(_GL_BLEND)

    def _draw_aa_line_batch(
        self,
        gl: _GLResources,
        vao: QOpenGLVertexArrayObject,
        count: int,
        *,
        line_width: float,
        feather: float,
        alpha: float,
    ) -> None:
        functions = gl.functions
        shader = gl.aa_line
        functions.glUniform1f(shader.line_width, line_width)
        functions.glUniform1f(shader.feather, feather)
        functions.glUniform1f(shader.alpha, alpha)
        vao.bind()
        functions.glDrawArrays(_GL_LINES, 0, count)
        vao.release()

    def _draw_wire_mesh(
        self,
        gl: _GLResources,
        mvp: QMatrix4x4,
        vp_size: tuple[float, float],
        dpr: float,
    ) -> None:
        functions = gl.functions
        shader = gl.aa_line
        program = shader.program
        program.bind()
        program.setUniformValue(shader.mvp, mvp)
        functions.glUniform2f(shader.viewport_size, vp_size[0], vp_size[1])
        functions.glUniform1f(shader.depth_bias, self._line_depth_bias(vp_size[1]))
        functions.glEnable(_GL_BLEND)
        functions.glBlendFuncSeparate(
            _GL_SRC_ALPHA, _GL_ONE_MINUS_SRC_ALPHA, _GL_ONE, _GL_ONE_MINUS_SRC_ALPHA
        )
        functions.glDepthMask(False)
        feather = 0.85 * dpr
        if self._show_wireframe and self._primitive_wire_count > 0:
            self._draw_aa_line_batch(
                gl,
                self._primitive_wire_vao,
                self._primitive_wire_count,
                line_width=0.85 * dpr,
                feather=feather,
                alpha=0.85,
            )
        if self._primitive_annotation_count > 0:
            self._draw_aa_line_batch(
                gl,
                self._primitive_annotation_vao,
                self._primitive_annotation_count,
                line_width=0.95 * dpr,
                feather=0.9 * dpr,
                alpha=0.92,
            )
        if self._envelope_count > 0:
            self._draw_aa_line_batch(
                gl,
                self._envelope_vao,
                self._envelope_count,
                line_width=0.9 * dpr,
                feather=feather,
                alpha=0.9,
            )
        if self._highlight_count > 0:
            self._draw_aa_line_batch(
                gl,
                self._highlight_vao,
                self._highlight_count,
                line_width=1.15 * dpr,
                feather=0.9 * dpr,
                alpha=1.0,
            )
        if self._section_ring_count > 0:
            self._draw_aa_line_batch(
                gl,
                self._section_ring_vao,
                self._section_ring_count,
                line_width=1.35 * dpr,
                feather=0.9 * dpr,
                alpha=1.0,
            )
        functions.glDepthMask(True)
        functions.glDisable(_GL_BLEND)
        program.release()

    def _draw_grid(
        self,
        gl: _GLResources,
        mvp: QMatrix4x4,
        vp_size: tuple[float, float],
        dpr: float,
    ) -> None:
        """Draw the reference grid first and without writing depth, so the model
        always covers it."""
        if not self._show_grid or self._grid_count <= 0:
            return
        functions = gl.functions
        shader = gl.aa_line
        program = shader.program
        program.bind()
        program.setUniformValue(shader.mvp, mvp)
        functions.glUniform2f(shader.viewport_size, vp_size[0], vp_size[1])
        functions.glUniform1f(shader.depth_bias, self._line_depth_bias(vp_size[1]))
        functions.glEnable(_GL_BLEND)
        functions.glBlendFuncSeparate(
            _GL_SRC_ALPHA, _GL_ONE_MINUS_SRC_ALPHA, _GL_ONE, _GL_ONE_MINUS_SRC_ALPHA
        )
        functions.glDepthMask(False)
        self._draw_aa_line_batch(
            gl,
            self._grid_vao,
            self._grid_count,
            line_width=0.8 * dpr,
            feather=0.8 * dpr,
            alpha=0.8,
        )
        functions.glDepthMask(True)
        functions.glDisable(_GL_BLEND)
        program.release()

    def _draw_on_top_lines(
        self,
        gl: _GLResources,
        mvp: QMatrix4x4,
        vp_size: tuple[float, float],
        dpr: float,
    ) -> None:
        """Draw the on-top overlay lines without depth testing, over the model."""
        if self._on_top_count <= 0:
            return
        functions = gl.functions
        shader = gl.aa_line
        program = shader.program
        program.bind()
        program.setUniformValue(shader.mvp, mvp)
        functions.glUniform2f(shader.viewport_size, vp_size[0], vp_size[1])
        functions.glUniform1f(shader.depth_bias, self._line_depth_bias(vp_size[1]))
        functions.glDisable(_GL_DEPTH_TEST)
        functions.glEnable(_GL_BLEND)
        functions.glBlendFuncSeparate(
            _GL_SRC_ALPHA, _GL_ONE_MINUS_SRC_ALPHA, _GL_ONE, _GL_ONE_MINUS_SRC_ALPHA
        )
        functions.glDepthMask(False)
        self._draw_aa_line_batch(
            gl,
            self._on_top_vao,
            self._on_top_count,
            line_width=1.1 * dpr,
            feather=0.85 * dpr,
            alpha=1.0,
        )
        functions.glDepthMask(True)
        functions.glDisable(_GL_BLEND)
        functions.glEnable(_GL_DEPTH_TEST)
        program.release()

    def _draw_axis_gizmo(self, gl: _GLResources) -> None:
        if self.width() < 1 or self.height() < 1:
            return
        rotation = self._view()
        rotation.setColumn(3, QVector4D(0.0, 0.0, 0.0, 1.0))
        vertices = self._axis_gizmo_quads(rotation)
        if not vertices:
            return
        size = 160
        margin = 12
        x = margin
        y = margin
        functions = gl.functions
        functions.glViewport(x, y, size, size)
        functions.glDisable(_GL_DEPTH_TEST)
        projection = QMatrix4x4()
        projection.ortho(-1.0, 1.0, -1.0, 1.0, -1.0, 1.0)

        count = self._allocate(self._axis_vbo, _float_bytes(vertices), 6)
        program = gl.wire.program
        program.bind()
        program.setUniformValue(gl.wire.mvp, projection)
        functions.glUniform1f(gl.wire.alpha, 1.0)
        self._axis_vao.bind()
        functions.glDrawArrays(_GL_TRIANGLES, 0, count)
        self._axis_vao.release()
        program.release()

        functions.glEnable(_GL_DEPTH_TEST)
        functions.glViewport(0, 0, self.width(), self.height())

    def set_selected_component(self, component_id: str | None) -> None:
        if self._selected_component_id == component_id:
            return
        self._selected_component_id = component_id
        self._update_gpu_meshes()

    def set_selected_envelope(self, component_id: str | None) -> None:
        if self._selected_envelope_component_id == component_id:
            return
        self._selected_envelope_component_id = component_id
        self._update_gpu_meshes()

    def set_selected_section(
        self,
        component_id: str | None,
        segment_index: int | None = None,
        section_index: int | None = None,
        color: tuple[float, float, float] | str | None = None,
    ) -> None:
        selection: tuple[str, int, int] | None = None
        if component_id is not None and section_index is not None:
            seg = segment_index if segment_index is not None else 0
            selection = (component_id, seg, section_index)
        if self._section_selection == selection and self._section_color == color:
            return
        self._section_selection = selection
        self._section_color = color
        self._update_gpu_meshes()

    def set_show_solid(self, show: bool) -> None:
        self._show_solid = show
        self._sync_mode()
        self.update()

    def set_show_wireframe(self, show: bool) -> None:
        self._show_wireframe = show
        self._sync_mode()
        self.update()

    def wire_mode(self) -> str:
        return self._wire_mode

    def set_wire_mode(self, mode: str) -> None:
        if mode not in {WIRE_FEATURE, WIRE_FULL}:
            raise ValueError(f"Unknown wire mode: {mode}")
        if self._wire_mode == mode:
            return
        self._wire_mode = mode
        self._update_gpu_meshes()

    def set_show_grid(self, show: bool) -> None:
        self._show_grid = show
        self.update()

    def update_theme_style(self) -> None:
        """Queue palette-dependent GPU data for the next valid paint context."""
        self._mesh_cache.clear()
        self._mesh_dirty = True
        self.update()

    def set_transparent(self, transparent: bool) -> None:
        self._transparent = transparent
        self.update()

    def _sync_mode(self) -> None:
        if self._show_solid and self._show_wireframe:
            self._mode = SOLID_WIRE
        elif self._show_solid:
            self._mode = SOLID
        elif self._show_wireframe:
            self._mode = WIREFRAME

    def set_mode(self, mode: str) -> None:
        if mode not in {WIREFRAME, SOLID, SOLID_WIRE}:
            raise ValueError(f"Unknown viewer mode: {mode}")
        self._mode = mode
        self._show_solid = mode in (SOLID, SOLID_WIRE)
        self._show_wireframe = mode in (WIREFRAME, SOLID_WIRE)
        self.update()

    def set_face_style(self, face_style: str) -> None:
        if face_style == FACE_TRANSPARENT:
            self._transparent = True
        elif face_style in {FACE_COLORED, FACE_MONOCHROME}:
            self._face_style = face_style
        else:
            raise ValueError(f"Unknown face style: {face_style}")
        self._update_gpu_meshes()
        self.update()

    def set_view(self, azimuth: float, elevation: float) -> None:
        self._azimuth = azimuth
        self._elevation = max(-89.0, min(89.0, elevation))
        self.viewChanged.emit(self._azimuth, self._elevation)
        self.update()

    def is_orthographic(self) -> bool:
        return self._orthographic

    def set_orthographic(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self._orthographic == enabled:
            return
        self._orthographic = enabled
        self.update()

    def _scene_points(self) -> list[tuple[float, float, float]]:
        points: list[tuple[float, float, float]] = []
        if self._scene_objects:
            from setuav_studio.scene.primitives import (
                BoxPrimitive,
                CylinderPrimitive,
                LineSegmentsPrimitive,
                LoftPrimitive,
                PlanePrimitive,
                RingPrimitive,
                TrianglesPrimitive,
            )

            from .raycast import _box_corners

            for obj in self._scene_objects.values():
                for prim in obj.primitives:
                    if isinstance(prim, LoftPrimitive):
                        for sec in prim.sections:
                            points.extend(sec)
                    elif isinstance(prim, BoxPrimitive):
                        points.extend(
                            _box_corners(
                                prim.center,
                                prim.size,
                                prim.rotation,
                            )
                        )
                    elif isinstance(prim, CylinderPrimitive):
                        points.append(prim.start)
                        points.append(prim.end)
                    elif isinstance(prim, LineSegmentsPrimitive):
                        for p1, p2 in prim.lines:
                            points.append(p1)
                            points.append(p2)
                    elif isinstance(prim, TrianglesPrimitive):
                        for tri in prim.triangles:
                            points.extend(tri)
                    elif isinstance(prim, PlanePrimitive):
                        points.append(prim.center)
                    elif isinstance(prim, RingPrimitive):
                        points.extend(
                            self._ring_sample_points(prim.center, prim.normal, float(prim.radius))
                        )
        return points

    @staticmethod
    def _ring_sample_points(
        center: tuple[float, float, float],
        normal: tuple[float, float, float],
        radius: float,
    ) -> list[tuple[float, float, float]]:
        cx, cy, cz = center
        if radius <= 0.0:
            return [center]
        nx, ny, nz = normal
        n_len = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        n = (nx / n_len, ny / n_len, nz / n_len)
        ref = (1.0, 0.0, 0.0) if abs(n[0]) < 0.8 else (0.0, 1.0, 0.0)
        u = _cross(n, ref)
        u_len = math.sqrt(u[0] * u[0] + u[1] * u[1] + u[2] * u[2]) or 1.0
        u = (u[0] / u_len, u[1] / u_len, u[2] / u_len)
        v = _cross(n, u)
        return [
            (
                cx + radius * (math.cos(ang) * u[0] + math.sin(ang) * v[0]),
                cy + radius * (math.cos(ang) * u[1] + math.sin(ang) * v[1]),
                cz + radius * (math.cos(ang) * u[2] + math.sin(ang) * v[2]),
            )
            for ang in (2.0 * math.pi * k / 16.0 for k in range(16))
        ]

    def fit_view(self) -> None:
        points = self._scene_points()
        if not points:
            self._target = QVector3D(0.0, 0.0, 0.0)
            self._distance = 1500.0
            self.update()
            return

        # Use the exact camera basis of ``_view()`` (eye -> target, world up = +Z).
        az = math.radians(self._azimuth)
        el = math.radians(self._elevation)
        ca, sa = math.cos(az), math.sin(az)
        ce, se = math.cos(el), math.sin(el)
        eye_dir = (ce * sa, ce * ca, se)
        right = (-ca, sa, 0.0)
        up = (-se * sa, -se * ca, ce)

        us = [p[0] * right[0] + p[1] * right[1] + p[2] * right[2] for p in points]
        vs = [p[0] * up[0] + p[1] * up[1] + p[2] * up[2] for p in points]
        ws = [p[0] * eye_dir[0] + p[1] * eye_dir[1] + p[2] * eye_dir[2] for p in points]

        u_min, u_max = min(us), max(us)
        v_min, v_max = min(vs), max(vs)
        w_min, w_max = min(ws), max(ws)

        u_mid = 0.5 * (u_min + u_max)
        v_mid = 0.5 * (v_min + v_max)
        w_mid = 0.5 * (w_min + w_max)

        # Center the camera target on the exact screen-space bounding-box midpoint.
        centre = (
            u_mid * right[0] + v_mid * up[0] + w_mid * eye_dir[0],
            u_mid * right[1] + v_mid * up[1] + w_mid * eye_dir[1],
            u_mid * right[2] + v_mid * up[2] + w_mid * eye_dir[2],
        )

        tan_half_y = math.tan(math.radians(45.0) * 0.5)
        aspect = max(self.width(), 1) / max(self.height(), 1)
        tan_half_x = tan_half_y * aspect
        # Tight ~5% padding on each side (~90% fill of the limiting viewport axis).
        padding = 1.10

        if self._orthographic:
            half_w = 0.5 * (u_max - u_min)
            half_h = 0.5 * (v_max - v_min)
            distance = max(half_w / tan_half_x, half_h / tan_half_y) * padding
        else:
            distance = 0.0
            for u_val, v_val, w_val in zip(us, vs, ws, strict=True):
                du = abs(u_val - u_mid)
                dv = abs(v_val - v_mid)
                dw = w_val - w_mid
                req = max(du / tan_half_x, dv / tan_half_y) * padding + dw
                if req > distance:
                    distance = req

        self._target = QVector3D(*centre)
        self._distance = max(10.0, distance)
        self.update()

    def mousePressEvent(self, event) -> None:
        self._last_mouse = event.position().toPoint()
        self._press_position = self._last_mouse
        self._press_button = event.button()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._press_button == Qt.MouseButton.LeftButton
        ):
            delta = event.position().toPoint() - self._press_position
            if delta.manhattanLength() <= 4:
                self._pick(self._press_position)
        self._press_button = Qt.MouseButton.NoButton
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event) -> None:
        current = event.position().toPoint()
        dx = current.x() - self._last_mouse.x()
        dy = current.y() - self._last_mouse.y()
        self._last_mouse = current
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._azimuth -= dx * 0.4
            self._elevation = max(-89.0, min(89.0, self._elevation + dy * 0.4))
            self.viewChanged.emit(self._azimuth, self._elevation)
        elif event.buttons() & Qt.MouseButton.MiddleButton:
            azimuth = math.radians(self._azimuth)
            elevation = math.radians(self._elevation)
            right = QVector3D(math.cos(azimuth), -math.sin(azimuth), 0.0)
            up = QVector3D(
                -math.sin(azimuth) * math.sin(elevation),
                -math.cos(azimuth) * math.sin(elevation),
                math.cos(elevation),
            )
            scale = self._distance * 0.001
            self._target -= right * (dx * scale)
            self._target -= up * (dy * scale)
        elif event.buttons() & Qt.MouseButton.RightButton:
            # Match PyVista's trackball-camera controls: dragging upward
            # dollies in, while dragging downward dollies out.  VTK scales
            # the motion against half the viewport height.
            half_height = max(self.height() * 0.5, 1.0)
            zoom_factor = math.pow(1.1, (dy * 10.0) / half_height)
            self._distance *= zoom_factor
            self._distance = max(10.0, min(100_000.0, self._distance))
        else:
            # Draws again only when another component is under the mouse.
            self._pick_hover(current)
            return
        self.update()

    def wheelEvent(self, event) -> None:
        turned = event.angleDelta().y()
        if turned == 0:  # scrolled sideways
            event.ignore()
            return
        self._distance *= 0.9 if turned > 0 else 1.1
        self._distance = max(10.0, min(100_000.0, self._distance))
        self.update()
        event.accept()

    def leaveEvent(self, event) -> None:
        if self._hovered_component_id is not None:
            self._hovered_component_id = None
            self._update_gpu_meshes()
        super().leaveEvent(event)

    def _component_at(self, point: QPoint) -> str | None:
        return hit_test_scene(self._scene_objects, self._pick_mesh, *self._screen_ray(point))

    def _pick_mesh(self, obj_id: str, obj: SceneObject) -> PickMesh:
        mesh = self._pick_meshes.get(obj_id)
        if mesh is None:
            mesh = PickMesh(self._solid_vertices(obj_id, obj), obj.primitives)
            self._pick_meshes[obj_id] = mesh
        return mesh

    def _pick(self, point: QPoint) -> None:
        self.componentPicked.emit(self._component_at(point))

    def _pick_hover(self, point: QPoint) -> None:
        component_id = self._component_at(point)
        if self._hovered_component_id != component_id:
            self._hovered_component_id = component_id
            self._update_gpu_meshes()

    def _screen_ray(self, point: QPoint) -> tuple[Point3D, Point3D]:
        width = max(1, self.width())
        height = max(1, self.height())
        x_ndc = (2.0 * point.x() / width) - 1.0
        y_ndc = 1.0 - (2.0 * point.y() / height)
        inverted, _invertible = (self._projection() * self._view()).inverted()
        near = inverted.map(QVector3D(x_ndc, y_ndc, -1.0))
        far = inverted.map(QVector3D(x_ndc, y_ndc, 1.0))
        direction = far - near
        direction.normalize()
        return (
            (near.x(), near.y(), near.z()),
            (direction.x(), direction.y(), direction.z()),
        )

    def _update_gpu_meshes(self) -> None:
        # Project and selection events may arrive before the widget has a
        # native surface. Upload only from paintGL, where Qt owns the context.
        self._mesh_dirty = True
        self.update()

    def _object_vertices(
        self,
        kind: str,
        obj_id: str,
        primitives: list[VisualPrimitive],
        params: Hashable,
        build: Callable[[], list[float]],
    ) -> bytes:
        """The vertices of ``primitives`` for ``kind`` as float32 bytes, built
        once per content and parameters."""
        source = tuple(primitives)
        cached = self._mesh_cache.get((kind, obj_id))
        if cached is not None and cached[0] == source and cached[1] == params:
            return cached[2]
        values = _float_bytes(build())
        self._mesh_cache[(kind, obj_id)] = (source, params, values)
        return values

    def _solid_vertices(self, obj_id: str, obj: SceneObject) -> bytes:
        """The surface ``obj`` is drawn with."""
        body_color = None if obj.own_colors else self._body_color(obj.component_id)
        return self._object_vertices(
            "solid",
            obj_id,
            obj.primitives,
            (self._face_style, body_color),
            lambda: build_primitive_solid_vertices(
                obj.primitives, face_style=self._face_style, body_color=body_color
            ),
        )

    def _build_highlight_vertices(self) -> list[bytes]:
        from setuav_studio.ui.style.theme import tokens

        tok = tokens()
        highlight_values: list[bytes] = []
        if self._selected_component_id and self._scene_objects:
            # Selected as Carbon marks a selected or focused control: its accent.
            sel_color = _color_rgb(tok["accent"])
            for obj_id, obj in self._scene_objects.items():
                if obj.component_id == self._selected_component_id:
                    highlight_values.append(
                        self._object_vertices(
                            "highlight",
                            obj_id,
                            obj.primitives,
                            (sel_color, self._wire_mode),
                            lambda obj=obj, obj_id=obj_id: build_primitive_highlight_vertices(
                                obj.primitives,
                                sel_color,
                                wire_mode=self._wire_mode,
                                object_id=obj_id,
                            ),
                        )
                    )

        hovered = (
            self._hovered_component_id
            if self._hovered_component_id != self._selected_component_id
            else None
        )
        if hovered and self._scene_objects:
            hov_color = _color_rgb(tok["text"])
            for obj_id, obj in self._scene_objects.items():
                if obj.component_id == hovered:
                    highlight_values.append(
                        self._object_vertices(
                            "hover",
                            obj_id,
                            obj.primitives,
                            (hov_color, self._wire_mode),
                            lambda obj=obj, obj_id=obj_id: build_primitive_highlight_vertices(
                                obj.primitives,
                                hov_color,
                                wire_mode=self._wire_mode,
                                object_id=obj_id,
                            ),
                        )
                    )
        return highlight_values

    def _upload_meshes(self) -> None:
        from setuav_studio.ui.style.theme import chart_color

        grid_values = self._reference_grid_vertices(self._grid_height(), *_grid_colors())
        highlight_values = self._build_highlight_vertices()
        ring_values = []
        if self._section_selection is not None:
            component_id, segment_index, section_index = self._section_selection
            wire_col: tuple[float, float, float]
            if isinstance(self._section_color, str):
                role = self._section_color
                hex_color = (
                    chart_color(role)
                    if role in ("cyan", "orange", "blue", "green", "red", "magenta")
                    else role
                )
                wire_col = _color_rgb(hex_color)
            elif self._section_color is not None:
                wire_col = (
                    float(self._section_color[0]),
                    float(self._section_color[1]),
                    float(self._section_color[2]),
                )
            else:
                wire_col = _color_rgb(chart_color("cyan"))

            ring_values = build_section_ring_vertices(
                self._scene_objects, component_id, segment_index, section_index, color=wire_col
            )
        envelope_color = _color_rgb(chart_color("green"))
        envelope_values = build_envelope_wire_vertices(
            self._scene_objects, self._selected_envelope_component_id, envelope_color
        )
        self._grid_count = self._allocate(self._grid_vbo, _float_bytes(grid_values), 6)
        self._highlight_count = self._allocate(self._highlight_vbo, b"".join(highlight_values), 6)
        self._section_ring_count = self._allocate(
            self._section_ring_vbo, _float_bytes(ring_values), 6
        )
        self._envelope_count = self._allocate(self._envelope_vbo, _float_bytes(envelope_values), 6)

        # Collect and build primitive meshes from SceneObjects and overlay layers
        has_selection = bool(self._selected_component_id)

        primitive_solid_values: list[bytes] = []
        primitive_wire_values: list[bytes] = []
        primitive_annotation_values: list[bytes] = []

        if self._scene_objects:
            for obj_id, obj in self._scene_objects.items():
                if not obj.visible:
                    continue
                prims = obj.primitives
                if not prims:
                    continue

                is_sel = has_selection and obj.component_id == self._selected_component_id
                is_hov = (
                    bool(self._hovered_component_id)
                    and obj.component_id == self._hovered_component_id
                )
                primitive_solid_values.append(self._solid_vertices(obj_id, obj))

                # Skip wireframe and annotations for selected or hovered objects; their visual is rendered by _highlight_vbo
                if is_sel or is_hov:
                    continue

                primitive_wire_values.append(
                    self._object_vertices(
                        "wire",
                        obj_id,
                        prims,
                        (self._face_style, self._wire_mode),
                        lambda prims=prims, obj_id=obj_id: build_primitive_wire_vertices(
                            prims,
                            face_style=self._face_style,
                            wire_mode=self._wire_mode,
                            object_id=obj_id,
                        ),
                    )
                )
                primitive_annotation_values.append(
                    self._object_vertices(
                        "annotation",
                        obj_id,
                        prims,
                        self._face_style,
                        lambda prims=prims: build_primitive_annotation_vertices(
                            prims, face_style=self._face_style
                        ),
                    )
                )

        on_top_values: list[bytes] = []
        for overlay_id, prims in self._overlays.items():
            primitive_solid_values.append(
                self._object_vertices(
                    "overlay_solid",
                    overlay_id,
                    prims,
                    self._face_style,
                    lambda prims=prims: build_primitive_solid_vertices(
                        prims, face_style=self._face_style
                    ),
                )
            )
            wire = self._object_vertices(
                "overlay_wire",
                overlay_id,
                prims,
                (self._face_style, self._wire_mode),
                lambda prims=prims: build_primitive_wire_vertices(
                    prims, face_style=self._face_style, wire_mode=self._wire_mode
                ),
            )
            annotation = self._object_vertices(
                "overlay_annotation",
                overlay_id,
                prims,
                self._face_style,
                lambda prims=prims: build_primitive_annotation_vertices(
                    prims, face_style=self._face_style
                ),
            )
            primitive_wire_values.append(wire)
            primitive_annotation_values.append(annotation)
            if overlay_id in self._on_top_overlays:
                on_top_values.extend((annotation, wire))

        self._primitive_solid_count = self._allocate(
            self._primitive_solid_vbo, b"".join(primitive_solid_values), 9
        )
        self._primitive_wire_count = self._allocate(
            self._primitive_wire_vbo, b"".join(primitive_wire_values), 6
        )
        self._primitive_annotation_count = self._allocate(
            self._primitive_annotation_vbo, b"".join(primitive_annotation_values), 6
        )
        self._on_top_count = self._allocate(self._on_top_vbo, b"".join(on_top_values), 6)

    @staticmethod
    def _allocate(buffer: QOpenGLBuffer, data: bytes, stride: int) -> int:
        """Fill ``buffer`` with float32 ``data``; the number of vertices."""
        buffer.bind()
        buffer.allocate(data, len(data))
        buffer.release()
        return len(data) // (_FLOAT_SIZE * stride)

    def _create_program(
        self,
        vertex_source: str,
        fragment_source: str,
        geometry_source: str | None = None,
    ) -> QOpenGLShaderProgram:
        program = QOpenGLShaderProgram(self)
        if not program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, vertex_source):
            raise RuntimeError(f"Vertex shader failed: {program.log()}")
        if geometry_source is not None and not program.addShaderFromSourceCode(
            QOpenGLShader.ShaderTypeBit.Geometry, geometry_source
        ):
            raise RuntimeError(f"Geometry shader failed: {program.log()}")
        if not program.addShaderFromSourceCode(
            QOpenGLShader.ShaderTypeBit.Fragment, fragment_source
        ):
            raise RuntimeError(f"Fragment shader failed: {program.log()}")
        if not program.link():
            raise RuntimeError(f"OpenGL shader link failed: {program.log()}")
        return program

    @staticmethod
    def _setup_buffer(vao, vbo, program, stride, attributes) -> None:
        vao.create()
        vbo.create()
        vao.bind()
        vbo.bind()
        vbo.setUsagePattern(QOpenGLBuffer.UsagePattern.DynamicDraw)
        program.bind()
        for location, offset, size in attributes:
            program.enableAttributeArray(location)
            program.setAttributeBuffer(location, _GL_FLOAT, offset * 4, size, stride * 4)
        program.release()
        vbo.release()
        vao.release()

    def _grid_height(self) -> float:
        """The grid lies just below the lowest point of the model, like a floor."""
        if self._grid_z is None:
            points = self._scene_points()
            lowest = min((point[2] for point in points), default=0.0)
            self._grid_z = min(0.0, lowest) - _GRID_CLEARANCE_MM if points else 0.0
        return self._grid_z

    @staticmethod
    def _reference_grid_vertices(
        z: float,
        minor_col: tuple[float, float, float],
        major_col: tuple[float, float, float],
    ) -> list[float]:
        vertices: list[float] = []
        for offset in range(-2000, 2001, 100):
            color = major_col if offset % 500 == 0 else minor_col
            _add_reference_line(
                vertices,
                (-2000, offset, z),
                (2000, offset, z),
                color,
            )
            _add_reference_line(
                vertices,
                (offset, -2000, z),
                (offset, 2000, z),
                color,
            )
        return vertices

    @staticmethod
    def _axis_gizmo_quads(rotation: QMatrix4x4) -> list[float]:
        vertices: list[float] = []
        axes = (
            ((0.85, 0.25, 0.25), 0),
            ((0.25, 0.75, 0.35), 1),
            ((0.25, 0.45, 0.90), 2),
        )
        length = 0.65
        half_width = 0.0175
        for color, column_index in axes:
            direction = rotation.column(column_index).toVector3D()
            if abs(direction.x()) < 1e-4 and abs(direction.y()) < 1e-4:
                continue
            perpendicular = QVector3D(-direction.y(), direction.x(), 0.0)
            perpendicular.normalize()
            offset = perpendicular * half_width
            tip = direction * length
            corners = (offset, -offset, tip - offset, tip + offset)
            for a, b, c in ((0, 1, 2), (0, 2, 3)):
                for index in (a, b, c):
                    corner = corners[index]
                    vertices.extend((corner.x(), corner.y(), corner.z(), *color))
        return vertices

    def _eye_position(self) -> QVector3D:
        azimuth = math.radians(self._azimuth)
        elevation = math.radians(self._elevation)
        return QVector3D(
            self._target.x() + self._distance * math.cos(elevation) * math.sin(azimuth),
            self._target.y() + self._distance * math.cos(elevation) * math.cos(azimuth),
            self._target.z() + self._distance * math.sin(elevation),
        )

    def _view(self) -> QMatrix4x4:
        matrix = QMatrix4x4()
        matrix.lookAt(self._eye_position(), self._target, QVector3D(0.0, 0.0, 1.0))
        return matrix

    def _depth_range(self) -> tuple[float, float]:
        """The near and far planes: the near one as far out as the view allows, so
        the depth buffer resolves surfaces a fraction of a millimetre apart."""
        if self._orthographic:
            return -100_000.0, 100_000.0
        return max(1.0, 0.02 * self._distance), max(100_000.0, 100.0 * self._distance)

    def _line_depth_bias(self, height_px: float) -> float:
        """How far lines are drawn towards the camera, in clip-space depth: a fraction
        of a pixel's width at their depth. Lines on a surface stay over it, lines
        under it stay hidden; the same at every depth, so one value for the frame."""
        near, far = self._depth_range()
        tan_half = math.tan(math.radians(45.0) * 0.5)
        if self._orthographic:
            half_height = max(self._distance * tan_half, 1.0)
            return 4.0 * _LINE_DEPTH_BIAS_PX * half_height / ((far - near) * height_px)
        return 4.0 * _LINE_DEPTH_BIAS_PX * far * near * tan_half / ((far - near) * height_px)

    def _projection(self, aspect_override: float | None = None) -> QMatrix4x4:
        matrix = QMatrix4x4()
        aspect = (
            aspect_override if aspect_override is not None else self.width() / max(1, self.height())
        )
        if self._orthographic:
            half_height = max(
                self._distance * math.tan(math.radians(45.0) * 0.5),
                1.0,
            )
            half_width = half_height * aspect
            near, far = self._depth_range()
            matrix.ortho(-half_width, half_width, -half_height, half_height, near, far)
        else:
            matrix.perspective(45.0, aspect, *self._depth_range())
        return matrix

    def capture_screenshot(
        self,
        width: int,
        height: int,
        transparent_background: bool = False,
    ) -> QImage | None:
        """Render the current scene into an off-screen FBO and return a QImage.

        Returns ``None`` if the OpenGL context is unavailable.
        """
        gl = self._gl
        if gl is None or not self.isValid():
            return None

        self.makeCurrent()
        try:
            fmt = QOpenGLFramebufferObjectFormat()
            fmt.setAttachment(
                QOpenGLFramebufferObject.Attachment.CombinedDepthStencil,
            )
            fmt.setSamples(8)
            fbo = QOpenGLFramebufferObject(QSize(width, height), fmt)
            if not fbo.isValid():
                fmt.setSamples(4)
                fbo = QOpenGLFramebufferObject(QSize(width, height), fmt)
            if not fbo.isValid():
                return None

            fbo.bind()
            gl.functions.glViewport(0, 0, width, height)

            # Re-upload meshes so the FBO gets the latest data
            if self._mesh_dirty:
                self._upload_meshes()
                self._mesh_dirty = False

            # Clear
            if transparent_background:
                gl.functions.glClearColor(0.0, 0.0, 0.0, 0.0)
            else:
                from PySide6.QtGui import QColor

                from setuav_studio.ui.style.theme import tokens

                tok = tokens()
                bg_hex = tok["viewer"]
                qbg = QColor(bg_hex)
                gl.functions.glClearColor(qbg.redF(), qbg.greenF(), qbg.blueF(), 1.0)
            gl.functions.glClear(_GL_COLOR_BUFFER_BIT | _GL_DEPTH_BUFFER_BIT)

            aspect = width / max(1, height)
            mvp = self._projection(aspect_override=aspect) * self._view()

            vp_size = (float(max(1, width)), float(max(1, height)))
            self._draw_grid(gl, mvp, vp_size, 1.0)
            self._draw_solid_mesh(gl, mvp)
            self._draw_wire_mesh(gl, mvp, vp_size, 1.0)
            self._draw_on_top_lines(gl, mvp, vp_size, 1.0)

            image = fbo.toImage()
            fbo.release()

            # Restore widget viewport
            gl.functions.glViewport(0, 0, self.width(), self.height())
            return image
        finally:
            self.doneCurrent()

    def _release_resources(self) -> None:
        has_context = self.isValid()
        try:
            if has_context:
                self.makeCurrent()
                for buffer in (
                    self._grid_vbo,
                    self._axis_vbo,
                    self._highlight_vbo,
                    self._section_ring_vbo,
                    self._envelope_vbo,
                    self._primitive_wire_vbo,
                    self._primitive_solid_vbo,
                    self._primitive_annotation_vbo,
                    self._on_top_vbo,
                ):
                    if buffer.isCreated():
                        buffer.destroy()
                for vao in (
                    self._grid_vao,
                    self._axis_vao,
                    self._highlight_vao,
                    self._section_ring_vao,
                    self._envelope_vao,
                    self._primitive_wire_vao,
                    self._primitive_solid_vao,
                    self._primitive_annotation_vao,
                    self._on_top_vao,
                ):
                    if vao.isCreated():
                        vao.destroy()
        finally:
            if has_context:
                self.doneCurrent()
            # A QOpenGLWidget can receive a fresh context after native widget
            # or screen changes. Never let wrappers from the old context be
            # reused by the next initializeGL call.
            self._gl = None
            self._grid_count = 0
            self._axis_count = 0
            self._highlight_count = 0
            self._section_ring_count = 0
            self._envelope_count = 0
            self._primitive_solid_count = 0
            self._primitive_wire_count = 0
            self._primitive_annotation_count = 0
            self._on_top_count = 0
            self._mesh_dirty = True

    def set_overlays(
        self,
        overlay_id: str,
        primitives: list[VisualPrimitive] | tuple[VisualPrimitive, ...],
        on_top: bool = False,
    ) -> None:
        """Draw *primitives* as the overlay *overlay_id*; ``on_top`` draws its lines over the model."""
        self._overlays[overlay_id] = list(primitives)
        if on_top:
            self._on_top_overlays.add(overlay_id)
        else:
            self._on_top_overlays.discard(overlay_id)
        self._mesh_dirty = True
        self.update()

    def clear_overlays(self, overlay_id: str) -> None:
        """Stop drawing the overlay *overlay_id*."""
        self._overlays.pop(overlay_id, None)
        self._on_top_overlays.discard(overlay_id)
        for kind in ("overlay_solid", "overlay_wire", "overlay_annotation"):
            self._mesh_cache.pop((kind, overlay_id), None)
        self._mesh_dirty = True
        self.update()

    def set_component_colors(self, colors: dict[str, tuple[float, float, float]]) -> None:
        """Set the color of each project component; objects drawing one take its color."""
        if colors == self._component_colors:
            return
        self._component_colors = dict(colors)
        self._mesh_dirty = True
        self.update()

    def _body_color(self, component_id: str | None) -> tuple[float, float, float] | None:
        """The surface color of an object drawing ``component_id``; None keeps its own."""
        if not component_id:
            return None
        default = hex_to_rgb(DEFAULT_COMPONENT_COLOR)
        return self._component_colors.get(component_id, default)

    def set_scene_objects(self, objects: dict[str, SceneObject]) -> None:
        """Set active scene objects mapped by object_id for rendering, picking and highlighting."""
        had_objects = bool(self._scene_objects)
        self._scene_objects = dict(objects)
        self._mesh_cache = {
            key: entry
            for key, entry in self._mesh_cache.items()
            if key[0].startswith("overlay_") or key[1] in self._scene_objects
        }
        self._pick_meshes.clear()
        self._grid_z = None
        self._mesh_dirty = True
        if not had_objects and self._scene_objects:
            self.fit_view()
        self.update()
