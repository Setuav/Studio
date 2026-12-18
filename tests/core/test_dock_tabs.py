"""Tabbed panels: tabs on top in place of title bars; thin panel dividers."""

import unittest

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTabBar, QTabWidget, QWidget

from setuav_studio.api import StudioAPI
from setuav_studio.ui.api import PanelContribution
from setuav_studio.ui.shell import MainWindow
from setuav_studio.ui.shell.window import _NoTitleBar
from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.theme import apply_theme
from tests._common import get_qapp


class DockTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()
        apply_theme(cls.app)

    def test_tabbed_panels_trade_their_title_bars_for_top_tabs(self) -> None:
        api = StudioAPI()
        window = MainWindow(api)
        self.addCleanup(window.deleteLater)
        area = Qt.DockWidgetArea.RightDockWidgetArea
        for panel_id, title in (("t.one", "One"), ("t.two", "Two")):
            api.ui.register_panel(PanelContribution(panel_id, title, QWidget, area))
        one = window._panels["t.one"][1]
        two = window._panels["t.two"][1]
        window.tabifyDockWidget(one, two)
        window.show()
        self.app.processEvents()
        window.sync_dock_title_bars()

        self.assertEqual(window.tabPosition(area), QTabWidget.TabPosition.North)
        self.assertIsInstance(one.titleBarWidget(), _NoTitleBar)
        self.assertIsInstance(two.titleBarWidget(), _NoTitleBar)
        bars = [
            bar for bar in window.findChildren(QTabBar) if not bar.isHidden() and bar.count() > 1
        ]
        self.assertTrue(bars)
        self.assertEqual(bars[0].tabSizeHint(0).height(), carbon.CONTROL_HEIGHT)

        bar = bars[0]
        self.assertTrue(bar.tabsClosable())
        index = next(i for i in range(bar.count()) if bar.tabText(i) == "Two")
        bar.tabCloseRequested.emit(index)
        self.assertTrue(two.isHidden())
        self.app.processEvents()
        window.sync_dock_title_bars()
        self.assertIsNone(one.titleBarWidget())


if __name__ == "__main__":
    unittest.main()
