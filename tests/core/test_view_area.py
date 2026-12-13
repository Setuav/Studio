"""The view area opens each view once and shows a close button only on the
current tab."""

from __future__ import annotations

import unittest

from PySide6.QtWidgets import QLabel, QStyle, QTabBar

from setuav_studio.ui.shell.view_area import ViewArea
from tests._common import get_qapp


class ViewAreaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        self.area = ViewArea()
        self.addCleanup(self.area.deleteLater)
        self.addCleanup(self.area.close)
        self.area.show()

    def _close_buttons_shown(self) -> list[bool]:
        bar = self.area.tabBar()
        side = QTabBar.ButtonPosition(
            bar.style().styleHint(QStyle.StyleHint.SH_TabBar_CloseButtonPosition, None, bar)
        )
        buttons = [bar.tabButton(index, side) for index in range(bar.count())]
        return [button is not None and not button.isHidden() for button in buttons]

    def test_opening_an_open_view_brings_its_tab_forward(self) -> None:
        first = QLabel("first")
        self.area.add_view("a", "A", first)
        self.area.add_view("b", "B", QLabel("second"))
        self.assertTrue(self.area.show_view("a"))
        self.assertIs(self.area.currentWidget(), first)
        self.assertFalse(self.area.show_view("missing"))
        with self.assertRaises(ValueError):
            self.area.add_view("a", "A", QLabel("again"))

    def test_only_the_current_tab_shows_its_close_button(self) -> None:
        for key in ("a", "b", "c"):
            self.area.add_view(key, key.upper(), QLabel(key))
        self.assertEqual(self._close_buttons_shown(), [False, False, True])
        self.area.setCurrentIndex(0)
        self.assertEqual(self._close_buttons_shown(), [True, False, False])
        self.area.close_view("a")
        current = self.area.currentIndex()
        self.assertEqual(self._close_buttons_shown(), [i == current for i in range(2)])

    def test_closing_a_tab_hands_its_widget_back(self) -> None:
        widget = QLabel("view")
        closed: list[tuple[str, object]] = []
        self.area.view_closed.connect(lambda key, w: closed.append((key, w)))
        self.area.add_view("a", "A", widget)
        self.area.tabCloseRequested.emit(0)
        self.assertEqual(closed, [("a", widget)])
        self.assertEqual(self.area.view_keys(), [])
        self.assertFalse(self.area.has_view("a"))


if __name__ == "__main__":
    unittest.main()
