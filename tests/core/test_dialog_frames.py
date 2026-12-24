"""Studio's dialogs wear the Carbon window frame, and their table headers are
never narrower than their labels."""

from __future__ import annotations

import math
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QRect, Qt
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QPushButton,
    QStyle,
    QTableView,
    QTableWidget,
    QTabWidget,
)

from plugins.aerodynamics.ui.airfoil_analysis_tool import AirfoilAnalysisToolWindow
from plugins.electrical_propulsion.ui.catalog_dialog import ComponentCatalogDialog
from plugins.geometry.ui.editors.fuselage.scale_dialog import ScaleFuselageDialog
from setuav_studio.api import Problem, StudioAPI
from setuav_studio.plugin import PluginManager
from setuav_studio.task.manager import TaskStatus
from setuav_studio.ui.api import StudioUI
from setuav_studio.ui.dialog.about import AboutDialog
from setuav_studio.ui.dialog.expression_dialog import AdvancedExpressionDialog
from setuav_studio.ui.dialog.log import LogEntry, LogWindow, log_signal
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.dialog.plugin_manager import InstallPluginDialog, PluginManagerDialog
from setuav_studio.ui.dialog.problems import ProblemsDialog
from setuav_studio.ui.dialog.screenshot import ScreenshotDialog
from setuav_studio.ui.dialog.task_manager import TaskManagerDialog
from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.theme import apply_theme
from setuav_studio.ui.widget.window_frame import (
    PROMPT_DIALOG_WIDTH,
    TOOL_DIALOG_SIZE,
    DialogTitleBar,
)
from tests._common import get_qapp


class _Plugin:
    def __init__(self, plugin_id: str, requires: tuple[str, ...] = ()) -> None:
        self.id = plugin_id
        self.provides: dict[str, str] = {}
        self.requires = requires

    def activate(self, api: StudioAPI) -> None:
        pass

    def deactivate(self, api: StudioAPI) -> None:
        pass


class DialogFrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        apply_theme(self.app, carbon.DEFAULT_THEME)
        self.addCleanup(apply_theme, self.app, carbon.DEFAULT_THEME)
        self.api = StudioAPI()

    def _keep[D: QDialog](self, dialog: D) -> D:
        def dispose() -> None:
            dialog.close()
            dialog.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        self.addCleanup(dispose)
        return dialog

    def _show(self, dialog: QDialog) -> None:
        dialog.show()
        self.app.processEvents()

    def _assert_headers_fit(self, header: QHeaderView) -> None:
        self.assertTrue(header.isVisible())
        semibold = QFontMetricsF(carbon.text_font(carbon.TextRole.HEADING))
        for section in range(header.count()):
            label = header.model().headerData(section, header.orientation())
            with self.subTest(header=label):
                self.assertGreaterEqual(
                    header.sectionSize(section),
                    header.sectionSizeFromContents(section).width(),
                )
        # The label is drawn inside the rect the header paints it in, less
        # Carbon's cell padding on both sides: the whole label must fit there.
        painted: dict[str, QRect] = {}
        draw_label = carbon.CarbonStyle._draw_header_label

        def record(painter, option, widget):
            painted[option.text] = QRect(option.rect)
            draw_label(painter, option, widget)

        with patch.object(carbon.CarbonStyle, "_draw_header_label", staticmethod(record)):
            header.viewport().repaint()
        for section in range(header.count()):
            label = str(header.model().headerData(section, header.orientation()))
            with self.subTest(painted=label):
                self.assertEqual(painted[label].left(), header.sectionViewportPosition(section))
                self.assertGreaterEqual(
                    painted[label].width() - 2 * carbon.PADDING,
                    math.ceil(semibold.horizontalAdvance(label)),
                )

    def _assert_tabs_fit(self, tabs: QTabWidget) -> None:
        bar = tabs.tabBar()
        semibold = QFontMetricsF(carbon.text_font(carbon.TextRole.HEADING))
        for index in range(bar.count()):
            with self.subTest(tab=bar.tabText(index)):
                # Even unselected, a tab is wide enough for its semibold label.
                space = bar.style().pixelMetric(QStyle.PixelMetric.PM_TabBarTabHSpace, None, bar)
                self.assertGreaterEqual(
                    bar.tabRect(index).width(),
                    math.ceil(semibold.horizontalAdvance(bar.tabText(index))) + space,
                )

    def test_every_dialog_has_the_carbon_frame(self) -> None:
        plugins = PluginManager(self.api)
        dialogs = {
            "about": lambda: AboutDialog(),
            "expression": lambda: AdvancedExpressionDialog(self.api),
            "screenshot": lambda: ScreenshotDialog(),
            "plugin manager": lambda: PluginManagerDialog(plugins),
            "install plugin": lambda: InstallPluginDialog(),
            "problems": lambda: ProblemsDialog([]),
            "logs": lambda: LogWindow(),
            "task manager": lambda: TaskManagerDialog(self.api),
            "airfoil analysis": lambda: AirfoilAnalysisToolWindow(self.api),
            "scale fuselage": lambda: ScaleFuselageDialog("Fuselage", (600.0, 120.0, 100.0)),
            "component catalog": lambda: ComponentCatalogDialog("all"),
        }
        for name, make in dialogs.items():
            with self.subTest(dialog=name):
                dialog = self._keep(make())
                self.assertTrue(dialog.windowFlags() & Qt.WindowType.FramelessWindowHint)
                bar = dialog.findChild(DialogTitleBar)
                self.assertIsNotNone(bar)
                assert bar is not None
                self.assertEqual(bar.title_label.text(), dialog.windowTitle())

    def test_dialogs_share_carbon_sizes_and_layout(self) -> None:
        from setuav_studio.ui.settings.settings_pages import SettingsDialog, StudioSettings

        plugins = PluginManager(self.api)
        tools = {
            "expression": lambda: AdvancedExpressionDialog(self.api),
            "plugin manager": lambda: PluginManagerDialog(plugins),
            "problems": lambda: ProblemsDialog([]),
            "logs": lambda: LogWindow(),
            "task manager": lambda: TaskManagerDialog(self.api),
            "component catalog": lambda: ComponentCatalogDialog("all"),
            "settings": lambda: SettingsDialog(StudioSettings()),
        }
        prompts = {
            "about": lambda: AboutDialog(),
            "message": lambda: MessageDialog(
                None,
                "Unsaved Changes",
                "Save changes before closing?",
                kind="question",
                buttons=(
                    MessageDialog.StandardButton.Save
                    | MessageDialog.StandardButton.Discard
                    | MessageDialog.StandardButton.Cancel
                ),
                default_button=MessageDialog.StandardButton.Save,
            ),
            "screenshot": lambda: ScreenshotDialog(),
            "scale fuselage": lambda: ScaleFuselageDialog("Fuselage", (600.0, 120.0, 100.0)),
            "install plugin": lambda: InstallPluginDialog(),
        }
        for kind, dialogs in (("tool", tools), ("prompt", prompts)):
            for name, make in dialogs.items():
                with self.subTest(dialog=name):
                    dialog = self._keep(make())
                    self._show(dialog)
                    if kind == "tool":
                        self.assertEqual(dialog.size(), TOOL_DIALOG_SIZE)
                    else:
                        self.assertEqual(dialog.width(), PROMPT_DIALOG_WIDTH)
                    layout = dialog.layout()
                    assert layout is not None
                    margins = layout.contentsMargins()
                    self.assertEqual(
                        (margins.left(), margins.top(), margins.right(), margins.bottom()),
                        (carbon.PADDING,) * 4,
                    )
                    # Carbon tables number no rows.
                    for table in dialog.findChildren(QTableView):
                        self.assertFalse(table.verticalHeader().isVisibleTo(dialog))
                    # A footer ends with its primary button on the right.
                    for box in dialog.findChildren(QDialogButtonBox):
                        buttons = [
                            item.widget()
                            for item in (
                                box.layout().itemAt(i) for i in range(box.layout().count())
                            )
                            if isinstance(item.widget(), QPushButton)
                        ]
                        self.assertLessEqual(len(buttons), 3)
                        # The accepting button, or Close in a dialog without one.
                        roles = [box.buttonRole(button) for button in buttons]
                        role = QDialogButtonBox.ButtonRole
                        primary = role.AcceptRole if role.AcceptRole in roles else role.RejectRole
                        self.assertEqual(roles[-1], primary)

    def test_plugin_manager_shows_folders_and_issues_only_when_it_has_them(self) -> None:
        manager = PluginManager(self.api)
        manager.activate(_Plugin("org.setuav.studio.core"))
        for folder in list(manager.development_folders):
            manager.remove_development_folder(folder)
        dialog = self._keep(PluginManagerDialog(manager))
        self._show(dialog)
        table = dialog._development_folders_table
        self.assertFalse(table.isVisible())
        self.assertFalse(dialog._issues.isVisible())
        self.assertFalse(dialog._issues_title.isVisible())

        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.assertTrue(manager.add_development_folder(folder.name))
        self.addCleanup(manager.remove_development_folder, Path(folder.name))
        dialog.refresh({})
        self.app.processEvents()
        # The table grows by a row for each folder, with no empty rows below.
        self.assertTrue(table.isVisible())
        self.assertEqual(
            table.height(),
            table.horizontalHeader().height()
            + table.verticalHeader().defaultSectionSize()
            + 2 * table.frameWidth(),
        )

    def test_task_manager_does_not_repeat_its_title_under_the_title_bar(self) -> None:
        dialog = self._keep(TaskManagerDialog(self.api))
        bar = dialog.findChild(DialogTitleBar)
        titles = [
            label
            for label in dialog.findChildren(QLabel)
            if label.text() == "Task Manager" and label is not getattr(bar, "title_label", None)
        ]
        self.assertEqual(titles, [])

    def test_problems_headers_fit_their_labels(self) -> None:
        dialog = self._keep(
            ProblemsDialog(
                [
                    Problem("p1", "Wing area", "Planform area is below the limit.", "error"),
                    Problem("p2", "Plugin", "A plugin failed to load.", "warning", "Plugin"),
                ]
            )
        )
        self._show(dialog)
        self._assert_headers_fit(dialog.problem_table.horizontalHeader())

    def test_logs_headers_fit_their_labels(self) -> None:
        dialog = self._keep(LogWindow())
        log_signal().record_added.emit(
            LogEntry("12:00:00", "WARNING", "setuav", "Something to look at")
        )
        self._show(dialog)
        table = dialog.findChild(QTableWidget)
        assert table is not None
        self._assert_headers_fit(table.horizontalHeader())

    def test_task_manager_headers_fit_their_labels(self) -> None:
        StudioUI(self.api)
        gate = threading.Event()
        self.addCleanup(gate.set)
        done = self.api.tasks.submit(name="Finished Task", target=lambda _token: 1)
        deadline = time.time() + 3.0
        while done.status in (TaskStatus.PENDING, TaskStatus.RUNNING) and time.time() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.005)
        self.api.tasks.submit(name="Running Task", target=lambda _token: gate.wait(5.0))
        self.addCleanup(self.api.tasks.cancel_all)

        dialog = self._keep(TaskManagerDialog(self.api))
        self._show(dialog)
        tabs = dialog._tabs
        self._assert_tabs_fit(tabs)
        for index in range(tabs.count()):
            tabs.setCurrentIndex(index)
            self.app.processEvents()
            table = tabs.currentWidget()
            assert isinstance(table, QTableWidget)
            self.assertGreater(table.rowCount(), 0)
            self._assert_headers_fit(table.horizontalHeader())

    def test_plugin_manager_headers_fit_their_labels(self) -> None:
        manager = PluginManager(self.api)
        manager.activate(_Plugin("org.setuav.studio.core"))
        manager.activate(_Plugin("org.test.headers", requires=("org.setuav.studio.core",)))
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.assertTrue(manager.add_development_folder(folder.name))
        self.addCleanup(manager.remove_development_folder, Path(folder.name))

        dialog = self._keep(PluginManagerDialog(manager))
        self._show(dialog)
        self._assert_headers_fit(dialog._plugins.header())
        self._assert_headers_fit(dialog._development_folders_table.horizontalHeader())

    def test_plugin_rows_start_at_the_header_padding(self) -> None:
        manager = PluginManager(self.api)
        manager.activate(_Plugin("org.setuav.studio.core"))
        dialog = self._keep(PluginManagerDialog(manager))
        self._show(dialog)
        tree = dialog._plugins
        item = tree.topLevelItem(0)
        assert item is not None
        # Text cells pad like table cells: the item view's text margin is 16 px.
        margin = tree.style().pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, None, tree)
        self.assertEqual(margin + 1, carbon.PADDING)
        # The check box stands where the "Enabled" label starts.
        toggle = tree.itemWidget(item, 0).findChild(QCheckBox)
        assert toggle is not None
        cell = tree.visualItemRect(item)
        self.assertEqual(
            toggle.mapTo(tree.viewport(), toggle.rect().topLeft()).x() - cell.left(), carbon.PADDING
        )

    def test_component_catalog_headers_fit_their_labels(self) -> None:
        dialog = self._keep(ComponentCatalogDialog("all"))
        self._show(dialog)
        for index, view in enumerate((dialog.motor_view, dialog.prop_view)):
            dialog.tabs.setCurrentIndex(index)
            self.app.processEvents()
            self._assert_headers_fit(view.horizontalHeader())

    def test_about_dialog_exposes_website_and_docs_links(self) -> None:
        from PySide6.QtWidgets import QLabel

        from setuav_studio.ui.dialog.about import DOCS_URL, WEBSITE_URL

        dialog = self._keep(AboutDialog())
        links = dialog.findChild(QLabel, "aboutLinks")
        self.assertIsNotNone(links)
        assert links is not None
        self.assertTrue(links.openExternalLinks())
        self.assertIn(WEBSITE_URL, links.text())
        self.assertIn(DOCS_URL, links.text())


if __name__ == "__main__":
    unittest.main()
