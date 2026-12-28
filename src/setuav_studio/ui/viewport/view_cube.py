"""Interactive 3D ViewCube overlay for the Studio 3D viewport.

Renders a chamfered 26-facet navigation cube (6 cardinal faces, 12 beveled
edges, 8 beveled corners) using Qt ``QPainter`` projected with the exact
camera basis of :class:`OpenGLViewer`:

- Hover highlights individual faces, edges, and corners in Carbon's interactive
  accent color.
- Clicking any facet smoothly animates the viewport camera to that viewpoint.
- Dragging directly on the cube orbits the viewport camera in real time.
- A compact Carbon icon bar below the cube provides Home (Isometric), Fit View,
  and 90-degree CCW / CW camera rotation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QRectF,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import (
    QColor,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPolygonF,
    QTransform,
)
from PySide6.QtWidgets import QWidget

from setuav_studio.ui.language import QT_TRANSLATE_NOOP
from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.viewport.constants import VIEW_PRESETS

if TYPE_CHECKING:
    from setuav_studio.ui.viewport.viewport import StudioViewport

Vec3 = tuple[float, float, float]

_WIDGET_W = 124
_WIDGET_H = 136
_CUBE_SCALE = 34.0
_CUBE_CENTER_X = _WIDGET_W * 0.5
_CUBE_CENTER_Y = 54.0
_BEVEL = 0.72  # Inner square half-extent; chamfer width is 1 - _BEVEL = 0.28.
_ANIMATION_MS = 180
_DRAG_THRESHOLD = 4

# Four 22x22 Carbon icon buttons centered below the cube (total width = 4*22 + 3*4 = 100 px).
_BTN_SIZE = 22.0
_BTN_GAP = 4.0
_BTN_X0 = (_WIDGET_W - (4.0 * _BTN_SIZE + 3.0 * _BTN_GAP)) * 0.5
_BTN_Y = _WIDGET_H - _BTN_SIZE - 4.0
_ICON_SIZE = 14

_CONTROL_BUTTONS: tuple[tuple[str, str, str, QRectF], ...] = (
    (
        "home",
        "home",
        QT_TRANSLATE_NOOP("ViewCubeWidget", "Isometric View (Home)"),
        QRectF(_BTN_X0, _BTN_Y, _BTN_SIZE, _BTN_SIZE),
    ),
    (
        "fit",
        "fit-to-screen",
        QT_TRANSLATE_NOOP("ViewCubeWidget", "Fit Model in View (F)"),
        QRectF(_BTN_X0 + (_BTN_SIZE + _BTN_GAP), _BTN_Y, _BTN_SIZE, _BTN_SIZE),
    ),
    (
        "rot_ccw",
        "rotate--counterclockwise",
        QT_TRANSLATE_NOOP("ViewCubeWidget", "Rotate 90° Counter-Clockwise"),
        QRectF(_BTN_X0 + 2.0 * (_BTN_SIZE + _BTN_GAP), _BTN_Y, _BTN_SIZE, _BTN_SIZE),
    ),
    (
        "rot_cw",
        "rotate--clockwise",
        QT_TRANSLATE_NOOP("ViewCubeWidget", "Rotate 90° Clockwise"),
        QRectF(_BTN_X0 + 3.0 * (_BTN_SIZE + _BTN_GAP), _BTN_Y, _BTN_SIZE, _BTN_SIZE),
    ),
)

# Label coordinate frame (u_right, v_down) for each cardinal face:
# - FRONT (-X, az=270, el=0): u=(0,-1,0), v=(0,0,-1)
# - TOP (+Z, az=270, el=+89): aligned straight with FRONT; nose (-X) points DOWN on screen.
# - BOTTOM (-Z, az=90, el=-89): nose (-X) points DOWN on screen; upright label.
_FACE_SPECS: tuple[tuple[str, str, Vec3, Vec3, Vec3, float, float], ...] = (
    (
        "front",
        QT_TRANSLATE_NOOP("ViewCubeWidget", "FRONT"),
        (-1.0, 0.0, 0.0),
        (0.0, -1.0, 0.0),
        (0.0, 0.0, -1.0),
        270.0,
        0.0,
    ),
    (
        "back",
        QT_TRANSLATE_NOOP("ViewCubeWidget", "BACK"),
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, -1.0),
        90.0,
        0.0,
    ),
    (
        "left",
        QT_TRANSLATE_NOOP("ViewCubeWidget", "LEFT"),
        (0.0, -1.0, 0.0),
        (1.0, 0.0, 0.0),
        (0.0, 0.0, -1.0),
        180.0,
        0.0,
    ),
    (
        "right",
        QT_TRANSLATE_NOOP("ViewCubeWidget", "RIGHT"),
        (0.0, 1.0, 0.0),
        (-1.0, 0.0, 0.0),
        (0.0, 0.0, -1.0),
        0.0,
        0.0,
    ),
    (
        "top",
        QT_TRANSLATE_NOOP("ViewCubeWidget", "TOP"),
        (0.0, 0.0, 1.0),
        (0.0, -1.0, 0.0),
        (-1.0, 0.0, 0.0),
        270.0,
        89.0,
    ),
    (
        "bottom",
        QT_TRANSLATE_NOOP("ViewCubeWidget", "BOTTOM"),
        (0.0, 0.0, -1.0),
        (0.0, 1.0, 0.0),
        (-1.0, 0.0, 0.0),
        90.0,
        -89.0,
    ),
)

_AXIS_NAMES: dict[tuple[int, int], str] = {
    (0, -1): QT_TRANSLATE_NOOP("ViewCubeWidget", "Front"),
    (0, 1): QT_TRANSLATE_NOOP("ViewCubeWidget", "Back"),
    (1, -1): QT_TRANSLATE_NOOP("ViewCubeWidget", "Left"),
    (1, 1): QT_TRANSLATE_NOOP("ViewCubeWidget", "Right"),
    (2, 1): QT_TRANSLATE_NOOP("ViewCubeWidget", "Top"),
    (2, -1): QT_TRANSLATE_NOOP("ViewCubeWidget", "Bottom"),
}


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(v: Vec3) -> Vec3:
    length = math.sqrt(_dot(v, v)) or 1.0
    return (v[0] / length, v[1] / length, v[2] / length)


def _angles_for_direction(direction: Vec3) -> tuple[float, float]:
    """Convert an outward unit direction vector to ``OpenGLViewer`` (azimuth, elevation)."""
    dx, dy, dz = _norm(direction)
    el = math.degrees(math.asin(max(-1.0, min(1.0, dz))))
    el = max(-89.0, min(89.0, el))
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return (270.0 if dz >= 0.0 else 90.0), el
    az = math.degrees(math.atan2(dx, dy)) % 360.0
    return az, el


def _order_ccw(vertices: list[Vec3], normal: Vec3) -> tuple[Vec3, ...]:
    """Order coplanar convex polygon vertices counter-clockwise around ``normal``."""
    cx = sum(v[0] for v in vertices) / len(vertices)
    cy = sum(v[1] for v in vertices) / len(vertices)
    cz = sum(v[2] for v in vertices) / len(vertices)
    ref = (1.0, 0.0, 0.0) if abs(normal[0]) < 0.8 else (0.0, 1.0, 0.0)
    u = _norm(_cross(normal, ref))
    w = _cross(normal, u)

    def angle(v: Vec3) -> float:
        rel = (v[0] - cx, v[1] - cy, v[2] - cz)
        return math.atan2(_dot(rel, w), _dot(rel, u))

    return tuple(sorted(vertices, key=angle))


@dataclass(frozen=True)
class _Facet:
    key: str
    faces: tuple[str, ...]  # what it is between, or the face it is
    kind: str  # "face" | "edge" | "corner"
    normal: Vec3
    vertices: tuple[Vec3, ...]
    azimuth: float
    elevation: float
    label: str = ""
    label_quad: tuple[Vec3, Vec3, Vec3, Vec3] | None = None


def _build_facets() -> tuple[_Facet, ...]:
    """Build the 26 watertight convex facets of the chamfered ViewCube."""
    b = _BEVEL
    facets: list[_Facet] = []

    # 1. Six cardinal square faces
    for key, label, normal, u, v, az, el in _FACE_SPECS:
        tl = (
            normal[0] - b * u[0] - b * v[0],
            normal[1] - b * u[1] - b * v[1],
            normal[2] - b * u[2] - b * v[2],
        )
        tr = (
            normal[0] + b * u[0] - b * v[0],
            normal[1] + b * u[1] - b * v[1],
            normal[2] + b * u[2] - b * v[2],
        )
        br = (
            normal[0] + b * u[0] + b * v[0],
            normal[1] + b * u[1] + b * v[1],
            normal[2] + b * u[2] + b * v[2],
        )
        bl = (
            normal[0] - b * u[0] + b * v[0],
            normal[1] - b * u[1] + b * v[1],
            normal[2] - b * u[2] + b * v[2],
        )
        facets.append(
            _Facet(
                key=key,
                faces=(label.title(),),
                kind="face",
                normal=normal,
                vertices=(tl, tr, br, bl),
                azimuth=az,
                elevation=el,
                label=label,
                label_quad=(tl, tr, br, bl),
            )
        )

    # 2. Twelve 45-degree edge bevel rectangles
    for a1, a2 in ((0, 1), (0, 2), (1, 2)):
        free = 3 - a1 - a2
        for s1 in (-1, 1):
            for s2 in (-1, 1):
                n_vec = [0.0, 0.0, 0.0]
                n_vec[a1] = float(s1)
                n_vec[a2] = float(s2)
                normal = _norm((n_vec[0], n_vec[1], n_vec[2]))
                pts: list[Vec3] = []
                for sf in (-1, 1):
                    p1 = [0.0, 0.0, 0.0]
                    p1[a1] = float(s1)
                    p1[a2] = float(s2) * b
                    p1[free] = float(sf) * b
                    p2 = [0.0, 0.0, 0.0]
                    p2[a1] = float(s1) * b
                    p2[a2] = float(s2)
                    p2[free] = float(sf) * b
                    pts.append((p1[0], p1[1], p1[2]))
                    pts.append((p2[0], p2[1], p2[2]))
                az, el = _angles_for_direction(normal)
                faces = (_AXIS_NAMES[(a1, s1)], _AXIS_NAMES[(a2, s2)])
                facets.append(
                    _Facet(
                        key=f"edge_{'-'.join(faces).lower()}",
                        faces=faces,
                        kind="edge",
                        normal=normal,
                        vertices=_order_ccw(pts, normal),
                        azimuth=az,
                        elevation=el,
                    )
                )

    # 3. Eight isometric corner bevel triangles
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                normal = _norm((float(sx), float(sy), float(sz)))
                pts = [
                    (float(sx), float(sy) * b, float(sz) * b),
                    (float(sx) * b, float(sy), float(sz) * b),
                    (float(sx) * b, float(sy) * b, float(sz)),
                ]
                az, el = _angles_for_direction(normal)
                faces = (_AXIS_NAMES[(2, sz)], _AXIS_NAMES[(0, sx)], _AXIS_NAMES[(1, sy)])
                facets.append(
                    _Facet(
                        key=f"corner_{'-'.join(faces).lower()}",
                        faces=faces,
                        kind="corner",
                        normal=normal,
                        vertices=_order_ccw(pts, normal),
                        azimuth=az,
                        elevation=el,
                    )
                )

    return tuple(facets)


_FACETS = _build_facets()
# Label source box sized for TextRole.HEADING (~14 px) so text fits cleanly inside each face.
_LABEL_BOX_SIZE = 66.0
_LABEL_BOX = QPolygonF(
    [
        QPointF(0.0, 0.0),
        QPointF(_LABEL_BOX_SIZE, 0.0),
        QPointF(_LABEL_BOX_SIZE, _LABEL_BOX_SIZE),
        QPointF(0.0, _LABEL_BOX_SIZE),
    ]
)


def _camera_basis(azimuth_deg: float, elevation_deg: float) -> tuple[Vec3, Vec3, Vec3]:
    """Return ``(eye_dir, screen_right, screen_up)`` matching ``OpenGLViewer._view``."""
    az = math.radians(azimuth_deg)
    el = math.radians(elevation_deg)
    ca, sa = math.cos(az), math.sin(az)
    ce, se = math.cos(el), math.sin(el)
    eye = (ce * sa, ce * ca, se)
    right = (-ca, sa, 0.0)
    up = (-se * sa, -se * ca, ce)
    return eye, right, up


def _mix_color(base: QColor, target: QColor, factor: float) -> QColor:
    t = max(0.0, min(1.0, factor))
    return QColor(
        round(base.red() + (target.red() - base.red()) * t),
        round(base.green() + (target.green() - base.green()) * t),
        round(base.blue() + (target.blue() - base.blue()) * t),
        base.alpha(),
    )


class ViewCubeWidget(QWidget):
    """Floating bottom-right 3D ViewCube overlay synchronized with :class:`StudioViewport`."""

    def __init__(self, viewport: StudioViewport) -> None:
        super().__init__(viewport)
        self._viewport = viewport
        self._azimuth, self._elevation = viewport.view_angles()
        self._hovered_facet_key: str | None = None
        self._hovered_control: str | None = None
        self._widget_hovered = False

        self._pressing = False
        self._dragging = False
        self._press_pos = QPoint()
        self._last_pos = QPoint()

        self._projected: list[tuple[_Facet, QPolygonF, float]] = []

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(_ANIMATION_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._on_animation_step)
        self._anim_start = (self._azimuth, self._elevation)
        self._anim_delta = (0.0, 0.0)

        self.setObjectName("viewerViewCube")
        self.setFixedSize(_WIDGET_W, _WIDGET_H)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._rebuild_projection()

    def set_angles(self, azimuth: float, elevation: float) -> None:
        """Synchronize the ViewCube orientation with the viewport camera."""
        if abs(self._azimuth - azimuth) < 1e-4 and abs(self._elevation - elevation) < 1e-4:
            return
        self._azimuth = azimuth
        self._elevation = max(-89.0, min(89.0, elevation))
        self._rebuild_projection()
        self.update()

    def update_theme_style(self) -> None:
        """Repaint in the newly activated Carbon theme."""
        self.update()

    def animate_to(self, target_az: float, target_el: float) -> None:
        """Smoothly rotate the viewport camera to ``(target_az, target_el)``."""
        self._anim.stop()
        cur_az, cur_el = self._viewport.view_angles()
        delta_az = ((target_az - cur_az + 180.0) % 360.0) - 180.0
        clamped_el = max(-89.0, min(89.0, target_el))
        delta_el = clamped_el - cur_el
        if abs(delta_az) < 1e-3 and abs(delta_el) < 1e-3:
            self._viewport.set_view(target_az % 360.0, clamped_el)
            return
        self._anim_start = (cur_az, cur_el)
        self._anim_delta = (delta_az, delta_el)
        self._anim.start()

    def rotate_90(self, *, clockwise: bool) -> None:
        """Rotate the viewport camera 90 degrees about the vertical axis."""
        cur_az, cur_el = self._viewport.view_angles()
        step = (90.0 if clockwise else -90.0) if cur_el < -45.0 else (-90.0 if clockwise else 90.0)
        self.animate_to((cur_az + step) % 360.0, cur_el)

    def _on_animation_step(self, progress: float) -> None:
        t = float(progress)
        az = (self._anim_start[0] + self._anim_delta[0] * t) % 360.0
        el = self._anim_start[1] + self._anim_delta[1] * t
        self._viewport.set_view(az, el)

    def _project_point(self, p: Vec3, right: Vec3, up: Vec3) -> QPointF:
        return QPointF(
            _CUBE_CENTER_X + _CUBE_SCALE * _dot(p, right),
            _CUBE_CENTER_Y - _CUBE_SCALE * _dot(p, up),
        )

    def _rebuild_projection(self) -> None:
        eye, right, up = _camera_basis(self._azimuth, self._elevation)
        visible: list[tuple[_Facet, QPolygonF, float]] = []
        for facet in _FACETS:
            if _dot(facet.normal, eye) <= 0.01:
                continue
            poly = QPolygonF([self._project_point(v, right, up) for v in facet.vertices])
            depth = sum(_dot(v, eye) for v in facet.vertices) / len(facet.vertices)
            visible.append((facet, poly, depth))
        visible.sort(key=lambda item: item[2])
        self._projected = visible

    @staticmethod
    def _hit_control(pos: QPointF) -> tuple[str, str] | None:
        for key, _icon_name, tooltip, rect in _CONTROL_BUTTONS:
            if rect.contains(pos):
                return key, tooltip
        return None

    def _facet_tooltip(self, facet: _Facet) -> str:
        faces = "-".join(self.tr(face) for face in facet.faces)
        text = self.tr("{faces} Isometric") if facet.kind == "corner" else self.tr("{faces} View")
        return text.format(faces=faces)

    def _hit_facet(self, pos: QPointF) -> _Facet | None:
        for facet, poly, _depth in reversed(self._projected):
            if poly.containsPoint(pos, Qt.FillRule.OddEvenFill):
                return facet
        return None

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        eye, right, up = _camera_basis(self._azimuth, self._elevation)
        light_dir = _norm(
            (
                0.78 * eye[0] - 0.35 * right[0] + 0.52 * up[0],
                0.78 * eye[1] - 0.35 * right[1] + 0.52 * up[1],
                0.78 * eye[2] - 0.35 * right[2] + 0.52 * up[2],
            )
        )

        is_dark = carbon.color("background").lightness() < 128
        base_face = carbon.color("layer-02")
        edge_base = carbon.color("layer-01")
        border_col = carbon.color("border-strong-01")
        hover_fill = carbon.color("interactive")
        text_col = carbon.color("text-primary")
        text_on_hover = carbon.color("text-on-color")
        shade_light = QColor("#ffffff")
        shade_dark = QColor("#000000")

        label_font = carbon.text_font(carbon.TextRole.HEADING)

        border_pen = QPen(border_col, 1.0)
        border_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        for facet, poly, _depth in self._projected:
            hovered = facet.key == self._hovered_facet_key and self._hovered_control is None
            if hovered:
                fill = hover_fill
            else:
                ndotl = max(0.0, _dot(facet.normal, light_dir))
                surface = base_face if facet.kind == "face" else edge_base
                if ndotl >= 0.55:
                    fill = _mix_color(
                        surface, shade_light, (ndotl - 0.55) * (0.24 if is_dark else 0.35)
                    )
                else:
                    fill = _mix_color(
                        surface, shade_dark, (0.55 - ndotl) * (0.36 if is_dark else 0.18)
                    )

            painter.setBrush(fill)
            painter.setPen(border_pen)
            painter.drawPolygon(poly)

            if facet.label and facet.label_quad is not None and _dot(facet.normal, eye) > 0.16:
                dst_quad = QPolygonF([self._project_point(v, right, up) for v in facet.label_quad])
                transform = QTransform()
                if QTransform.quadToQuad(_LABEL_BOX, dst_quad, transform):
                    painter.save()
                    painter.setTransform(transform, True)
                    painter.setFont(label_font)
                    painter.setPen(text_on_hover if hovered else text_col)
                    painter.drawText(
                        QRectF(0.0, 0.0, _LABEL_BOX_SIZE, _LABEL_BOX_SIZE),
                        Qt.AlignmentFlag.AlignCenter,
                        self.tr(facet.label),
                    )
                    painter.restore()

        self._paint_controls(painter)
        painter.end()

    def _paint_controls(self, painter: QPainter) -> None:
        for key, icon_name, _tooltip, rect in _CONTROL_BUTTONS:
            hovered = key == self._hovered_control
            if hovered:
                bg = carbon.color("interactive")
                fg = carbon.color("text-on-color")
                border = bg
                icon_opacity = 1.0
            else:
                bg = QColor(carbon.color("layer-01"))
                bg.setAlpha(215 if self._widget_hovered else 145)
                fg = carbon.color("icon-primary")
                border = QColor(carbon.color("border-strong-01"))
                border.setAlpha(220 if self._widget_hovered else 135)
                icon_opacity = 1.0 if self._widget_hovered else 0.72

            painter.setBrush(bg)
            painter.setPen(QPen(border, 1.0))
            painter.drawRoundedRect(rect, 2.0, 2.0)

            pixmap = get_icon(icon_name, color=fg.name()).pixmap(_ICON_SIZE, _ICON_SIZE)
            ix = round(rect.center().x() - _ICON_SIZE * 0.5)
            iy = round(rect.center().y() - _ICON_SIZE * 0.5)
            painter.save()
            painter.setOpacity(icon_opacity)
            painter.drawPixmap(ix, iy, pixmap)
            painter.restore()

    # ------------------------------------------------------------------
    # Mouse interaction
    # ------------------------------------------------------------------

    def enterEvent(self, event) -> None:
        self._widget_hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._widget_hovered = False
        self._hovered_facet_key = None
        self._hovered_control = None
        self.unsetCursor()
        self.setToolTip("")
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._hit_control(pos) is not None or self._hit_facet(pos) is not None:
                self._anim.stop()
                self._pressing = True
                self._dragging = False
                self._press_pos = pos.toPoint()
                self._last_pos = self._press_pos
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if self._pressing and (event.buttons() & Qt.MouseButton.LeftButton):
            cur = pos.toPoint()
            if not self._dragging and (cur - self._press_pos).manhattanLength() > _DRAG_THRESHOLD:
                self._dragging = True
                self._hovered_facet_key = None
                self._hovered_control = None
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            if self._dragging:
                dx = cur.x() - self._last_pos.x()
                dy = cur.y() - self._last_pos.y()
                self._last_pos = cur
                az = (self._azimuth - dx * 0.65) % 360.0
                el = max(-89.0, min(89.0, self._elevation + dy * 0.65))
                self._viewport.set_view(az, el)
                event.accept()
                return

        control_hit = self._hit_control(pos)
        new_control = control_hit[0] if control_hit is not None else None
        facet = None if control_hit is not None else self._hit_facet(pos)
        new_facet_key = facet.key if facet is not None else None
        if new_control != self._hovered_control or new_facet_key != self._hovered_facet_key:
            self._hovered_control = new_control
            self._hovered_facet_key = new_facet_key
            if control_hit is not None:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                self.setToolTip(self.tr(control_hit[1]))
            elif facet is not None:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                self.setToolTip(self._facet_tooltip(facet))
            else:
                self.unsetCursor()
                self.setToolTip("")
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._pressing:
            was_dragging = self._dragging
            self._pressing = False
            self._dragging = False
            pos = event.position()
            if not was_dragging:
                control_hit = self._hit_control(pos)
                if control_hit is not None:
                    key = control_hit[0]
                    if key == "home":
                        iso_az, iso_el = VIEW_PRESETS["iso"]
                        self.animate_to(iso_az, iso_el)
                    elif key == "fit":
                        self._viewport.fit_view()
                    elif key == "rot_ccw":
                        self.rotate_90(clockwise=False)
                    elif key == "rot_cw":
                        self.rotate_90(clockwise=True)
                else:
                    facet = self._hit_facet(pos)
                    if facet is not None:
                        self.animate_to(facet.azimuth, facet.elevation)
            self.unsetCursor()
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)


__all__ = ["ViewCubeWidget"]
