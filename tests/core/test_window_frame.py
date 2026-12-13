"""Studio's Carbon dialog frame, dialogs as Carbon modals and the viewer surface."""

import unittest

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QDialog, QLabel, QStyle, QVBoxLayout

from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.carbon_tokens import THEMES
from setuav_studio.ui.style.theme import apply_theme, tokens
from setuav_studio.ui.widget.window_frame import (
    TITLE_BAR_HEIGHT,
    DialogTitleBar,
    apply_window_frame,
)
from tests._common import get_qapp


class WindowFrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        apply_theme(self.app, carbon.DEFAULT_THEME)
        self.addCleanup(apply_theme, self.app, carbon.DEFAULT_THEME)

    def _dialog(self) -> QDialog:
        dialog = QDialog()
        self.addCleanup(dialog.deleteLater)
        dialog.setWindowTitle("Problems")
        QVBoxLayout(dialog).addWidget(QLabel("No problems"))
        return dialog

    def test_dialog_gets_a_carbon_title_bar_instead_of_the_system_frame(self) -> None:
        dialog = self._dialog()
        bar = apply_window_frame(dialog)

        self.assertIs(apply_window_frame(dialog), bar)
        self.assertTrue(dialog.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertEqual(dialog.contentsMargins().top(), TITLE_BAR_HEIGHT + 1)
        dialog.resize(400, 300)
        dialog.show()
        self.app.processEvents()
        self.assertIsInstance(bar, DialogTitleBar)
        self.assertEqual(bar.geometry().width(), 398)
        self.assertEqual(bar.title_label.text(), "Problems")
        dialog.setWindowTitle("Logs")
        self.assertEqual(bar.title_label.text(), "Logs")
        self.assertFalse(dialog.grab().isNull())
        bar.close_button.click()
        self.assertFalse(dialog.isVisible())

    def test_fixed_size_dialogs_do_not_resize_from_their_edges(self) -> None:
        dialog = self._dialog()
        bar = apply_window_frame(dialog)
        dialog.setFixedSize(300, 200)
        self.assertEqual(bar.resizer._edges(QPointF(1, 100)), Qt.Edge(0))
        dialog.setMinimumSize(100, 100)
        dialog.setMaximumSize(1000, 1000)
        self.assertEqual(bar.resizer._edges(QPointF(1, 100)), Qt.Edge.LeftEdge)

    def test_dialogs_are_layer_01_modals_with_text_only_buttons(self) -> None:
        dialog = self._dialog()
        dialog.ensurePolished()
        window = dialog.palette().color(QPalette.ColorRole.Window)
        self.assertEqual(window.name(), THEMES["g100"]["layer-01"])
        hint = self.app.style().styleHint(QStyle.StyleHint.SH_DialogButtonBox_ButtonsHaveIcons)
        self.assertEqual(hint, 0)

    def test_the_viewer_is_darker_than_the_panels_in_every_theme(self) -> None:
        for theme in THEMES:
            values = carbon.theme_tokens(theme)
            with self.subTest(theme=theme):
                apply_theme(self.app, theme)
                viewer = QColor(tokens()["viewer"]).lightness()
                self.assertLess(viewer, QColor(values["layer-01"]).lightness())


if __name__ == "__main__":
    unittest.main()
