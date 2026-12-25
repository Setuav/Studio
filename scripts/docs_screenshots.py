"""Take the documentation's pictures of Studio, with numbered marks.

    python scripts/docs_screenshots.py project.suav [page ...] [--language tr]

A page is one of the functions listed in ``take``; without any, it takes all pictures.
Those of another language than English are beside the English ones: ``design.tr.webp``.
The names here are English; ``called`` gives those the interface shows.
Studio runs on a virtual screen (xvfb), with its own plugins only and on a copy of the
project, a clean talon_v2 with an Alpha Sweep and a Level Flight that ran. Each mark
is placed by the widget it names; the page says what the numbers are.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from argparse import ArgumentParser
from collections.abc import Sequence
from enum import Enum, auto
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPen, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QDockWidget,
    QGroupBox,
    QScrollArea,
    QTableWidget,
    QTabWidget,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from plugins.electrical_propulsion.ui.catalog_dialog import ComponentCatalogDialog
from setuav_studio import Project
from setuav_studio.__main__ import _configure_opengl
from setuav_studio.api import StudioAPI
from setuav_studio.plugin import PluginManager
from setuav_studio.plugin.sources import built_in_candidate, built_in_modules
from setuav_studio.ui.dialog.expression_dialog import AdvancedExpressionDialog
from setuav_studio.ui.editor.vehicle import VehicleSummaryEditor
from setuav_studio.ui.language import ENGLISH, language, use_language
from setuav_studio.ui.shell import MainWindow
from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.theme import apply_theme
from setuav_studio.ui.viewport.viewport import StudioViewport
from setuav_studio.ui.widget.section import SectionTitle

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
ON_VIRTUAL_SCREEN = "SETUAV_DOCS_SCREENSHOTS"
WINDOW = QSize(1440, 860)
SMALL_WINDOW = QSize(1280, 740)
EXPLORER, PROPERTIES = "studio:project-explorer", "studio:properties"
# Pixels of a picture to one of the window, for screens with a high resolution.
SCALE = 2
MARK_COLOR = "#d02670"
MARK_RADIUS = 11
# A page shows a wider picture smaller, so its marks are drawn larger.
WIDE = 1050
PADDING = 12

SCRIPT = '''"""Prints the area and aspect ratio of the wing over its span."""

from setuav_studio import Column, Length, Project, Table, save

talon = Project.active()
half_spans = [Length.mm(value) for value in (600, 700, 800)]

variants = []
for half_span in half_spans:
    variant = talon.copy()
    variant.half_span = half_span
    variants.append(variant)

table = Table(
    "Wing",
    span=Column("Span", [variant.main_wing.span for variant in variants]),
    area=Column("Area", [variant.main_wing.area for variant in variants]),
    ratio=Column("Aspect ratio", [variant.main_wing.aspect_ratio for variant in variants]),
)
print(table)
save(table)
'''


class At(Enum):
    """Where a mark stands to what it names."""

    ABOVE = auto()
    BELOW = auto()
    LEFT = auto()
    RIGHT = auto()
    CENTER = auto()


class Mark(NamedTuple):
    """Names ``widget``, or the ``part`` of it."""

    widget: QWidget
    at: At
    part: QRect | None = None


class Studio:
    """The Studio the pictures are taken of."""

    def __init__(self) -> None:
        self.api = StudioAPI()
        self.window = MainWindow(self.api)
        self._plugins = PluginManager(self.api)
        self.window.action_manager.bind_plugin_manager(self._plugins)
        found = map(built_in_candidate, built_in_modules())
        self._plugins.discover(only={plugin.source_id for plugin in found if plugin})
        self.window.show()
        QTest.qWait(500)
        self.window.layout_manager.restore_dock_layout()

    def open(self, project: Path) -> None:
        if self.api.project is not None:
            # A copy too; Studio would ask about its changes.
            self.window.project_controller.save_project()
        self.window.project_controller.open_project(str(project))
        QTest.qWait(1500)
        self.api.show_status("")

    def resize(self, size: QSize) -> None:
        """Resize the window, with its panels in proportion."""
        self.window.resize(size)
        panels = [self.panel(EXPLORER), self.panel(PROPERTIES)]
        widths = [270, 500 if size == WINDOW else 400]
        self.window.resizeDocks(panels, widths, Qt.Orientation.Horizontal)
        QTest.qWait(300)
        self.viewport.fit_view()
        QTest.qWait(300)

    @property
    def viewport(self) -> StudioViewport:
        return child(self.window, StudioViewport)

    def panel(self, name: str) -> QDockWidget:
        return self.window._panels[name][1]

    def title(self, name: str) -> Mark:
        """A mark after the title of the panel ``name``."""
        panel = self.panel(name)
        text = panel.fontMetrics().horizontalAdvance(panel.windowTitle())
        title = QRect(0, 0, text + 2 * PADDING, panel.widget().y())
        return Mark(panel, At.RIGHT, title)

    @property
    def tree(self) -> QTreeWidget:
        return child(self.panel(EXPLORER), QTreeWidget)

    def item(self, *path: str) -> QTreeWidgetItem:
        """The item of the Project Explorer at ``path``, of the names from the first one
        no other item before it has."""
        flags = Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive
        item = next(item for name in called(path[0]) for item in self.tree.findItems(name, flags))
        for name in path[1:]:
            children = [there(item.child(index)) for index in range(item.childCount())]
            item = next(one for one in children if one.text(0) in called(name))
        return item

    def select(self, *path: str) -> None:
        self.tree.setCurrentItem(self.item(*path))
        QTest.qWait(700)

    def tool(self, title: str) -> QWidget:
        """The toolbar's button called ``title``."""
        return next(
            there(bar.widgetForAction(action))
            for bar in self.window.findChildren(QToolBar)
            for action in bar.actions()
            if action.text() in called(title)
        )

    def press(self, title: str) -> None:
        QTest.mouseClick(self.tool(title), Qt.MouseButton.LeftButton)
        QTest.qWait(700)

    def properties(self, tab: int = 0) -> QWidget:
        """The whole page of ``tab`` in Properties, also what is scrolled away."""
        panel = self.panel(PROPERTIES)
        tabs = child(panel, QTabWidget)
        tabs.setCurrentIndex(tab)
        QTest.qWait(500)
        return there(child(there(tabs.currentWidget()), QScrollArea).widget())


def called(text: str) -> set[str]:
    """What the interface calls ``text`` in any of its places, and ``text`` itself, the
    name of something in the project."""
    return {text} | {
        "".join(there(message.find("translation")).itertext())
        for file in ROOT.glob(f"src/**/translations/*{language()}.ts")
        for message in ElementTree.parse(file).iter("message")
        if message.findtext("source") == text
    }


def there[Kind](found: Kind | None) -> Kind:
    assert found is not None
    return found


def child[Kind: QWidget](parent: QWidget, kind: type[Kind]) -> Kind:
    return there(parent.findChild(kind))


def section(page: QWidget, title: str) -> Mark:
    """A mark at the section of ``page`` called ``title``."""
    titles = page.findChildren(SectionTitle)
    return Mark(next(one for one in titles if one.label.text() in called(title)), At.LEFT)


def row(page: QWidget, label: str) -> Mark:
    """A mark at the row called ``label``, of the first table that has one."""
    names = called(label)
    for table in page.findChildren(QTableWidget):
        for index in range(table.rowCount()):
            cells = [table.item(index, column) for column in range(table.columnCount())]
            cells.append(table.verticalHeaderItem(index))
            if any(cell.text() in names for cell in cells if cell):
                top, height = table.rowViewportPosition(index), table.rowHeight(index)
                return Mark(table.viewport(), At.LEFT, QRect(0, top, 1, height))
    raise LookupError(label)


def used(page: QWidget) -> QRect:
    """The part of ``page`` down to its last table."""
    tables = [one for one in page.findChildren(QTableWidget) if one.isVisible()]
    bottom = max(one.mapTo(page, one.rect().bottomLeft()).y() for one in tables)
    return QRect(0, 0, page.width(), min(page.height(), bottom + PADDING))


def button(page: QWidget, tip: str) -> QAbstractButton:
    """The button of ``page`` with the text or the tooltip ``tip``."""
    buttons = page.findChildren(QAbstractButton)
    return next(one for one in buttons if called(tip) & {one.text(), one.toolTip()})


def save(name: str, widget: QWidget, marks: Sequence[Mark] = (), part: QRect | None = None) -> None:
    """Save ``widget``, or a ``part`` of it, with ``marks`` numbered from 1; the picture
    has room for those that stand outside."""
    area = part or widget.rect()
    radius = MARK_RADIUS * max(1.0, area.width() / WIDE)
    places = [(_place(widget, area, mark), mark.at) for mark in marks]
    frame = QRectF(area)
    for rect, at in places:
        frame = frame.united(_circle(rect, at, radius))
    if frame != QRectF(area):
        frame.adjust(-PADDING, -PADDING, PADDING, PADDING)
    picture = QPixmap(frame.size().toSize() * SCALE)
    picture.setDevicePixelRatio(SCALE)
    picture.fill(QColor(carbon.color("background")))
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(-frame.topLeft())
    painter.drawPixmap(area.topLeft(), widget.grab(area))
    for number, (rect, at) in enumerate(places, 1):
        _draw_mark(painter, number, rect, at, radius)
    painter.end()
    path = DOCS / f"{name}{'' if language() == ENGLISH else f'.{language()}'}.webp"
    picture.save(str(path), quality=90)
    print(
        f"{path.relative_to(DOCS)}: {round(frame.width())} px, {path.stat().st_size // 1024} KB",
        flush=True,
    )


def _place(widget: QWidget, area: QRect, mark: Mark) -> QRectF:
    part = mark.part or mark.widget.rect()
    place = QRect(mark.widget.mapTo(widget, part.topLeft()), part.size())
    if mark.at is At.LEFT:
        # Beside the picture, whatever the place's own left edge.
        place.setLeft(area.left())
    return QRectF(place)


def _circle(rect: QRectF, at: At, radius: float) -> QRectF:
    center = {
        At.ABOVE: QPointF(rect.center().x(), rect.top() - 2 * radius),
        At.BELOW: QPointF(rect.center().x(), rect.bottom() + 2.2 * radius),
        At.LEFT: QPointF(rect.left() - 2.2 * radius, rect.center().y()),
        At.RIGHT: QPointF(rect.right() + 1.8 * radius, rect.center().y()),
        At.CENTER: rect.center(),
    }[at]
    return QRectF(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius)


def _draw_mark(painter: QPainter, number: int, rect: QRectF, at: At, radius: float) -> None:
    circle = _circle(rect, at, radius)
    ends = {
        At.ABOVE: QPointF(circle.center().x(), rect.top()),
        At.BELOW: QPointF(circle.center().x(), rect.bottom()),
        At.LEFT: QPointF(rect.left() + 4, circle.center().y()),
    }
    if at in ends:
        painter.setPen(QPen(QColor(MARK_COLOR), 1.5))
        painter.drawLine(circle.center(), ends[at])
    painter.setPen(QPen(Qt.GlobalColor.white, 1.5))
    painter.setBrush(QColor(MARK_COLOR))
    painter.drawEllipse(circle)
    font = QApplication.font()
    font.setPixelSize(round(1.2 * radius))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, str(number))


def interface(studio: Studio) -> None:
    studio.resize(WINDOW)
    window = studio.window
    save("user-guide/images/design", window)
    studio.select("Main Wing")
    # The groups of tools: a separator divides those of a toolbar.
    groups: list[QRect] = []
    bars = [bar for bar in window.findChildren(QToolBar) if bar.isVisible() and bar.actions()]
    for bar in sorted(bars, key=lambda bar: bar.x()):
        group = QRect()
        for action in [*bar.actions(), None]:
            if action is None or action.isSeparator():
                groups.append(group)
                group = QRect()
            else:
                tool = bar.widgetForAction(action)
                group = group.united(QRect(tool.mapTo(window, QPoint()), tool.size()))
    tools = groups[0].united(groups[-1])
    tabs = window.view_area.tabBar()
    bar, cube = studio.viewport.hud, studio.viewport.view_cube
    save(
        "user-guide/images/interface",
        window,
        [
            Mark(window, At.RIGHT, tools),
            studio.title(EXPLORER),
            Mark(tabs, At.RIGHT, tabs.tabRect(0)),
            Mark(bar, At.ABOVE),
            Mark(cube, At.ABOVE),
            studio.title(PROPERTIES),
            Mark(window.status_manager.status_bar, At.CENTER),
        ],
    )
    save(
        "user-guide/images/toolbar",
        window,
        [Mark(window, At.ABOVE, group) for group in groups],
        tools,
    )
    editor = child(studio.panel(PROPERTIES), QTabWidget)
    tabs = editor.tabBar()
    # A tab's icon is at its left end.
    icons = [QRect(tabs.tabRect(i).topLeft(), QSize(50, 1)) for i in range(tabs.count())]
    save(
        "user-guide/images/properties",
        editor,
        [Mark(tabs, At.ABOVE, icon) for icon in icons],
        QRect(0, 0, editor.width(), 300),
    )
    buttons = (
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
    save("user-guide/images/viewer-bar", bar, [Mark(button, At.ABOVE) for button in buttons])


def parametric_model(studio: Studio) -> None:
    dialog = AdvancedExpressionDialog(
        studio.api, "=2 * half_span", result_unit="mm", parent=studio.window
    )
    _show(dialog)
    there(dialog.comp_tree.topLevelItem(1)).setExpanded(True)
    QTest.qWait(200)
    boxes = dialog.findChildren(QGroupBox)
    save(
        "user-guide/images/formula-assistant",
        dialog,
        [
            Mark(box, At.LEFT, QRect(0, 0, 1, 20))
            for title in ("Expression", "Insert", "Live Evaluation Result")
            for box in boxes
            if box.title() in called(title)
        ],
    )
    dialog.close()


def modeling(studio: Studio) -> None:
    studio.resize(WINDOW)
    studio.select("Main Wing")
    page = studio.properties()
    save(
        "modeling/images/lifting-surface",
        page,
        [
            section(page, "Sections"),
            Mark(button(page, "Split selected section into two panels"), At.LEFT),
            section(page, "Planform"),
            row(page, "Span"),
            section(page, "Angles"),
            section(page, "Airfoil Shaping"),
        ],
    )
    page = studio.properties(1)
    save(
        "modeling/images/transform",
        page,
        [
            row(page, label)
            for label in ("Attached to", "Anchor", "Symmetry", "Position", "Rotation", "Color")
        ],
        used(page),
    )
    studio.properties()
    studio.select("Aileron")
    page = studio.properties()
    save(
        "modeling/images/control-surface",
        page,
        [
            row(page, label)
            for label in ("Function", "Sizing Driver Mode", "Hinge Mode", "Deflection Angle")
        ],
        used(page),
    )
    dialog = ComponentCatalogDialog("motor", studio.window)
    _show(dialog)
    dialog.motor_search.setText("sunnysky x2820")
    QTest.qWait(700)
    dialog.motor_view.selectRow(0)
    QTest.qWait(200)
    save(
        "modeling/images/motor-catalog",
        dialog,
        [
            Mark(dialog.motor_search, At.LEFT),
            Mark(dialog.motor_view, At.LEFT, QRect(0, 0, 1, 90)),
            Mark(dialog.apply_btn, At.ABOVE),
        ],
    )
    dialog.close()


def analyses(studio: Studio) -> None:
    studio.resize(SMALL_WINDOW)
    studio.item("Vehicle").setExpanded(False)
    studio.select("Level Flight")
    results = [studio.item("Level Flight", name) for name in ("Tables", "Plots")]
    first, last = (studio.tree.visualItemRect(item) for item in results)
    save(
        "analyses/images/analysis",
        studio.window,
        [
            Mark(studio.tool("Add Flight Performance Analysis"), At.ABOVE),
            studio.title(PROPERTIES),
            Mark(studio.tool("Run Analysis"), At.ABOVE),
            Mark(studio.tree.viewport(), At.CENTER, first.united(last)),
        ],
    )
    # The results take the room of the properties.
    studio.panel(PROPERTIES).hide()
    for name, group in (("tables", "Tables"), ("plots", "Plots")):
        studio.select("Level Flight", group)
        QTest.qWait(1000)
        save(f"analyses/images/{name}", studio.window.view_area)
    studio.window.result_views.clear_all()
    studio.panel(PROPERTIES).show()


def scripts(studio: Studio) -> None:
    studio.resize(SMALL_WINDOW)
    script = studio.api.add_script("wing_area", SCRIPT)
    studio.panel(PROPERTIES).hide()
    studio.select("wing_area.py")
    panel = studio.window.script_views.open(script)
    panel.run_button.click()
    QTest.qWait(5000)
    for group in ("Vehicle", "Analyses"):
        studio.item(group).setExpanded(False)
    studio.item("wing_area.py", "Tables").setExpanded(True)
    corner = QRect(panel.editor.width() - 60, 10, 30, 30)
    save(
        "user-guide/images/script",
        studio.window,
        [
            Mark(panel.status, At.RIGHT),
            Mark(panel.editor, At.CENTER, corner),
            Mark(panel.output_title, At.CENTER),
            Mark(
                studio.tree.viewport(),
                At.CENTER,
                studio.tree.visualItemRect(studio.item("wing_area.py", "Tables")),
            ),
        ],
    )
    studio.panel(PROPERTIES).show()


def first_design(studio: Studio) -> None:
    assert studio.api.project is not None
    airframe, finished = _steps(studio.api.project.path)
    studio.open(airframe)
    studio.resize(WINDOW)
    studio.select("Main Wing")
    studio.properties(1)
    parts = ("Add Fuselage", "Add Lifting Surface", "Add Control Surface")
    save(
        "getting-started/images/airframe",
        studio.window,
        [Mark(studio.tool(part), At.ABOVE) for part in parts],
    )
    studio.open(finished)
    studio.resize(SMALL_WINDOW)
    studio.select("Motor")
    parts = ("Add Propulsor", "Add Battery", "Add Point Mass")
    save(
        "getting-started/images/propulsion",
        studio.window,
        [Mark(studio.tool(part), At.BELOW) for part in parts],
    )
    studio.select("Vehicle")
    tree = studio.tree
    summary = child(child(studio.panel(PROPERTIES), VehicleSummaryEditor), QTableWidget)
    save(
        "getting-started/images/balance",
        studio.window,
        [
            Mark(tree.viewport(), At.RIGHT, tree.visualItemRect(studio.item("Vehicle"))),
            Mark(summary, At.CENTER),
            Mark(studio.viewport.hud.cg_button, At.ABOVE),
        ],
    )


def _steps(project: Path) -> tuple[Path, Path]:
    """The design as First Design builds it: its airframe, and with all its parts."""
    paths = []
    for step in ("airframe", "finished"):
        design = Project.open(project)
        design.main_wing.span = design.main_wing.span  # without its formula
        for name in ("half_span", "c_1", "alpha_sweep", "level_flight"):
            delattr(design, name)
        if step == "airframe":
            for name in ("main_propulsor", "lipo_battery", "esc"):
                delattr(design, name)
        path = project.parent / step / "first_design.suav"
        path.parent.mkdir()
        design.save(path)
        paths.append(path)
    return paths[0], paths[1]


def _show(dialog: QDialog) -> None:
    dialog.resize(760, 560)
    dialog.show()
    QTest.qWait(800)


def take(project: Path, pages: Sequence[str], code: str) -> None:
    _configure_opengl()
    app = QApplication([])
    use_language(code)
    apply_theme(app, carbon.DEFAULT_THEME)
    # Nothing under the mouse is drawn as hovered.
    QCursor.setPos(WINDOW.width() + 50, WINDOW.height() + 50)
    for page in ("analyses", "getting-started", "modeling", "user-guide"):
        (DOCS / page / "images").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        studio = Studio()
        studio.open(Path(shutil.copy(project, folder)))
        for take_page in (interface, parametric_model, modeling, analyses, scripts, first_design):
            if not pages or take_page.__name__ in pages:
                take_page(studio)


def main() -> int:
    parser = ArgumentParser()
    parser.add_argument("project", type=Path)
    parser.add_argument("pages", nargs="*")
    parser.add_argument("--language", default=ENGLISH)
    arguments = parser.parse_args()
    if ON_VIRTUAL_SCREEN in os.environ:
        take(arguments.project, arguments.pages, arguments.language)
        # Without the questions a window asks as it closes.
        sys.stdout.flush()
        os._exit(0)
    environment = {
        **os.environ,
        ON_VIRTUAL_SCREEN: "1",
        "QT_QPA_PLATFORM": "xcb",
        "QT_SCALE_FACTOR": str(SCALE),
        "LIBGL_ALWAYS_SOFTWARE": "1",
    }
    size = WINDOW * SCALE + QSize(200, 200)
    screen = ["xvfb-run", "-a", "-s", f"-screen 0 {size.width()}x{size.height()}x24"]
    with tempfile.TemporaryDirectory() as settings:
        environment["SETUAV_STUDIO_DATA_DIR"] = settings
        return subprocess.run([*screen, sys.executable, *sys.argv], env=environment).returncode


if __name__ == "__main__":
    raise SystemExit(main())
