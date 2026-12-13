import unittest

from setuav_studio.ui.settings.settings_pages import StudioSettings
from setuav_studio.ui.style.icons import application_icon
from tests._common import get_qapp


class ThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = get_qapp()

    def test_settings_defaults(self) -> None:
        settings = StudioSettings()
        self.assertEqual(settings.reopen_last_project, False)
        self.assertEqual(settings.recent_project_limit, 10)

    def test_application_icon_is_available(self) -> None:
        self.assertFalse(application_icon().isNull())

    def test_existing_widgets_take_the_theme_font(self) -> None:
        from PySide6.QtWidgets import QLabel, QMainWindow, QTableWidget, QTreeWidget

        from setuav_studio.ui.style.theme import apply_theme

        app = get_qapp()
        win = QMainWindow()
        tree = QTreeWidget(win)
        table = QTableWidget(1, 1, win)
        label = QLabel("Test", win)
        menu_bar = win.menuBar()
        menu_bar.addMenu("File")

        apply_theme(app)
        for widget in (win, menu_bar, tree, table, label):
            self.assertEqual(widget.font().family(), app.font().family())
            self.assertEqual(widget.font().pointSizeF(), app.font().pointSizeF())
        win.deleteLater()

    def test_chart_series_and_axes_take_the_theme_colors(self) -> None:
        from PySide6.QtCore import Qt

        from setuav_studio.ui.style.theme import apply_theme, chart_color, tokens
        from setuav_studio.ui.widget.chart import StudioChartWidget

        app = get_qapp()
        apply_theme(app)
        widget = StudioChartWidget("Theme test")
        axis_x = widget.create_axis("X")
        axis_y = widget.create_axis("Y")
        widget.chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
        widget.chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
        series = widget.create_line_series("CL", "blue")
        widget.add_line_series(series, axis_x, axis_y)
        widget.update_theme_style()
        self.assertEqual(series.pen().color().name(), chart_color("blue"))
        self.assertEqual(widget.axes()[0].linePenColor().name(), tokens()["text_dim"])
        widget.deleteLater()


if __name__ == "__main__":
    unittest.main()
