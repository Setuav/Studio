import re
import unittest
from importlib import resources
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDockWidget,
    QDoubleSpinBox,
    QGroupBox,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QPushButton,
    QRadioButton,
    QStyle,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.carbon import THEME
from setuav_studio.ui.style.theme import (
    apply_theme,
    semantic_color,
    table_header_height,
    table_row_height,
    tokens,
)
from setuav_studio.ui.widget.button import button_bar, set_button_role, set_swatch_button
from setuav_studio.ui.widget.table import ExpressionPropertyCell, PropertyTableMixin
from tests._common import get_qapp


class CarbonStyleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = get_qapp()

    def test_a_tree_rename_editor_hides_the_name_it_edits(self) -> None:
        apply_theme(self._app, carbon.DEFAULT_THEME)
        tree = QTreeWidget()
        self.addCleanup(tree.deleteLater)
        self.addCleanup(tree.close)
        item = QTreeWidgetItem(["Main Wing"])
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
        tree.addTopLevelItem(item)
        tree.show()
        tree.editItem(item, 0)
        self._app.processEvents()
        editor = tree.findChild(QLineEdit)
        assert editor is not None
        image = editor.grab().toImage()
        # A filled Carbon field, not a see-through box over the old name.
        self.assertEqual(
            image.pixelColor(image.width() - 4, image.height() // 2).name(),
            carbon.color("field-02").name(),
        )

    def test_plex_fonts_are_bundled(self) -> None:
        font_root = resources.files("setuav_studio").joinpath("assets", "fonts", "IBMPlex")
        for name in (
            "IBMPlexSans-Light.ttf",
            "IBMPlexSans-Regular.ttf",
            "IBMPlexSans-Italic.ttf",
            "IBMPlexSans-SemiBold.ttf",
            "IBMPlexSans-SemiBoldItalic.ttf",
            "IBMPlexMono-Regular.ttf",
            "OFL.txt",
        ):
            self.assertTrue(font_root.joinpath(name).is_file(), name)

    def test_the_theme_is_carbon_gray_100(self) -> None:
        app = get_qapp()
        apply_theme(app)

        self.assertIsInstance(app.style(), carbon.CarbonStyle)
        self.assertEqual(app.styleSheet(), "")
        self.assertEqual(app.palette().color(QPalette.ColorRole.Window).name(), "#161616")
        self.assertEqual(tokens()["window"], THEME["background"])
        self.assertEqual(semantic_color("primary"), THEME["button-primary"])
        self.assertEqual(app.font().family(), carbon.SANS_FAMILY)
        self.assertEqual(app.font(), carbon.text_font(carbon.TextRole.BODY))
        self.assertEqual(table_row_height(), 24)
        self.assertEqual(table_header_height(), 24)
        tree_palette = app.palette("QTreeView")  # type: ignore[call-overload]
        self.assertEqual(
            tree_palette.color(QPalette.ColorRole.Highlight).name(), THEME["layer-selected-01"]
        )

    def test_a_color_swatch_is_a_square_at_the_buttons_left_edge(self) -> None:
        apply_theme(self._app)
        swatch = QColor("#1A5FB4")
        button = QPushButton("#1A5FB4")
        self.addCleanup(button.close)
        set_swatch_button(button, swatch.name())
        button.resize(160, 32)
        image = button.grab().toImage()
        side = image.height()
        # The square fills the button's height from its left edge, corners included.
        for x, y in ((0, 0), (side - 1, 0), (0, side - 1), (side - 1, side - 1)):
            self.assertEqual(image.pixelColor(x, y).name(), swatch.name(), (x, y))
        self.assertNotEqual(image.pixelColor(side + 1, side // 2).name(), swatch.name())

    def test_buttons_in_a_button_bar_never_touch(self) -> None:
        from PySide6.QtWidgets import QPushButton

        top, left, right, bottom = (QPushButton(text) for text in "ABCD")
        bar = button_bar(top, (left, right), bottom)
        self.addCleanup(bar.deleteLater)
        self.addCleanup(bar.close)
        bar.resize(400, bar.sizeHint().height())
        bar.show()
        get_qapp().processEvents()
        self.assertEqual(top.y(), carbon.GAP)
        self.assertEqual(left.y() - top.geometry().bottom() - 1, carbon.GAP)
        self.assertEqual(right.x() - left.geometry().right() - 1, carbon.GAP)
        self.assertEqual(left.width(), right.width())
        self.assertEqual(bottom.y() - left.geometry().bottom() - 1, carbon.GAP)

    def test_tables_draw_no_grid(self) -> None:
        app = get_qapp()
        apply_theme(app)
        table = PropertyTableMixin._table(["Property", "Value"])
        table.show()
        app.processEvents()
        self.assertFalse(table.showGrid())
        table.close()
        table.deleteLater()

    def test_panel_title_bars_are_carbon_panel_headers(self) -> None:
        app = get_qapp()
        apply_theme(app)
        window = QMainWindow()
        dock = QDockWidget("Properties", window)
        dock.setWidget(QWidget())
        window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        style = app.style()
        for icon in (
            QStyle.StandardPixmap.SP_TitleBarCloseButton,
            QStyle.StandardPixmap.SP_TitleBarNormalButton,
        ):
            self.assertFalse(style.standardIcon(icon).isNull())
        margin = style.pixelMetric(QStyle.PixelMetric.PM_DockWidgetTitleMargin, None, dock)
        self.assertGreater(margin, 0)
        self.assertFalse(window.grab().isNull())
        window.deleteLater()

    def test_every_control_paints_in_carbon(self) -> None:
        """Each control kind Carbon restyles, in its states, paints without
        errors (every token the style names must exist)."""
        app = get_qapp()
        apply_theme(app)
        page = QWidget()
        layout = QVBoxLayout(page)
        primary = QPushButton("Build")
        set_button_role(primary, "primary")
        flat = QPushButton("Ghost")
        flat.setFlat(True)
        disabled = QPushButton("Disabled")
        disabled.setEnabled(False)
        tool = QToolButton()
        tool.setCheckable(True)
        tool.setChecked(True)
        read_only = QLineEdit("Read only")
        read_only.setReadOnly(True)
        editable = QComboBox()
        editable.setEditable(True)
        editable.addItems(["M3", "M2.5"])
        combo = QComboBox()
        combo.addItems(["Wing flush", "Wing root"])
        partial = QCheckBox("Partial")
        partial.setTristate(True)
        partial.setCheckState(Qt.CheckState.PartiallyChecked)
        radio = QRadioButton("Upright")
        radio.setChecked(True)
        tabs = QTabWidget()
        tabs.addTab(QWidget(), "Geometry")
        tabs.addTab(QWidget(), "Analysis")
        table = PropertyTableMixin._table(["Property", "Value"])
        table.setRowCount(2)
        table.setCellWidget(0, 1, ExpressionPropertyCell(18.0, quantity="length"))
        table.setCellWidget(1, 1, QComboBox())
        table.selectRow(0)
        tree = QTreeWidget()
        parent = QTreeWidgetItem(tree, ["Main wing"])
        child = QTreeWidgetItem(parent, ["Spar"])
        tree.expandAll()
        tree.setCurrentItem(child)
        listing = QListWidget()
        listing.addItems([f"Item {index}" for index in range(30)])
        listing.setCurrentRow(1)
        listing.setFixedHeight(80)
        group = QGroupBox("Group")
        for widget in (
            primary,
            QPushButton("Cancel"),
            flat,
            disabled,
            tool,
            QLineEdit("120.5"),
            read_only,
            combo,
            editable,
            QDoubleSpinBox(),
            QCheckBox("Unchecked"),
            partial,
            radio,
            tabs,
            table,
            tree,
            listing,
            group,
        ):
            layout.addWidget(widget)
        # PySide re-raises errors of the style's Python overrides in the
        # caller, so a broken paint fails here.
        page.show()
        app.processEvents()
        self.assertFalse(page.grab().isNull())
        menu = QMenu(page)
        menu.addAction("Add feature")
        menu.addSeparator()
        checked = menu.addAction("Show cut planes")
        checked.setCheckable(True)
        checked.setChecked(True)
        menu.adjustSize()
        self.assertFalse(menu.grab().isNull())
        page.close()
        page.deleteLater()

    def test_the_style_names_only_existing_tokens(self) -> None:
        source = Path(carbon.__file__).read_text(encoding="utf-8")
        names = set(re.findall(r'color\(\s*f?"([a-z0-9{}-]+)"', source))
        for name in names:
            variants = (
                [name.replace("{kind}", kind) for kind in ("primary", "secondary")]
                if "{kind}" in name
                else [name]
            )
            for variant in variants:
                carbon.color(variant)  # Raises KeyError for an unknown token.

    def test_toolbar_paints_bottom_divider(self) -> None:
        from PySide6.QtWidgets import QMainWindow, QToolBar

        from setuav_studio.ui.style import apply_theme

        app = self._app
        apply_theme(app, "g100")
        window = QMainWindow()
        toolbar = QToolBar("Tools", window)
        toolbar.addAction("Action")
        window.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)
        window.resize(300, 120)
        window.show()
        app.processEvents()
        try:
            image = toolbar.grab().toImage()
            self.assertEqual(
                image.pixelColor(image.width() // 2, image.height() - 1).name(),
                carbon.color("border-subtle-01").name(),
            )
        finally:
            window.close()
            window.deleteLater()


if __name__ == "__main__":
    unittest.main()
