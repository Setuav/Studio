"""The probes: every part of the plugin API the debug plugin tries, with and without Qt."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from setuav_debug import DebugPlugin
from setuav_debug.components import TYPE_DEBUG_BOX, BoxComponent, new_primitive
from setuav_debug.probe import (
    ANCHOR_ABOVE_BOX,
    PLUGIN_ID,
    PROBE_FINISHED,
    PROBE_KIND,
    PROBE_LOG_KIND,
    STEPS_SETTING,
    probe_log,
    record_probe,
    run_background_probe,
    run_process_probe,
    upgrade_probe_log,
)
from setuav_debug.solver import SOLVER_ID_MOCK_GENERATOR

from setuav_studio.api import StudioAPI
from setuav_studio.project import create_project
from setuav_studio.settings import save_settings
from setuav_studio.testing import activate, check_imports_without_qt, check_lifecycle, studio


@pytest.fixture
def api(tmp_path: Path) -> StudioAPI:
    api = studio()
    api._host.set_project(create_project(tmp_path / "probes.suav"))
    return api


def _add_box(api: StudioAPI, component_id: str = "box") -> dict[str, Any]:
    box = {"id": component_id, "name": "Box", **new_primitive(BoxComponent, 50.0)}
    api.edit_project("Add box", lambda: api.project.data["components"].append(box))  # type: ignore[union-attr]
    return box


def _settle(api: StudioAPI) -> None:
    assert api.tasks.wait_for_done(60)


def test_the_plugin_loads_and_runs_without_qt() -> None:
    check_imports_without_qt(
        ["setuav_debug", "setuav_debug.probe", "setuav_debug.report", "setuav_debug.solver"]
    )


def test_without_a_user_interface_the_core_is_registered(api: StudioAPI) -> None:
    manager = activate(DebugPlugin(), api)

    assert api.get_component_type(TYPE_DEBUG_BOX) is not None
    assert api.get_solver_class(SOLVER_ID_MOCK_GENERATOR) is not None
    assert api.attachment_anchor(ANCHOR_ABOVE_BOX) is not None
    manager.deactivate(PLUGIN_ID)
    assert api.get_component_type(TYPE_DEBUG_BOX) is None


def test_the_plugin_deactivates_cleanly(tmp_path: Path) -> None:
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    check_lifecycle(DebugPlugin, studio())
    check_lifecycle(DebugPlugin, studio(ui=True), project=create_project(tmp_path / "a.suav"))


def test_trees_and_menus_offer_the_probes(api: StudioAPI) -> None:
    activate(DebugPlugin(), api)
    assert api.project is not None
    assert api.project_tree_nodes(api.project) == ()

    box = _add_box(api)

    (debug_node,) = api.project_tree_nodes(api.project)
    assert debug_node.title == "Debug" and debug_node.selection["kind"] == PROBE_KIND
    (probe_node,) = api.component_tree_nodes(box)
    assert probe_node.selection == {
        "kind": PROBE_KIND,
        "id": "debug.probe:box",
        "component_id": "box",
    }
    ((add_marker, menu),) = api.component_menu_items(box)
    assert add_marker.title == "Marker" and add_marker.adds
    assert [item.title for item in menu.children] == [
        "Report a Problem",
        "Clear Problems",
        "Run a Background Task",
        "Run in a Separate Process",
    ]

    menu.children[0].callback()  # type: ignore[misc]
    (problem,) = api.plugin_problems()
    assert problem.message == "Reported on Box by the debug plugin"
    assert problem.target == "box", "it marks the box in the project tree"
    menu.children[1].callback()  # type: ignore[misc]
    assert api.plugin_problems() == []


def test_the_project_deriver_counts_the_primitives(api: StudioAPI) -> None:
    activate(DebugPlugin(), api)
    _add_box(api, "a")
    _add_box(api, "b")

    assert api.project is not None
    assert api.project.data["extensions"][PLUGIN_ID]["summary"] == {"primitives": 2}


def test_a_component_attaches_above_a_box(api: StudioAPI) -> None:
    activate(DebugPlugin(), api)
    box = _add_box(api)
    box["transform"] = {"position": {"x": 100.0, "y": 0.0, "z": 50.0}}
    marker = {"id": "marker", "name": "Marker", **new_primitive(BoxComponent, 50.0)}
    marker["attach_to"] = "box"
    marker["anchor"] = {"type": ANCHOR_ABOVE_BOX}
    assert api.project is not None
    api.project.data["components"].append(marker)

    api.derive_components()

    height = float(box["parameters"]["height"])
    assert marker["transform"]["position"]["z"] == pytest.approx(50.0 + height / 2)


def test_a_background_probe_reports_progress_and_is_logged(api: StudioAPI) -> None:
    activate(DebugPlugin(), api)
    save_settings({STEPS_SETTING: 3})
    progress: list[tuple[int, int]] = []
    finished: list[dict[str, str]] = []
    api.subscribe(PROBE_FINISHED, finished.append)
    original = api.tasks.submit

    def submit(name: str, target: Any, **callbacks: Any) -> Any:
        return original(
            name, target, on_progress=lambda p: progress.append((p.current, p.total)), **callbacks
        )

    api.tasks.submit = submit  # type: ignore[method-assign]
    run_background_probe(api)
    _settle(api)

    assert progress[-1] == (3, 3)
    assert finished == [{"probe": "Background task", "detail": "3 steps"}]
    assert [p["name"] for p in probe_log(api.project)] == ["Background task"]


def test_a_process_probe_runs_the_plugins_module_on_its_own(api: StudioAPI) -> None:
    activate(DebugPlugin(), api)
    failures: list[str] = []
    api._host.bind_status_handler(
        lambda message, level, _timeout: failures.append(message) if level == "error" else None
    )

    run_process_probe(api)
    _settle(api)

    assert failures == []
    (entry,) = probe_log(api.project)
    assert entry["name"] == "Separate process"
    assert entry["detail"].startswith("Python ")


def test_the_probe_log_node_lists_the_probes_recorded(api: StudioAPI) -> None:
    activate(DebugPlugin(), api)
    assert api.project is not None
    assert api.project_tree_nodes(api.project) == ()

    record_probe(api, "Manual", "by hand")

    (debug_node,) = api.project_tree_nodes(api.project)
    assert debug_node.children[0].selection == {"kind": PROBE_LOG_KIND, "id": "debug.probe_log"}
    assert [p["name"] for p in probe_log(api.project)] == ["Manual"]
    assert api.get_solver_results() == {}, "the log is no analysis result"


def test_probes_saved_as_names_become_records() -> None:
    data: dict[str, Any] = {"extensions": {PLUGIN_ID: {"probes": ["Old", {"name": "New"}]}}}

    assert upgrade_probe_log(data)
    assert data["extensions"][PLUGIN_ID]["probes"] == [
        {"name": "Old", "detail": "", "at": ""},
        {"name": "New"},
    ]
    assert not upgrade_probe_log(data)


def test_the_probe_page_and_the_settings_page(tmp_path: Path) -> None:
    from PySide6.QtWidgets import QApplication, QPushButton
    from setuav_debug.probe_page import DebugSettingsPage, apply_debug_settings

    from setuav_studio.settings import load_settings

    _app = QApplication.instance() or QApplication([])
    api = studio(ui=True)
    api._host.set_project(create_project(tmp_path / "ui.suav"))
    activate(DebugPlugin(), api)
    box = _add_box(api)

    page: Any = api.ui.create_component_editor(
        {"kind": PROBE_KIND, "id": "debug.probe:box", "component_id": box["id"]}
    )
    assert page is not None
    buttons = [b.text() for b in page.findChildren(QPushButton)]
    assert "Report a Problem" in buttons and "Run in a Separate Process" in buttons
    page.findChild(QPushButton, "debugProbeRecord").click()
    assert page.outcome.text() == "No probe finished yet."
    assert [p["name"] for p in probe_log(api.project)] == ["Manual"]
    assert PLUGIN_ID + ".settings" in api.ui._settings_pages

    log: Any = api.ui.create_component_editor({"kind": PROBE_LOG_KIND, "id": "debug.probe_log"})
    assert log is not None and log.table.rowCount() == 1
    assert log.table.item(0, 0).text() == "Manual"
    page.findChild(QPushButton, "debugProbeRecord").click()
    assert log.table.rowCount() == 2, "it follows the probes recorded"
    log.deleteLater()

    settings = DebugSettingsPage()
    settings.steps.setValue(7)
    apply_debug_settings(settings)
    assert load_settings()[STEPS_SETTING] == 7
    page.deleteLater()
    settings.deleteLater()


def test_the_primitives_are_drawn_through_a_scene_provider(api: StudioAPI) -> None:
    from setuav_debug.components import DEBUG_LAYER, debug_scene_objects

    activate(DebugPlugin(), api)
    box = _add_box(api)
    box["transform"] = {"position": {"x": 10.0, "y": 0.0, "z": 0.0}}

    (obj,) = debug_scene_objects(api.project)

    assert (obj.object_id, obj.layer) == ("box", DEBUG_LAYER)
    assert DEBUG_LAYER in api._scene_providers
