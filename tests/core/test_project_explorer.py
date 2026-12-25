"""Tests for the layout of the project explorer tree."""

from __future__ import annotations

import time
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QTreeWidgetItem

from setuav_studio.api import ComponentMenuItemContribution, StudioAPI
from setuav_studio.model.appearance import DEFAULT_COMPONENT_COLOR
from setuav_studio.project import create_project, open_project
from setuav_studio.solver import SolverConfig, SolverResult
from setuav_studio.solver.results import TableDefinition
from setuav_studio.testing import studio
from setuav_studio.ui.panels.project_explorer import ProjectExplorer, ProjectExplorerPanel
from setuav_studio.ui.panels.project_explorer.tree_builder import VEHICLE_SELECTION
from tests._common import (
    TEST_PROJECT_PATH,
    get_qapp,
    register_fixture_component_types,
    studio_api_with_ui,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from setuav_studio.ui.shell.view_area import ViewArea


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

    def test_the_tables_and_plots_groups_show_what_they_are_of(self) -> None:
        from setuav_studio.solver import SolverConfig
        from setuav_studio.ui.editor import ScriptPropertyEditor, SolverConfigPropertyEditor
        from setuav_studio.ui.shell.native_registrations import register_native_editors

        register_native_editors(self.api)
        project = self.api.project
        assert project is not None
        config = SolverConfig(solver_id="org.test.solver", name="Alpha Sweep")
        project.add_solver_config(config)
        for owner, editor_type in (
            (config.config_id, SolverConfigPropertyEditor),
            ("balance.py", ScriptPropertyEditor),
        ):
            for kind in ("analysis_tables_group", "analysis_plots_group"):
                editor = self.api.ui.create_component_editor(
                    {"kind": kind, "id": f"{owner}:{kind}", "result_id": "r", "config_id": owner}
                )
                self.assertIsInstance(editor, editor_type)
                assert editor is not None
                self.addCleanup(editor.deleteLater)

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

    def test_what_the_plugins_add_shares_one_add_submenu_each_plugin_apart(self) -> None:
        def first(component: dict[str, Any]) -> tuple[ComponentMenuItemContribution, ...]:
            return (
                ComponentMenuItemContribution(title="Tip", callback=lambda: None, adds=True),
                ComponentMenuItemContribution(title="Scale…", callback=lambda: None),
            )

        def second(component: dict[str, Any]) -> tuple[ComponentMenuItemContribution, ...]:
            return (
                ComponentMenuItemContribution(title="Spar", callback=lambda: None, adds=True),
                ComponentMenuItemContribution(
                    title="Joint", callback=lambda: None, adds=True, enabled=False
                ),
            )

        self.api._remove_component_menu_provider("org.test.menu")
        self.api.register_component_menu_provider("org.test.first", first)
        self.api.register_component_menu_provider("org.test.second", second)
        actions = self._menu("fuselage").actions()
        self.assertEqual(
            [action.text() for action in actions],
            ["Add", "Scale…", "", "Set Color…", "", "Rename", "Delete"],
        )
        submenu = actions[0].menu()
        assert isinstance(submenu, QMenu)
        self.assertEqual([a.text() for a in submenu.actions()], ["Tip", "", "Spar", "Joint"])
        self.assertEqual([a.isEnabled() for a in submenu.actions()][-1], False)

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


def test_problem_markers_on_tree_nodes_parents_tooltips_and_click_selection(
    tmp_path: Path,
) -> None:
    """Step 26: targeted problems mark components/plugin nodes, show tooltips, mark collapsed parents, and select on click."""
    from setuav_studio.api import (
        ComponentTreeNodeContribution,
        Problem,
        ProjectTreeNodeContribution,
    )
    from setuav_studio.project import create_project
    from setuav_studio.ui.dialog.problems import ProblemsDialog
    from setuav_studio.ui.panels.project_explorer.style import (
        DESCENDANT_PROBLEM_ROLE,
        PROBLEM_SEVERITY_ROLE,
    )

    app = get_qapp()
    api = studio_api_with_ui()
    project = create_project(tmp_path / "problems.suav")
    project.data["components"] = [
        {"id": "wing", "name": "Main Wing", "type": "org.setuav.core:lifting-surface"},
        {
            "id": "aileron",
            "name": "Aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "wing",
        },
    ]
    api._host.set_project(project)
    api.register_component_tree_provider(
        "test.comp_nodes",
        lambda c: (
            (
                ComponentTreeNodeContribution(
                    id="node.spar",
                    title="Spar",
                    selection={"kind": "print3d_feature", "id": "wing-spar"},
                    tooltip="Main spar",
                ),
            )
            if c.get("id") == "wing"
            else ()
        ),
    )
    api.register_project_tree_provider(
        "test.proj_nodes",
        lambda _p: (
            ProjectTreeNodeContribution(
                id="node.settings",
                title="Settings",
                selection={"kind": "print3d_settings", "id": "print3d-settings"},
            ),
        ),
    )
    explorer = ProjectExplorer(api)
    try:
        api.set_problems(
            "test.src",
            [
                Problem(
                    "p1", "Spar failed", "Spar too thick", severity="error", target="wing-spar"
                ),
                Problem(
                    "p2",
                    "Settings warn",
                    "Check tolerance",
                    severity="warning",
                    target="print3d-settings",
                ),
            ],
        )
        app.processEvents()

        spar_item = next(
            item
            for item, elem in explorer._element_map.items()
            if isinstance(elem, dict) and elem.get("id") == "wing-spar"
        )
        settings_item = next(
            item
            for item, elem in explorer._element_map.items()
            if isinstance(elem, dict) and elem.get("id") == "print3d-settings"
        )
        wing_item = explorer._item_map["wing"]

        assert spar_item.data(0, PROBLEM_SEVERITY_ROLE) == "error"
        assert "Spar too thick" in spar_item.toolTip(0)
        assert "Main spar" in spar_item.toolTip(0)
        assert settings_item.data(0, PROBLEM_SEVERITY_ROLE) == "warning"
        assert "Check tolerance" in settings_item.toolTip(0)
        assert wing_item.data(0, DESCENDANT_PROBLEM_ROLE) == "error"

        # Clicking a problem with a target selects that item in the tree.
        dialog = ProblemsDialog(api.plugin_problems(), api=api)
        dialog._on_cell_clicked(0, 0)
        app.processEvents()
        assert api.current_selection == {"kind": "print3d_feature", "id": "wing-spar"}
        assert explorer.currentItem() is spar_item
        dialog.deleteLater()

        # Clearing problems removes markers and restores base tooltip.
        api.clear_problems("test.src")
        app.processEvents()
        assert spar_item.data(0, PROBLEM_SEVERITY_ROLE) is None
        assert spar_item.toolTip(0) == "Main spar"
        assert wing_item.data(0, DESCENDANT_PROBLEM_ROLE) is None
    finally:
        explorer.deleteLater()


def test_violated_constraints_are_marked_by_their_severity(tmp_path: Path) -> None:
    from setuav_studio.model.constraint import CONSTRAINT_TYPE
    from setuav_studio.project import create_project
    from setuav_studio.ui.panels.project_explorer.style import (
        DESCENDANT_PROBLEM_ROLE,
        PROBLEM_SEVERITY_ROLE,
    )

    get_qapp()
    api = studio_api_with_ui()
    api._host.set_project(create_project(tmp_path / "constraints.suav"))

    def constraint(expression: str, severity: str) -> str:
        record = api.add_record(
            CONSTRAINT_TYPE,
            name=f"{severity} {expression}",
            parameters={"expression": expression, "severity": severity, "enabled": True},
        )
        return str(record["id"])

    violated = {severity: constraint("1 > 2", severity) for severity in ("info", "warning")}
    violated["error"] = constraint("1 > 2", "error")
    held = constraint("1 < 2", "error")
    broken = constraint("no_such_value > 2", "warning")

    explorer = ProjectExplorer(api)
    try:

        def marker(constraint_id: str) -> object:
            return explorer._item_map[constraint_id].data(0, PROBLEM_SEVERITY_ROLE)

        assert {s: marker(i) for s, i in violated.items()} == {s: s for s in violated}
        assert marker(held) is None
        assert marker(broken) == "error"
        group = explorer._constraints_group_item
        assert group is not None
        assert group.data(0, DESCENDANT_PROBLEM_ROLE) == "error"

        # Editing the rule or its severity marks it anew.
        project = api.project
        assert project is not None
        record = project.get_record(violated["info"])
        assert record is not None
        api.set_field(record, "severity", "error")
        assert marker(violated["info"]) == "error"
        api.set_field(record, "expression", "1 < 2")
        assert marker(violated["info"]) is None
    finally:
        explorer.deleteLater()


def test_an_analysis_whose_result_is_out_of_date_is_a_problem(tmp_path: Path) -> None:
    from setuav_studio.project import create_project, open_project, save_project
    from setuav_studio.solver import AbstractSolver, SolverConfig, SolverResult
    from setuav_studio.ui.dialog.problems import ProblemsDialog
    from setuav_studio.ui.panels.project_explorer.style import PROBLEM_SEVERITY_ROLE

    class _Weigh(AbstractSolver):
        def run(self) -> SolverResult:
            return SolverResult(solver_id="test.weigh", config=self.config)

    get_qapp()
    api = studio_api_with_ui()
    api.register_solver("test.weigh", _Weigh)
    project = create_project(tmp_path / "plane.suav")
    api._host.set_project(project)
    config = SolverConfig(solver_id="test.weigh", name="Weight")
    api.add_solver_config(config)
    explorer = ProjectExplorer(api)

    def reported() -> list[str | None]:
        targets = [problem.target for problem in api.plugin_problems()]
        item = explorer._item_map[config.config_id]
        marked = item.data(0, PROBLEM_SEVERITY_ROLE)
        assert marked == ("warning" if targets else None)
        return targets

    assert reported() == [], "it has no result yet"
    api.run_analysis(config.config_id)
    deadline = time.monotonic() + 10
    while not api.get_solver_results() and time.monotonic() < deadline:
        QApplication.processEvents()
    assert api.get_solver_results()
    assert reported() == []

    api.add_parameter("payload")
    assert reported() == [config.config_id]
    dialog = ProblemsDialog(api.plugin_problems(), api=api)
    dialog.problem_table.cellClicked.emit(0, 0)
    assert explorer.currentItem() is explorer._item_map[config.config_id]
    api.undo()
    assert reported() == []

    api.add_parameter("payload")
    save_project(project)
    api._host.set_project(open_project(tmp_path / "plane.suav"))
    assert reported() == [config.config_id], "it is known as soon as the project opens"
    api._remove_solver("test.weigh")
    api.notify_project_content_changed()
    assert reported() == [], "without its solver there is no telling"
    dialog.deleteLater()
    explorer.deleteLater()


def test_marking_problems_renames_nothing(tmp_path: Path) -> None:
    from setuav_studio.ui.panels.project_explorer import ProjectExplorer

    get_qapp()
    api = studio(ui=True)
    api._host.set_project(create_project(tmp_path / "plane.suav"))
    assert api.project is not None
    api.project.data["components"].append({"id": "box", "type": "org.test:box", "parameters": {}})
    constant = api.add_parameter("wing_area")
    said: list[str] = []
    api._host.bind_status_handler(lambda message, _level, _timeout: said.append(message))
    explorer = ProjectExplorer(api)
    explorer.set_project(api.project)

    assert explorer._item_map[f"param_{constant}"].text(0) == constant
    assert "name" not in api.project.data["components"][0]
    assert said == []
    explorer.deleteLater()


def test_deriver_and_expression_diagnostics_populate_problem_target(tmp_path: Path) -> None:
    """Step 26: derive failures, broken record refs, and formula diagnostics set Problem.target."""
    from setuav_studio.api import (
        ComponentTypeContribution,
        ParameterField,
        RecordTypeContribution,
    )
    from setuav_studio.project import create_project
    from setuav_studio.ui.shell.status_bar import StatusBarManager

    api = studio_api_with_ui()

    def _bad_derive(comp: dict[str, Any], _by_id: Any) -> None:
        if comp.get("bad"):
            raise ValueError("invalid span")

    api.register_component_type(
        ComponentTypeContribution("org.test:wing", "Wing", derive=_bad_derive)
    )
    api.register_record_type(
        RecordTypeContribution(
            id="org.test:link",
            name="Link",
            fields=(
                ParameterField(
                    key="partner",
                    label="Partner",
                    field_type=str,
                    component_type="org.test:wing",
                ),
            ),
            project_wide=True,
        )
    )
    project = create_project(tmp_path / "targets.suav")
    project.data["components"] = [{"id": "w1", "name": "W1", "type": "org.test:wing", "bad": True}]
    project.data["records"] = [
        {"id": "lnk", "type": "org.test:link", "parameters": {"partner": "missing"}}
    ]
    project.expression_diagnostics = [
        {
            "component_id": "w1",
            "path": "parameters.span",
            "expression": "= -1",
            "message": "Span is at least 1, not -1",
            "severity": "warning",
        }
    ]
    api._host.set_project(project)
    api.derive_components(project, report_errors=False)

    plugin_targets = {(p.source, p.target) for p in api.plugin_problems()}
    assert ("Records", "lnk") in plugin_targets
    assert ("Derive", "w1") in plugin_targets

    # Verify StatusBarManager also attaches target to expression diagnostics.
    bar = StatusBarManager.__new__(StatusBarManager)
    bar._api = api
    bar._checker = type("_C", (), {"check_all": lambda self, *_a, **_k: []})()  # type: ignore[assignment]
    bar._problems = []
    bar._problems_window = None
    bar._update_problems_badge = lambda: None  # type: ignore[method-assign]
    project.expression_diagnostics = [
        {
            "component_id": "w1",
            "path": "parameters.span",
            "expression": "= -1",
            "message": "Span is at least 1, not -1",
            "severity": "warning",
        }
    ]
    problems = bar.evaluate_problems(project)
    expr_probs = [p for p in problems if p.source == "Expression"]
    assert expr_probs and expr_probs[0].target == "w1"


def test_scripts_are_listed_with_what_they_saved(qapp: QApplication, tmp_path: Path) -> None:
    from setuav_studio.project.scripts import script_result
    from setuav_studio.solver.results import PlotDefinition, TableDefinition

    api = studio_api_with_ui()
    project = open_project(TEST_PROJECT_PATH)
    api._host.set_project(project)
    explorer = ProjectExplorer(api)
    assert explorer._scripts_group_item is None  # Not without a script.

    explorer._ops.new_script()
    explorer._ops.new_script()
    table, plot = TableDefinition("Spans"), PlotDefinition("Stall", table_id="Spans")
    for script in ("project/script.py", "registered/other.py"):
        saved = script_result(script, {"Spans": table}, {"Stall": plot})
        project.add_solver_result(saved)
    api.notify_project_content_changed()

    group = explorer._scripts_group_item
    assert group is not None
    # What a script that is not the project's saved is listed all the same.
    assert _child_texts(group) == ["script.py", "script_2.py", "other.py"]
    script = explorer._item_map["project/script.py"]
    tables, plots = script.child(0), script.child(1)
    assert tables is not None and _child_texts(tables) == ["Spans"]
    assert plots is not None and _child_texts(plots) == ["Stall"]

    script.setText(0, "spans")
    assert "project/spans.py" in explorer._item_map
    assert api.current_selection == explorer._element_map[explorer._item_map["project/spans.py"]]
    explorer._ops.duplicate_script("project/spans.py")
    assert api.scripts() == ["project/script_2.py", "project/spans.py", "project/spans_2.py"]
    explorer._ops.confirm_delete = lambda *_args, **_kwargs: True  # type: ignore[method-assign]
    explorer._ops.delete_item(explorer._item_map["registered/other.py"])
    explorer._ops.delete_item(explorer._item_map["project/spans.py"])
    assert not project.script_results and "project/spans.py" not in api.scripts()
    for script_id in api.scripts():
        explorer._ops.delete_item(explorer._item_map[script_id])
    assert explorer._scripts_group_item is None


def test_the_selected_script_is_saved_in_a_file(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from setuav_studio.ui.dialog.message import MessageDialog
    from setuav_studio.ui.dialog.save_file import QFileDialog
    from setuav_studio.ui.panels.project_explorer import dialog_actions

    api = studio_api_with_ui()
    api._host.set_project(open_project(TEST_PROJECT_PATH))
    assert dialog_actions.selected_script(api) is None
    dialog_actions.new_script_action(api)
    script = dialog_actions.selected_script(api)
    assert script == "project/script.py"

    warned: list[str] = []
    monkeypatch.setattr(MessageDialog, "warning", lambda _p, _t, text: warned.append(text))
    typed = tmp_path / "spans"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(typed), ""))
    dialog_actions.save_script_as_action(api, script)
    file = tmp_path / "spans.py"
    assert file.read_text(encoding="utf-8") == api.script_text(script)
    # The name was typed without its end, so the user was not asked about this file.
    file.write_text("mine\n", encoding="utf-8")
    dialog_actions.save_script_as_action(api, script)
    assert (file.read_text(encoding="utf-8"), warned) == (
        "mine\n",
        ["There is a spans.py already."],
    )


def test_an_open_table_shows_what_the_script_saved_last(view_area: ViewArea) -> None:
    from setuav_studio.project.scripts import script_result
    from setuav_studio.solver.results import TableDefinition
    from setuav_studio.ui.panels.results.result_views import ResultViews
    from setuav_studio.ui.panels.results.table_panel import AnalysisTablePanel

    api = studio_api_with_ui()
    project = open_project(TEST_PROJECT_PATH)
    api._host.set_project(project)
    ResultViews(api, view_area)
    for spans in ([1.0], [1.0, 2.0]):
        table = TableDefinition("Spans", data={"span": spans})
        project.add_solver_result(script_result("project/a.py", {"Spans": table}, {}))
        api.notify_project_content_changed()
        api.set_selection(
            {
                "kind": "analysis_table",
                "result_id": "script:project/a.py",
                "table_id": "Spans",
                "id": "t",
            }
        )
        panel = view_area.view("table:script:project/a.py:Spans")
        assert isinstance(panel, AnalysisTablePanel) and panel._current_table == table


@pytest.fixture
def polar(tmp_path: Path) -> Iterator[tuple[StudioAPI, ProjectExplorer]]:
    """The tree of a project with one analysis, its table and its plot."""
    get_qapp()
    api = studio_api_with_ui()
    project = create_project(tmp_path / "polar.suav")
    config = SolverConfig(config_id="cfg", solver_id="org.test.solver", name="Polar")
    result = SolverResult(id="res", solver_id="org.test.solver", config=config)
    result.tables["polar"] = TableDefinition("polar", data={"alpha": [0.0], "cl": [0.1]})
    result.add_plot("lift", "polar", "alpha", ["cl"], title="Lift")
    project.add_solver_config(config)
    project.add_solver_result(result)
    api._host.set_project(project)
    explorer = ProjectExplorer(api)
    explorer.resize(400, 600)
    explorer.show()
    explorer.expandAll()
    yield api, explorer
    explorer.close()
    explorer.deleteLater()


def _context_menu(explorer: ProjectExplorer, item_id: str) -> dict[str, bool]:
    """The commands in the context menu of ``item_id``, and whether each is enabled."""
    shown: dict[str, bool] = {}

    class Menu(QMenu):
        # Qt returns no action when a menu is dismissed; the PySide6 stub says it does.
        def exec(self, *_args: object) -> None:  # pyright: ignore[reportIncompatibleMethodOverride]
            shown.update({a.text(): a.isEnabled() for a in self.actions() if a.text()})

    with patch("setuav_studio.ui.panels.project_explorer.context_menu.QMenu", Menu):
        rect = explorer.visualItemRect(explorer._item_map[item_id])
        explorer._open_context_menu(rect.center())
    return shown


@pytest.mark.parametrize("read_only", [False, True])
def test_a_read_only_projects_plots_are_not_changed_from_the_tree(
    polar: tuple[StudioAPI, ProjectExplorer], read_only: bool
) -> None:
    api, explorer = polar
    assert api.project is not None
    api.project.read_only = read_only

    for item_id, change in (
        ("res:tables", "Add Plot…"),
        ("res:table:polar", "Add Plot…"),
        ("res:plots", "Add Plot…"),
        ("res:plot:lift", "Delete"),
    ):
        assert _context_menu(explorer, item_id)[change] is not read_only


def test_delete_key_deletes_a_plot_and_leaves_the_groups_of_an_analysis(
    polar: tuple[StudioAPI, ProjectExplorer],
) -> None:
    api, explorer = polar
    project = api.project
    assert project is not None
    explorer._ops.confirm_delete = (  # type: ignore[method-assign]
        lambda title, *_args, **_kwargs: pytest.fail(f"asked to delete {title}")
    )
    for item_id in ("res:tables", "res:plots", "res:table:polar", "res:plot:lift"):
        explorer.setCurrentItem(explorer._item_map[item_id])
        QTest.keyClick(explorer, Qt.Key.Key_Delete)
        if item_id != "res:plot:lift":
            assert api.undo_count == 0

    result = project.get_solver_result("res")
    assert result is not None
    assert (list(result.tables), list(result.plots)) == (["polar"], [])
    api.undo()
    restored = project.get_solver_result("res")
    assert restored is not None and list(restored.plots) == ["lift"]


def test_the_filter_stays_after_an_edit() -> None:
    get_qapp()
    api = studio_api_with_ui()
    register_fixture_component_types(api)
    api._host.set_project(open_project(TEST_PROJECT_PATH))
    panel = ProjectExplorerPanel(api)
    try:
        explorer = panel.explorer
        panel.search_edit.setText("wing")
        assert explorer._item_map["fuselage"].isHidden()

        api.rename_component("main-wing", "Big Wing")

        assert explorer._item_map["fuselage"].isHidden()
        assert not explorer._item_map["main-wing"].isHidden()
        panel.search_edit.clear()
        assert not explorer._item_map["fuselage"].isHidden()
    finally:
        panel.deleteLater()
