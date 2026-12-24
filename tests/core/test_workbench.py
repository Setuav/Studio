"""Unit tests for Workbench and Tool Contribution systems."""

from __future__ import annotations

import itertools
import unittest

from PySide6.QtWidgets import QLabel, QMenu

from setuav_studio.api import StudioAPI, ToolContribution
from setuav_studio.ui.api import PanelContribution
from setuav_studio.ui.shell import MainWindow
from tests._common import get_qapp


class TestWorkbenchAndTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def test_workbench_dock_registration(self) -> None:
        api = StudioAPI()
        win = MainWindow(api)

        # Register custom panel
        api.ui.register_panel(
            PanelContribution(
                id="custom.panel",
                title="Custom Panel",
                factory=lambda: QLabel("Custom Dock Widget"),
            )
        )

        # Panel is registered and dock is present
        self.assertIn("custom.panel", win._panels)
        custom_dock = win._panels["custom.panel"][1]
        self.assertFalse(custom_dock.isHidden())

    def test_add_point_mass_places_a_selected_mass_at_the_origin(self) -> None:
        from pathlib import Path

        from setuav_studio.api.native import POINT_MASS_TYPE
        from setuav_studio.project import ProjectDocument
        from setuav_studio.ui.api import StudioUI
        from setuav_studio.ui.editor.component import BaseComponentEditor
        from setuav_studio.ui.shell.native_registrations import (
            _on_add_point_mass_triggered,
            register_native_editors,
        )

        api = StudioAPI()
        StudioUI(api)
        register_native_editors(api)
        project = ProjectDocument(Path("point-mass.suav"), {"components": []})
        api._host.set_project(project)

        _on_add_point_mass_triggered(api)
        _on_add_point_mass_triggered(api)

        components = project.data["components"]
        self.assertEqual(
            [(c["id"], c["name"]) for c in components],
            [("point-mass", "Point Mass"), ("point-mass-2", "Point Mass 2")],
        )
        self.assertEqual(components[0]["type"], POINT_MASS_TYPE)
        self.assertEqual(components[0]["transform"]["position"], {"x": 0.0, "y": 0.0, "z": 0.0})
        self.assertGreater(components[0]["mass"], 0.0)
        self.assertIs(api.current_selection, components[1])
        editor = api.ui.create_component_editor(components[1])
        self.assertIsInstance(editor, BaseComponentEditor)
        assert editor is not None
        editor.deleteLater()
        api.undo()
        self.assertEqual(len(project.data["components"]), 1)
        api.redo()
        self.assertEqual(len(project.data["components"]), 2)

    def test_default_layout_fills_the_window_without_gaps(self) -> None:
        win = MainWindow(StudioAPI())
        self.addCleanup(win.close)
        win.layout_manager.apply_default_layout()
        docks = [
            win.layout_manager.dock("studio:project-explorer"),
            win.view_area,
            win.layout_manager.dock("studio:properties"),
        ]
        win.resize(1400, 900)
        win.show()
        for width in (1400, 1900):
            win.resize(width, 900)
            for _ in range(30):
                get_qapp().processEvents()
            spans = [(d.geometry().left(), d.geometry().right()) for d in docks if d is not None]
            self.assertEqual(len(spans), 3)
            self.assertEqual(spans[0][0], 0)
            # Neighbouring docks are separated only by the splitter handle.
            for (_, right), (left, _) in itertools.pairwise(spans):
                self.assertLessEqual(left - right, 8)
            self.assertGreaterEqual(spans[-1][1], win.width() - 1)

    def test_default_layout_shows_both_left_and_right_panels_on_fresh_or_upgraded_settings(
        self,
    ) -> None:
        # Each test starts with a settings file of its own, without a saved layout.
        win = MainWindow(StudioAPI())
        self.addCleanup(win.close)
        win.resize(1400, 900)
        win.show()
        win.layout_manager.restore_dock_layout()
        get_qapp().processEvents()

        explorer = win.layout_manager.dock("studio:project-explorer")
        properties = win.layout_manager.dock("studio:properties")
        assert explorer is not None and properties is not None
        self.assertTrue(explorer.isVisible())
        self.assertTrue(properties.isVisible())
        self.assertFalse(explorer.isFloating())
        self.assertFalse(properties.isFloating())

    def test_the_3d_viewer_is_a_tab_of_the_view_area_with_no_result_panel(self) -> None:
        api = StudioAPI()
        win = MainWindow(api)
        self.addCleanup(win.close)
        self.assertIs(win.centralWidget(), win.view_area)
        self.assertEqual(win.view_area.view_keys(), ["studio:viewer-3d"])
        self.assertIsNone(win.layout_manager.dock("studio:viewer-3d"))
        self.assertIsNone(win.layout_manager.dock("studio:result"))

        # View → 3D Viewer closes the tab and opens it again, as the first tab.
        action = win.action_manager.panel_actions["studio:viewer-3d"]
        self.assertTrue(action.isChecked())
        win.view_area.add_view("other", "Other", QLabel("other"))
        action.setChecked(False)
        self.assertEqual(win.view_area.view_keys(), ["other"])
        action.setChecked(True)
        self.assertEqual(win.view_area.view_keys(), ["studio:viewer-3d", "other"])

        # Closing its tab unchecks the menu entry.
        win.view_area.tabCloseRequested.emit(0)
        self.assertFalse(action.isChecked())
        api.ui.show_panel("studio:viewer-3d")
        self.assertTrue(action.isChecked())

    def test_fullscreen_roundtrip_preserves_restored_dock_layout(self) -> None:
        from PySide6.QtCore import Qt

        win = MainWindow(StudioAPI())
        self.addCleanup(win.close)
        win.resize(1280, 720)
        # Mirror __main__.py: show() runs before restore_dock_layout().
        win.show()
        get_qapp().processEvents()
        win.layout_manager.reset_layout()
        for _ in range(10):
            get_qapp().processEvents()

        tree = win.layout_manager.dock("studio:project-explorer")
        view = win.view_area
        prop = win.layout_manager.dock("studio:properties")
        assert tree is not None and view is not None and prop is not None
        before_tops = (tree.geometry().top(), view.geometry().top(), prop.geometry().top())

        # Enter fullscreen and return to normal state without resizing first.
        win.setWindowState(Qt.WindowState.WindowFullScreen)
        get_qapp().processEvents()
        win.setWindowState(Qt.WindowState.WindowNoState)
        for _ in range(15):
            get_qapp().processEvents()

        after_tops = (tree.geometry().top(), view.geometry().top(), prop.geometry().top())
        self.assertEqual(after_tops, before_tops)
        # All three columns remain side by side rather than stacked vertically.
        self.assertLess(tree.geometry().left(), view.geometry().left())
        self.assertLess(view.geometry().left(), prop.geometry().left())

    def test_status_bar_shows_colored_messages_and_auto_clears(self) -> None:
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QPalette

        from setuav_studio.ui.style.theme import status_color

        api = StudioAPI()
        win = MainWindow(api)
        get_qapp().processEvents()

        api.show_status("analysis complete", "success", 0)
        self.assertEqual(win.status_manager.status_label.text(), "analysis complete")
        self.assertEqual(
            win.status_manager.status_label.palette().color(QPalette.ColorRole.WindowText).name(),
            status_color("success"),
        )

        api.show_status("invalid input", "error", 0)
        self.assertEqual(win.status_manager.status_label.text(), "invalid input")
        self.assertEqual(
            win.status_manager.status_label.palette().color(QPalette.ColorRole.WindowText).name(),
            status_color("error"),
        )

        api.clear_status()
        self.assertEqual(win.status_manager.status_label.text(), "")

        api.show_status("will clear", "warning", 20)
        QTimer.singleShot(60, get_qapp().quit)
        get_qapp().exec()
        self.assertEqual(win.status_manager.status_label.text(), "")

    def test_progress_bar_shows_and_hides(self) -> None:
        from setuav_studio.ui.widget.progress import ProgressBar

        api = StudioAPI()
        win = MainWindow(api)
        get_qapp().processEvents()

        bar = win.status_manager.progress_bar
        self.assertIsInstance(bar, ProgressBar)
        self.assertTrue(bar.isHidden())

        api.report_progress(2, 10, "Analyzing")
        self.assertFalse(bar.isHidden())
        self.assertEqual(bar.maximum(), 10)
        self.assertEqual(bar.value(), 2)
        self.assertEqual(bar.percent_text(), "20%")
        # The step is listed in the Task Manager, not written in the status bar.
        step_labels = [
            label
            for label in win.statusBar().findChildren(QLabel)
            if label.isVisibleTo(win) and "Analyzing" in label.text()
        ]
        self.assertEqual(step_labels, [])

        api.report_progress(10, 10, "Analyzing")
        self.assertTrue(bar.isHidden())

    def test_status_bar_keeps_the_first_task_while_others_come_and_go(self) -> None:
        import threading
        import time

        from setuav_studio.task.types import CancellationToken

        api = StudioAPI()
        win = MainWindow(api)
        app = get_qapp()
        manager = win.status_manager
        long_gate, short_gate, short_reported = (threading.Event() for _ in range(3))
        self.addCleanup(long_gate.set)
        self.addCleanup(short_gate.set)

        def long_work(token: CancellationToken) -> None:
            token.report_progress(1, 4, "Meshing the wing")
            long_gate.wait(5.0)

        def short_work(token: CancellationToken) -> None:
            token.report_progress(1, 2, "Quick check")
            short_reported.set()
            short_gate.wait(5.0)

        def settle(condition: object) -> None:
            end = time.time() + 3.0
            while time.time() < end:
                app.processEvents()
                if callable(condition) and condition():
                    return
                time.sleep(0.005)

        long_task = api.tasks.submit(name="Generate Parts", target=long_work)
        settle(lambda: long_task.progress is not None)
        short_task = api.tasks.submit(name="Check", target=short_work)
        settle(short_reported.is_set)
        settle(lambda: short_task.progress is not None)

        # The later task's progress does not take the place of the first.
        self.assertEqual(manager.cancel_button.toolTip(), "Cancel Generate Parts")
        self.assertEqual(manager.progress_bar.percent_text(), "25%")
        self.assertFalse(manager.more_tasks_button.isHidden())
        self.assertEqual(manager.more_tasks_button.text(), "+1")

        # When it ends, the first task is still shown, with its last progress.
        short_gate.set()
        settle(lambda: short_task.status not in ("pending", "running"))
        settle(lambda: manager.more_tasks_button.isHidden())
        self.assertFalse(manager.progress_bar.isHidden())
        self.assertEqual(manager.cancel_button.toolTip(), "Cancel Generate Parts")
        self.assertEqual(manager.progress_bar.percent_text(), "25%")
        self.assertTrue(manager.more_tasks_button.isHidden())

        # The cancel button cancels the shown task; then nothing is shown.
        manager.cancel_button.click()
        self.assertTrue(long_task.is_cancelled)
        long_gate.set()
        settle(lambda: manager.progress_bar.isHidden())
        self.assertTrue(manager.progress_bar.isHidden())
        self.assertTrue(manager.cancel_button.isHidden())

    def test_tool_registration_in_tools_menu(self) -> None:
        api = StudioAPI()
        win = MainWindow(api)

        called = []

        # Register tool under "Propulsion" group
        api.ui.register_tool(
            ToolContribution(
                title="Sample Tool",
                group="Propulsion",
                callback=lambda: called.append(True),
            )
        )

        # Find Tools menu in menuBar
        tools_action = next(a for a in win.menuBar().actions() if "tools" in a.text().lower())
        self.assertIsNotNone(tools_action)
        tools_menu = tools_action.menu()
        self.assertIsNotNone(tools_menu)
        assert isinstance(tools_menu, QMenu)

        # Find Propulsion submenu
        prop_action = next(a for a in tools_menu.actions() if "propulsion" in a.text().lower())
        self.assertIsNotNone(prop_action)
        prop_menu = prop_action.menu()
        self.assertIsNotNone(prop_menu)
        assert isinstance(prop_menu, QMenu)

        # Find and trigger the Sample Tool action
        sample_action = next(a for a in prop_menu.actions() if "sample tool" in a.text().lower())
        sample_action.trigger()
        self.assertEqual(called, [True])

    def test_studio_api_event_bus_publish_subscribe(self) -> None:
        api = StudioAPI()
        received_payloads: list[dict[str, int]] = []

        def handler(payload: dict[str, int]) -> None:
            received_payloads.append(payload)

        # 1. Subscribe
        api.subscribe("custom.test_event", handler)

        # 2. Publish event
        api.publish("custom.test_event", {"value": 42})
        self.assertEqual(len(received_payloads), 1)
        self.assertEqual(received_payloads[0]["value"], 42)

        # 3. Unsubscribe
        api.unsubscribe("custom.test_event", handler)
        api.publish("custom.test_event", {"value": 99})
        # Count should remain 1
        self.assertEqual(len(received_payloads), 1)

    def test_untitled_project_ignores_same_named_file_on_disk_for_unsaved_changes(self) -> None:
        import os
        import tempfile
        from pathlib import Path

        from setuav_studio.project import create_project

        with tempfile.TemporaryDirectory() as tmpdir:
            cwd = os.getcwd()
            os.chdir(tmpdir)
            try:
                api = StudioAPI()
                win = MainWindow(api)
                self.addCleanup(win.close)
                win.project_controller.new_untitled_project()
                assert win.project_controller.project is not None
                assert win.project_controller.project.untitled

                # Create an unrelated saved file at the same path as the untitled placeholder name
                unrelated = create_project(
                    Path(win.project_controller.project.path),
                )
                unrelated.data["components"].append(
                    {"id": "disk-only", "name": "Disk Only", "type": "org.setuav.core:point-mass"}
                )
                from setuav_studio.project import save_project

                save_project(unrelated)

                changes = win.project_controller.collect_unsaved_changes()
                self.assertEqual(changes, [])
            finally:
                os.chdir(cwd)

    def test_every_kind_of_unsaved_change_is_listed(self) -> None:
        import tempfile
        from pathlib import Path

        from setuav_studio.project import create_project, save_project

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        api = StudioAPI()
        win = MainWindow(api)
        self.addCleanup(win.close)
        project = create_project(Path(folder.name) / "plane.suav")
        project.data["parameters"] = {"span": 1.0, "old": 2.0}
        project.data["solver_configs"] = {
            "a": {"config_id": "a", "solver_id": "org.test.x", "name": "Sweep", "parameters": {}}
        }
        save_project(project)
        controller = win.project_controller
        self.assertTrue(controller.activate_project(project))
        self.assertEqual(controller.collect_unsaved_changes(), [])

        api.add_component("org.setuav.core:point-mass", name="Ballast")
        api.add_record("org.setuav.core:constraint", name="Light")
        api.set_parameter("span", 3.0)
        api.remove_parameter("old")
        api.rename_analysis("a", "Polar")

        self.assertEqual(
            controller.collect_unsaved_changes(),
            [
                "New Component: Ballast",
                "New Record: Light",
                "Modified Parameter: span",
                "Deleted Parameter: old",
                "Modified Analysis: Polar",
            ],
        )
        project.modified = False

    def test_save_project_as_appends_suav_extension_when_omitted(self) -> None:
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmpdir:
            api = StudioAPI()
            win = MainWindow(api)
            self.addCleanup(win.close)
            win.project_controller.new_untitled_project()
            target_no_ext = str(Path(tmpdir) / "MyAircraft")

            with (
                patch(
                    "setuav_studio.ui.shell.project_controller.QFileDialog.getSaveFileName",
                    return_value=(target_no_ext, "Setuav Archive (*.suav)"),
                ),
                patch("setuav_studio.ui.shell.project_controller.MessageDialog.critical") as crit,
            ):
                saved = win.project_controller.save_project_as()

            crit.assert_not_called()
            self.assertTrue(saved)
            self.assertTrue((Path(tmpdir) / "MyAircraft.suav").is_file())


if __name__ == "__main__":
    unittest.main()
