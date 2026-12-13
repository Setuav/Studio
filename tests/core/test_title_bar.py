import unittest

from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QMainWindow, QWidget

from setuav_studio.api import StudioAPI
from setuav_studio.ui.shell import MainWindow
from setuav_studio.ui.shell.title_bar import (
    RESIZE_BORDER,
    TITLE_BAR_HEIGHT,
    FrameResizer,
    TitleBar,
)
from setuav_studio.ui.style.theme import apply_theme
from setuav_studio.ui.widget.table import PropertyTableMixin
from tests._common import get_qapp


class TitleBarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = get_qapp()
        apply_theme(cls._app)

    def test_main_window_is_frameless_with_the_menu_in_its_title_bar(self) -> None:
        window = MainWindow(StudioAPI())
        self.addCleanup(window.deleteLater)

        self.assertTrue(window.windowFlags() & Qt.WindowType.FramelessWindowHint)
        title_bar = window.menuWidget()
        self.assertIsInstance(title_bar, TitleBar)
        assert isinstance(title_bar, TitleBar)
        self.assertIs(window.menuBar(), title_bar.menu_bar)
        self.assertEqual(title_bar.height(), TITLE_BAR_HEIGHT)
        menus = [action.text().replace("&", "") for action in window.menuBar().actions()]
        self.assertIn("File", menus)

    def test_title_sits_between_the_menu_and_the_window_buttons(self) -> None:
        window = MainWindow(StudioAPI())
        self.addCleanup(window.deleteLater)
        window.resize(1280, 720)
        window.setWindowTitle("wing — Setuav Studio")
        window.show()
        self._app.processEvents()

        title_bar = window.title_bar
        rect = title_bar.title_rect()
        self.assertGreater(rect.left(), title_bar.menu_bar.geometry().right())
        self.assertLess(rect.right(), title_bar.minimize_button.geometry().left())
        self.assertFalse(title_bar.grab().isNull())

    def test_maximize_button_follows_the_window_state(self) -> None:
        window = QMainWindow()
        self.addCleanup(window.deleteLater)
        title_bar = TitleBar(window)
        window.setMenuWidget(title_bar)

        self.assertEqual(title_bar.maximize_button.kind, "maximize")
        window.setWindowState(Qt.WindowState.WindowMaximized)
        title_bar.sync_window_state()
        self.assertEqual(title_bar.maximize_button.kind, "restore")
        self.assertEqual(title_bar.maximize_button.toolTip(), "Restore")

    def test_edges_resize_only_a_normal_window(self) -> None:
        window = QMainWindow()
        self.addCleanup(window.deleteLater)
        window.resize(800, 600)
        resizer = FrameResizer(window)

        self.assertEqual(resizer._edges(QPointF(400, 300)), Qt.Edge(0))
        self.assertEqual(resizer._edges(QPointF(1, 300)), Qt.Edge.LeftEdge)
        self.assertEqual(resizer._edges(QPointF(799, 599)), Qt.Edge.RightEdge | Qt.Edge.BottomEdge)
        self.assertEqual(resizer._edges(QPointF(400, RESIZE_BORDER)), Qt.Edge(0))
        window.setWindowState(Qt.WindowState.WindowMaximized)
        self.assertEqual(resizer._edges(QPointF(1, 1)), Qt.Edge(0))


class PropertyTableHeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = get_qapp()

    def test_key_value_tables_have_no_column_header(self) -> None:
        class Editor(PropertyTableMixin, QWidget):
            pass

        table = Editor._property_table([("span", "Span"), ("chord", "Chord")])
        self.addCleanup(table.deleteLater)

        self.assertTrue(table.horizontalHeader().isHidden())
        rows = table.verticalHeader().defaultSectionSize() * 2
        self.assertEqual(table.height(), rows + 2)


if __name__ == "__main__":
    unittest.main()
