"""Take the documentation's pictures of Studio, with numbered marks.

    python scripts/docs_screenshots.py project.suav

Studio runs on a virtual screen (xvfb), with its own plugins only and on a copy of the
project. Each mark is placed by the widget it names; the page says what the numbers are.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from enum import Enum, auto
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDockWidget, QTabWidget, QToolBar, QWidget

from setuav_studio.__main__ import _configure_opengl
from setuav_studio.api import StudioAPI
from setuav_studio.plugin import PluginManager
from setuav_studio.plugin.sources import built_in_candidate, built_in_modules
from setuav_studio.ui.shell import MainWindow
from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.theme import apply_theme
from setuav_studio.ui.viewport.viewport import StudioViewport

DOCS = Path(__file__).resolve().parent.parent / "docs"
ON_VIRTUAL_SCREEN = "SETUAV_DOCS_SCREENSHOTS"
WINDOW = (1440, 860)
PANELS = {"studio:project-explorer": 270, "studio:properties": 500}
# Pixels of a picture to one of the window, for screens with a high resolution.
SCALE = 2
MARK_COLOR = "#d02670"
MARK_RADIUS = 11
# A page shows a wider picture smaller, so its marks are drawn larger.
WIDE = 1050
PADDING = 12


class At(Enum):
    """Where a mark stands to what it names."""

    ABOVE = auto()
    RIGHT = auto()
    CENTER = auto()


Mark = tuple[QRect, At]


class Studio:
    """The Studio the pictures are taken of."""

    def __init__(self, project: Path) -> None:
        self.api = StudioAPI()
        self.window = MainWindow(self.api)
        self._plugins = PluginManager(self.api)
        self.window.action_manager.bind_plugin_manager(self._plugins)
        found = map(built_in_candidate, built_in_modules())
        self._plugins.discover(only={plugin.source_id for plugin in found if plugin})
        self.window.resize(*WINDOW)
        self.window.show()
        QTest.qWait(500)
        self.window.layout_manager.restore_dock_layout()
        panels = [self.panel(name) for name in PANELS]
        self.window.resizeDocks(panels, list(PANELS.values()), Qt.Orientation.Horizontal)
        self.window.project_controller.open_project(str(project))
        QTest.qWait(1500)
        self.viewport.fit_view()
        self.api.show_status("")

    @property
    def viewport(self) -> StudioViewport:
        return _child(self.window, StudioViewport)

    def panel(self, name: str) -> QDockWidget:
        return self.window._panels[name][1]

    def select(self, name: str) -> None:
        """Select the component called ``name``."""
        assert self.api.project is not None
        components = self.api.project.data["components"]
        self.api.set_selection(next(c for c in components if c["name"] == name))
        QTest.qWait(500)

    def place(self, widget: QWidget, part: QRect | None = None) -> QRect:
        """Where ``widget``, or a ``part`` of it, is in the window."""
        part = part or widget.rect()
        return QRect(widget.mapTo(self.window, part.topLeft()), part.size())

    def title(self, panel: QDockWidget) -> QRect:
        """Where the text of the title of ``panel`` is."""
        text = panel.fontMetrics().horizontalAdvance(panel.windowTitle())
        return self.place(panel, QRect(0, 0, text + 2 * PADDING, panel.widget().y()))

    def save(self, name: str, marks: Sequence[Mark], area: QRect | None = None) -> None:
        """Save the window, or an ``area`` of it with room for the marks, with ``marks``
        numbered from 1."""
        shown = area or self.window.rect()
        radius = MARK_RADIUS * max(1.0, shown.width() / WIDE)
        frame = QRectF(shown)
        if area is not None:
            for mark in marks:
                frame = frame.united(_circle(mark, radius))
            frame.adjust(-PADDING, -PADDING, PADDING, PADDING)
        picture = QPixmap(frame.size().toSize() * SCALE)
        picture.setDevicePixelRatio(SCALE)
        picture.fill(QColor(carbon.color("background")))
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(-frame.topLeft())
        painter.drawPixmap(shown.topLeft(), self.window.grab(shown))
        for number, mark in enumerate(marks, 1):
            _draw_mark(painter, number, mark, radius)
        painter.end()
        path = DOCS / name
        picture.save(str(path), quality=90)
        width = round(frame.width())
        print(f"{path.relative_to(DOCS.parent)}: {width} px, {path.stat().st_size // 1024} KB")


def _child[Kind: QWidget](parent: QWidget, kind: type[Kind]) -> Kind:
    child = parent.findChild(kind)
    assert child is not None
    return child


def _circle(mark: Mark, radius: float) -> QRectF:
    rect, at = QRectF(mark[0]), mark[1]
    if at is At.ABOVE:
        center = QPointF(rect.center().x(), rect.top() - 2.2 * radius)
    elif at is At.RIGHT:
        center = QPointF(rect.right() + 1.8 * radius, rect.center().y())
    else:
        center = rect.center()
    return QRectF(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius)


def _draw_mark(painter: QPainter, number: int, mark: Mark, radius: float) -> None:
    circle = _circle(mark, radius)
    if mark[1] is At.ABOVE:
        painter.setPen(QPen(QColor(MARK_COLOR), 1.5))
        painter.drawLine(circle.center(), QPointF(circle.center().x(), mark[0].top()))
    painter.setPen(QPen(Qt.GlobalColor.white, 1.5))
    painter.setBrush(QColor(MARK_COLOR))
    painter.drawEllipse(circle)
    font = QApplication.font()
    font.setPixelSize(round(1.2 * radius))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, str(number))


def _union(rects: Iterable[QRect]) -> QRect:
    whole = QRect()
    for rect in rects:
        whole = whole.united(rect)
    return whole


def interface(studio: Studio) -> None:
    window = studio.window
    studio.select("Main Wing")
    bars = sorted(
        (bar for bar in window.findChildren(QToolBar) if bar.isVisible() and bar.actions()),
        key=lambda bar: bar.x(),
    )
    # The groups of tools: a separator divides those of a bar.
    groups: list[QRect] = []
    for bar in bars:
        group = QRect()
        for action in [*bar.actions(), None]:
            if action is None or action.isSeparator():
                groups.append(group)
                group = QRect()
            else:
                group = group.united(studio.place(bar.widgetForAction(action)))
    tools = _union(groups)
    explorer, properties = map(studio.panel, PANELS)
    tabs = window.view_area.tabBar()
    bar, cube = studio.viewport.hud, studio.viewport.view_cube
    studio.save(
        "user-guide/images/interface.webp",
        [
            (tools, At.RIGHT),
            (studio.title(explorer), At.RIGHT),
            (studio.place(tabs, tabs.tabRect(0)), At.RIGHT),
            (studio.place(bar), At.ABOVE),
            (studio.place(cube), At.ABOVE),
            (studio.title(properties), At.RIGHT),
            (studio.place(window.status_manager.status_bar), At.CENTER),
        ],
    )
    studio.save("user-guide/images/toolbar.webp", [(group, At.ABOVE) for group in groups], tools)

    editor = _child(properties, QTabWidget)
    tabs = editor.tabBar()
    # A tab's icon is at its left end.
    icons = [QRect(tabs.tabRect(i).topLeft(), QSize(50, 0)) for i in range(tabs.count())]
    studio.save(
        "user-guide/images/properties.webp",
        [(studio.place(tabs, icon), At.ABOVE) for icon in icons],
        studio.place(editor, QRect(0, 0, editor.width(), 300)),
    )
    studio.save(
        "user-guide/images/viewer-bar.webp",
        [
            (studio.place(button), At.ABOVE)
            for button in (
                bar.solid_button,
                bar.wire_button,
                bar.trans_button,
                bar.colored_button,
                bar.mono_button,
                bar.grid_button,
                bar.projection_button,
                bar.layers_button,
                bar.cg_button,
                bar.screenshot_button,
            )
        ],
        studio.place(bar),
    )


def take(project: Path) -> None:
    _configure_opengl()
    app = QApplication([])
    apply_theme(app, carbon.DEFAULT_THEME)
    with tempfile.TemporaryDirectory() as folder:
        interface(Studio(Path(shutil.copy(project, folder))))


def main() -> int:
    if ON_VIRTUAL_SCREEN in os.environ:
        take(Path(sys.argv[1]))
        return 0
    environment = {
        **os.environ,
        ON_VIRTUAL_SCREEN: "1",
        "QT_QPA_PLATFORM": "xcb",
        "QT_SCALE_FACTOR": str(SCALE),
        "LIBGL_ALWAYS_SOFTWARE": "1",
    }
    width, height = (side * SCALE + 200 for side in WINDOW)
    screen = ["xvfb-run", "-a", "-s", f"-screen 0 {width}x{height}x24"]
    with tempfile.TemporaryDirectory() as settings:
        environment["SETUAV_STUDIO_DATA_DIR"] = settings
        return subprocess.run([*screen, sys.executable, *sys.argv], env=environment).returncode


if __name__ == "__main__":
    raise SystemExit(main())
