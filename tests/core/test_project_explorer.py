"""Tests for the layout of the project explorer tree."""

from __future__ import annotations

import unittest
from typing import Any

from PySide6.QtWidgets import QApplication, QMenu, QTreeWidgetItem

from setuav_studio.api import ComponentMenuItemContribution, StudioAPI
from setuav_studio.model.appearance import DEFAULT_COMPONENT_COLOR
from setuav_studio.project import open_project
from setuav_studio.ui.panels.project_explorer import ProjectExplorer
from setuav_studio.ui.panels.project_explorer.tree_builder import VEHICLE_SELECTION
from tests._common import (
    TEST_PROJECT_PATH,
    get_qapp,
    register_fixture_component_types,
    studio_api_with_ui,
)


def _child_texts(item: QTreeWidgetItem) -> list[str]:
    children = [item.child(index) for index in range(item.childCount())]
    return [child.text(0) for child in children if child is not None]


class ProjectExplorerLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        self.api = studio_api_with_ui()
        register_fixture_component_types(self.api)
        self.api._host.set_project(open_project(TEST_PROJECT_PATH))
        self.explorer = ProjectExplorer(self.api)
        self.addCleanup(self.explorer.deleteLater)

    def test_vehicle_and_groups_are_the_top_level(self) -> None:
        items = [
            self.explorer.topLevelItem(index) for index in range(self.explorer.topLevelItemCount())
        ]
        top_level = [item.text(0) for item in items if item is not None]
        self.assertEqual(top_level, ["Vehicle", "Constants"])

    def test_vehicle_lists_components_flat_with_subparts_nested(self) -> None:
        vehicle = self.explorer._item_map[VEHICLE_SELECTION["id"]]
        self.assertEqual(
            _child_texts(vehicle),
            [
                "Fuselage",
                "Main Wing",
                "V-Tail",
                "SunnySky X2814",
                "LiPo Battery",
                "Avionics Point Mass",
                "ESC",
            ],
        )
        wing = self.explorer._item_map["main-wing"]
        self.assertEqual(_child_texts(wing), ["Winglet", "Aileron", "Flap"])

    def test_subparts_appear_above_plugin_component_contributions(self) -> None:
        from setuav_studio.api import ComponentTreeNodeContribution

        project = self.api.project
        assert project is not None
        # Add a Root Fairing after Aileron/Flap to verify parameters_only subparts stay grouped at the top.
        project.data["components"].append(
            {
                "kind": "component",
                "id": "main-wing-root-fairing",
                "name": "Root Fairing",
                "type": "org.setuav.core:root-fairing",
                "attach_to": "main-wing",
                "parameters": {},
            }
        )

        def print3d_nodes(component: dict[str, Any]) -> tuple[ComponentTreeNodeContribution, ...]:
            if component.get("id") != "main-wing":
                return ()
            return (
                ComponentTreeNodeContribution(
                    id="p3d:spar-1",
                    title="Spar",
                    selection={"kind": "p3d", "id": "p3d:spar-1"},
                ),
                ComponentTreeNodeContribution(
                    id="p3d:joint-1",
                    title="Joint",
                    selection={"kind": "p3d", "id": "p3d:joint-1"},
                ),
            )

        self.api.register_component_tree_provider("org.test.print3d", print3d_nodes)
        self.explorer.refresh_project(project)

        wing = self.explorer._item_map["main-wing"]
        self.assertEqual(
            _child_texts(wing),
            ["Winglet", "Root Fairing", "Aileron", "Flap", "Spar", "Joint"],
        )

    def test_selecting_the_vehicle_shows_its_summary(self) -> None:
        from setuav_studio.ui.editor import VehicleSummaryEditor
        from setuav_studio.ui.shell.native_registrations import register_native_editors

        register_native_editors(self.api)
        vehicle = self.explorer._item_map[VEHICLE_SELECTION["id"]]
        editor = self.api.ui.create_component_editor(self.explorer._element_map[vehicle])
        self.assertIsInstance(editor, VehicleSummaryEditor)
        assert isinstance(editor, VehicleSummaryEditor)
        self.addCleanup(editor.deleteLater)
        self.assertEqual(editor._property_value(editor.summary_table, "components"), "12")


class ProjectExplorerComponentMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        self.api = studio_api_with_ui()
        register_fixture_component_types(self.api)
        self.api._host.set_project(open_project(TEST_PROJECT_PATH))
        self.explorer = ProjectExplorer(self.api)
        self.addCleanup(self.explorer.deleteLater)
        self.chosen: list[str] = []
        self.api.register_component_menu_provider("org.test.menu", self._menu_items)

    def _menu_items(self, component: dict[str, Any]) -> tuple[ComponentMenuItemContribution, ...]:
        if component["id"] != "main-wing":
            return ()
        return (
            ComponentMenuItemContribution(
                title="Add Feature",
                children=(
                    ComponentMenuItemContribution(
                        title="Spar", callback=lambda: self.chosen.append("spar")
                    ),
                    ComponentMenuItemContribution(
                        title="Joint", callback=lambda: None, enabled=False
                    ),
                ),
            ),
        )

    def _menu(self, component_id: str) -> QMenu:
        item = self.explorer._item_map[component_id]
        menu = self.explorer._context_menu.default_context_menu(item, can_edit=True)
        self.addCleanup(menu.deleteLater)
        return menu

    def test_contributed_commands_precede_rename_and_delete(self) -> None:
        menu = self._menu("main-wing")
        actions = menu.actions()
        self.assertEqual(
            [action.text() for action in actions],
            ["Add Feature", "", "Set Color…", "", "Rename", "Delete"],
        )
        submenu = actions[0].menu()
        assert isinstance(submenu, QMenu)
        spar, joint = submenu.actions()
        self.assertEqual((spar.text(), joint.text()), ("Spar", "Joint"))
        self.assertTrue(spar.isEnabled())
        self.assertFalse(joint.isEnabled())
        spar.trigger()
        self.assertEqual(self.chosen, ["spar"])

    def test_components_without_contributions_show_color_rename_and_delete(self) -> None:
        menu = self._menu("fuselage")
        self.assertEqual(
            [action.text() for action in menu.actions()],
            ["Set Color…", "", "Rename", "Delete"],
        )

    def test_parameters_only_subparts_omit_color_actions(self) -> None:
        from setuav_studio.api import ComponentTypeContribution

        self.api.register_component_type(
            ComponentTypeContribution(
                id="org.setuav.core:root-fairing",
                name="Root Extension",
                subpart=True,
                parameters_only=True,
            )
        )
        project = self.api.project
        assert project is not None
        project.data["components"].append(
            {
                "id": "wing-root-ext",
                "name": "Root Extension",
                "type": "org.setuav.core:root-fairing",
                "attach_to": "main-wing",
            }
        )
        self.explorer.refresh_project(project)
        menu = self._menu("wing-root-ext")
        self.assertEqual([action.text() for action in menu.actions()], ["Rename", "Delete"])

    def test_reset_color_appears_only_when_custom_color_is_set(self) -> None:
        self.assertNotIn("Reset Color", [a.text() for a in self._menu("fuselage").actions()])
        self.api.set_component_color("fuselage", "#ff0000")
        self.assertEqual(self.api.component_color("fuselage"), "#FF0000")
        actions = self._menu("fuselage").actions()
        self.assertEqual(
            [action.text() for action in actions],
            ["Set Color…", "Reset Color", "", "Rename", "Delete"],
        )
        reset = next(a for a in actions if a.text() == "Reset Color")
        self.assertTrue(reset.isEnabled())
        reset.trigger()
        self.assertEqual(self.api.component_color("fuselage"), DEFAULT_COMPONENT_COLOR)
        self.assertNotIn("Reset Color", [a.text() for a in self._menu("fuselage").actions()])
        self.api.undo()
        self.assertEqual(self.api.component_color("fuselage"), "#FF0000")

    def test_delete_removes_the_component_with_its_subparts_in_one_edit(self) -> None:
        self.explorer._ops.confirm_delete = lambda *_args, **_kwargs: True
        self.api.set_selection({"id": "main-wing"})
        delete = self._menu("main-wing").actions()[-1]
        delete.trigger()

        project = self.api.project
        assert project is not None
        # The row and the editor go at once; the edit follows on the event loop.
        self.assertTrue(self.explorer._item_map["main-wing"].isHidden())
        self.assertIsNone(self.api.current_selection)
        self.assertIsNotNone(project.get_component("main-wing"))
        QApplication.processEvents()

        for component_id in ("main-wing", "aileron", "main-wing-flap"):
            self.assertIsNone(project.get_component(component_id))
        self.assertEqual(self.api.undo_count, 1)
        self.api.undo()
        self.assertIsNotNone(project.get_component("main-wing"))
        self.assertIsNotNone(project.get_component("aileron"))

    def test_component_named_like_folder_opens_component_context_menu(self) -> None:
        # Components named "Plots" or "Constraints" must still open the component menu,
        # not the folder menu.
        from PySide6.QtCore import QPoint

        for folder_name in ("Plots", "Constraints"):
            project = self.api.project
            assert project is not None
            wing = project.get_component("main-wing")
            assert wing is not None
            wing["name"] = folder_name
            self.explorer.refresh_project(project)

            item = self.explorer._item_map["main-wing"]
            rect = self.explorer.visualItemRect(item)
            called: list[str] = []
            cm = self.explorer._context_menu
            orig_default = cm.open_default_context_menu
            orig_plots = cm.open_analysis_plots_group_menu
            orig_constraints = cm.open_constraints_group_menu
            cm.open_default_context_menu = (  # type: ignore[method-assign]
                lambda *_a, _c=called, _n=folder_name, **_kw: _c.append(f"component:{_n}")
            )
            cm.open_analysis_plots_group_menu = (  # type: ignore[method-assign]
                lambda *_a, _c=called, **_kw: _c.append("folder:plots")
            )
            cm.open_constraints_group_menu = (  # type: ignore[method-assign]
                lambda *_a, _c=called, **_kw: _c.append("folder:constraints")
            )
            try:
                cm.open_context_menu(QPoint(rect.center()))
            finally:
                cm.open_default_context_menu = orig_default  # type: ignore[method-assign]
                cm.open_analysis_plots_group_menu = orig_plots  # type: ignore[method-assign]
                cm.open_constraints_group_menu = orig_constraints  # type: ignore[method-assign]
            self.assertEqual(called, [f"component:{folder_name}"])


if __name__ == "__main__":
    unittest.main()


def test_component_type_label_comes_from_the_type_contribution() -> None:
    from setuav_studio.api import ComponentTypeContribution
    from setuav_studio.ui.panels.project_explorer.style import format_component_type

    api = StudioAPI()
    api.register_component_type(
        ComponentTypeContribution(
            id="org.test:surface",
            name="Surface",
            describe=lambda component: f"Surface ({component['parameters']['kind']})",
        )
    )
    api.register_component_type(ComponentTypeContribution(id="org.test:box", name="Box"))
    surface = {"id": "s", "type": "org.test:surface", "parameters": {"kind": "flap"}}
    box = {"id": "b", "type": "org.test:box", "parameters": {}}

    assert format_component_type(surface, [surface, box], api) == "Surface (flap)"
    assert format_component_type(box, [surface, box], api) == "Box"


def test_delete_analysis_config_and_undo_restores_results(tmp_path: Any) -> None:
    from setuav_studio.project import create_project
    from setuav_studio.solver import SolverConfig, SolverResult

    get_qapp()
    api = StudioAPI()
    project = create_project(tmp_path / "analysis_undo.suav")
    cfg = SolverConfig(config_id="cfg-1", solver_id="org.test.solver", name="Cruise Polar")
    result = SolverResult(id="res-1", solver_id="org.test.solver", config=cfg)
    project.add_solver_config(cfg)
    project.add_solver_result(result)
    api._host.set_project(project)

    explorer = ProjectExplorer(api)
    try:
        explorer._ops.confirm_delete = lambda *_args, **_kwargs: True  # type: ignore[method-assign]
        explorer._ops.delete_analysis_config_item({"config_id": "cfg-1", "name": "Cruise Polar"})

        assert project.get_solver_config("cfg-1") is None
        assert project.get_solver_result("res-1") is None

        api.undo()
        assert project.get_solver_config("cfg-1") is not None
        assert project.get_solver_result("res-1") is not None
    finally:
        explorer.deleteLater()


def test_delete_key_removes_selected_component_from_tree_and_viewport(tmp_path: Any) -> None:
    from unittest.mock import patch

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent

    from setuav_studio.project import create_project
    from setuav_studio.ui.dialog.message import MessageDialog
    from setuav_studio.ui.viewport import StudioViewport

    app = get_qapp()
    api = studio_api_with_ui()
    project = create_project(tmp_path / "delete_shortcut.suav")
    project.data["components"] = [
        {"id": "wing", "name": "Main Wing", "type": "org.setuav.core:lifting-surface"},
        {"id": "boom", "name": "Tail Boom", "type": "org.setuav.core:boom"},
    ]
    api._host.set_project(project)

    explorer = ProjectExplorer(api)
    viewport = StudioViewport(api=api)
    try:
        with patch.object(
            MessageDialog,
            "question",
            return_value=MessageDialog.StandardButton.Yes,
        ):
            # 1. Delete key in Project Explorer tree
            api.set_selection(project.get_component("wing"))
            app.processEvents()
            event = QKeyEvent(
                QKeyEvent.Type.KeyPress,
                Qt.Key.Key_Delete,
                Qt.KeyboardModifier.NoModifier,
            )
            explorer.keyPressEvent(event)
            app.processEvents()
            assert project.get_component("wing") is None
            assert project.get_component("boom") is not None

            # 2. Delete key in 3D Viewport
            api.set_selection(project.get_component("boom"))
            app.processEvents()
            event = QKeyEvent(
                QKeyEvent.Type.KeyPress,
                Qt.Key.Key_Delete,
                Qt.KeyboardModifier.NoModifier,
            )
            viewport.keyPressEvent(event)
            app.processEvents()
            assert project.get_component("boom") is None
    finally:
        explorer.deleteLater()
        viewport.deleteLater()
