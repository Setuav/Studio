"""Probes of the plugin API that need no user interface.

Each probe uses one thing a plugin can do, so trying them in Studio, or in a
script, shows whether it works: tree and menu contributions, an attachment
anchor, a project deriver and upgrader, problems, a background task with
progress, a process of its own, events and a result provider.
"""

from __future__ import annotations

import datetime
import json
import subprocess
import time
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

from setuav_studio.api import (
    AttachmentAnchorContribution,
    ComponentMenuItemContribution,
    ComponentTreeNodeContribution,
    Problem,
    ProjectTreeNodeContribution,
)
from setuav_studio.plugin import module_command
from setuav_studio.settings import load_settings
from setuav_studio.solver import SolverConfig, SolverResult, SolverStatus
from setuav_studio.solver.results import TableColumn, TableDefinition
from setuav_studio.utilities.transform import resolve_world_transform

from .components import TYPE_DEBUG_BOX, BoxComponent

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.project import ProjectDocument

PLUGIN_ID = "org.setuav.studio.debug"
PROBE_KIND = "debug.probe"
LOG_RESULT_ID = f"{PLUGIN_ID}.log"
PROBE_FINISHED = f"{PLUGIN_ID}.probe_finished"
ANCHOR_ABOVE_BOX = "debug.above_box"
STEPS_SETTING = "debug/probe_steps"
DEFAULT_STEPS = 20

_DEBUG_TYPE_PREFIX = "org.setuav.debug:"


def is_debug_component(component: Mapping[str, Any]) -> bool:
    return str(component.get("type", "")).startswith(_DEBUG_TYPE_PREFIX)


def _extension(data: Mapping[str, Any]) -> dict[str, Any] | None:
    extensions = data.get("extensions")
    extension = extensions.get(PLUGIN_ID) if isinstance(extensions, dict) else None
    return extension if isinstance(extension, dict) else None


def probe_log(project: ProjectDocument | None) -> list[dict[str, Any]]:
    """The probes recorded in the project, oldest first."""
    extension = _extension(project.data) if project is not None else None
    probes = extension.get("probes") if extension is not None else None
    return [p for p in probes if isinstance(p, dict)] if isinstance(probes, list) else []


def record_probe(api: StudioAPI, name: str, detail: str = "") -> None:
    """Record a probe in the project's extension data, as one undoable edit."""
    entry = {
        "name": name,
        "detail": detail,
        "at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
    }
    api.edit_project_extension(
        PLUGIN_ID,
        f"Debug probe: {name}",
        lambda extension: extension.setdefault("probes", []).append(entry),
    )


def upgrade_probe_log(data: dict[str, Any]) -> bool:
    """Project upgrader: probes saved as plain names become records."""
    extension = _extension(data)
    probes = extension.get("probes") if extension is not None else None
    if not isinstance(probes, list) or not any(isinstance(p, str) for p in probes):
        return False
    probes[:] = [{"name": p, "detail": "", "at": ""} if isinstance(p, str) else p for p in probes]
    return True


def derive_summary(project: ProjectDocument) -> None:
    """Project deriver: count the debug primitives into the extension data."""
    count = sum(1 for c in project.data.get("components", []) if is_debug_component(c))
    extension = _extension(project.data)
    if extension is None and count == 0:
        return
    if extension is None:
        extension = project.data.setdefault("extensions", {}).setdefault(PLUGIN_ID, {})
    if extension.get("summary") != {"primitives": count}:
        extension["summary"] = {"primitives": count}


def component_nodes(component: dict[str, Any]) -> tuple[ComponentTreeNodeContribution, ...]:
    """Component tree provider: a Probe node under every debug primitive."""
    if not is_debug_component(component):
        return ()
    node_id = f"debug.probe:{component['id']}"
    return (
        ComponentTreeNodeContribution(
            id=node_id,
            title="Probe",
            selection={"kind": PROBE_KIND, "id": node_id, "component_id": component["id"]},
            icon="debug_panel",
            tooltip="Try the plugin API on this component",
        ),
    )


def project_nodes(project: ProjectDocument) -> tuple[ProjectTreeNodeContribution, ...]:
    """Project tree provider: a Debug node, with the probe log once there is one."""
    components = project.data.get("components", [])
    if not probe_log(project) and not any(is_debug_component(c) for c in components):
        return ()
    children: tuple[ProjectTreeNodeContribution, ...] = ()
    if probe_log(project):
        children = (
            ProjectTreeNodeContribution(
                id=f"{LOG_RESULT_ID}.node",
                title="Probe Log",
                selection={
                    "kind": "analysis_tables_group",
                    "id": f"{LOG_RESULT_ID}:tables",
                    "result_id": LOG_RESULT_ID,
                    "name": "Probe Log",
                },
                icon="debug_panel",
            ),
        )
    return (
        ProjectTreeNodeContribution(
            id="debug.root",
            title="Debug",
            selection={"kind": PROBE_KIND, "id": "debug.root"},
            children=children,
            icon="debug_panel",
        ),
    )


def menu_provider(
    api: StudioAPI,
) -> Callable[[dict[str, Any]], tuple[ComponentMenuItemContribution, ...]]:
    """Component menu provider: the probes under Debug in a primitive's context menu."""

    def items(component: dict[str, Any]) -> tuple[ComponentMenuItemContribution, ...]:
        if not is_debug_component(component):
            return ()
        component_id = str(component["id"])
        return (
            ComponentMenuItemContribution(
                title="Debug",
                icon="debug_panel",
                children=(
                    ComponentMenuItemContribution(
                        title="Report a Problem", callback=lambda: report_problem(api, component_id)
                    ),
                    ComponentMenuItemContribution(
                        title="Clear Problems", callback=lambda: clear_problems(api)
                    ),
                    ComponentMenuItemContribution(
                        title="Run a Background Task", callback=lambda: run_background_probe(api)
                    ),
                    ComponentMenuItemContribution(
                        title="Run in a Separate Process", callback=lambda: run_process_probe(api)
                    ),
                ),
            ),
        )

    return items


def _resolve_above_box(
    component: Mapping[str, Any],
    target: Mapping[str, Any],
    anchor: Mapping[str, Any],
    by_id: Mapping[str, dict[str, Any]],
) -> tuple[float, float, float] | None:
    position, _rotation = resolve_world_transform(str(target["id"]), by_id)
    height = float(BoxComponent(dict(target)).height)
    return (position[0], position[1], position[2] + height / 2.0)


ABOVE_BOX_ANCHOR = AttachmentAnchorContribution(
    id=ANCHOR_ABOVE_BOX,
    name="Debug: Above the Box",
    target_type=TYPE_DEBUG_BOX,
    fields=(),
    create_default=lambda: {"type": ANCHOR_ABOVE_BOX},
    resolve=_resolve_above_box,
)


def report_problem(api: StudioAPI, component_id: str) -> None:
    """Report a warning on ``component_id`` in the Problems list."""
    component = api.project.get_component(component_id) if api.project is not None else None
    name = component.get("name", component_id) if component is not None else component_id
    api.set_problems(
        PLUGIN_ID,
        [
            Problem(
                id=f"debug.problem.{component_id}",
                title="Debug probe",
                message=f"Reported on {name} by the debug plugin",
                severity="warning",
                source="Plugin",
            )
        ],
    )


def clear_problems(api: StudioAPI) -> None:
    api.clear_problems(PLUGIN_ID)


def probe_steps() -> int:
    """The steps of the background probe, from Studio's settings."""
    value = load_settings().get(STEPS_SETTING, DEFAULT_STEPS)
    return value if isinstance(value, int) and value > 0 else DEFAULT_STEPS


def run_background_probe(api: StudioAPI) -> None:
    """Run a cancellable background task that reports its progress step by step."""
    steps = probe_steps()

    def work(token: Any) -> int:
        for step in range(1, steps + 1):
            token.check_cancelled()
            time.sleep(0.05)
            token.report_progress(step, steps, f"Debug probe step {step} of {steps}")
        return steps

    def finished(done: int) -> None:
        _finish(api, "Background task", f"{done} steps")

    api.tasks.submit("Debug probe", work, on_finished=finished, on_error=_failed(api))


def run_process_probe(api: StudioAPI) -> None:
    """Run ``setuav_debug.report`` in a process of its own, through module_command."""

    def work(_token: Any) -> dict[str, Any]:
        output = subprocess.run(
            module_command("setuav_debug.report"),
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
        )
        return json.loads(output.stdout)

    def finished(report: dict[str, Any]) -> None:
        frozen = " (packaged)" if report.get("frozen") else ""
        detail = f"Python {report['python']} on {report['platform']}{frozen}"
        _finish(api, "Separate process", detail)

    api.tasks.submit("Debug process probe", work, on_finished=finished, on_error=_failed(api))


def _finish(api: StudioAPI, name: str, detail: str) -> None:
    if api.project is not None:
        record_probe(api, name, detail)
    api.publish(PROBE_FINISHED, {"probe": name, "detail": detail})
    api.show_status(f"Debug probe: {name}: {detail}", "success", 5000)


def _failed(api: StudioAPI) -> Callable[[Exception], None]:
    def failed(error: Exception) -> None:
        api.show_status(f"Debug probe failed: {error}", "error", 8000)

    return failed


def log_result(project: ProjectDocument | None) -> SolverResult | None:
    """The probe log as a result for Studio's result views; it is no analysis's."""
    probes = probe_log(project)
    if not probes:
        return None
    table = TableDefinition(
        id="probes",
        title="Probes",
        columns=[
            TableColumn(key="name", label="Probe"),
            TableColumn(key="detail", label="Detail"),
            TableColumn(key="at", label="At"),
        ],
        data={key: [str(p.get(key, "")) for p in probes] for key in ("name", "detail", "at")},
    )
    return SolverResult(
        solver_id=PLUGIN_ID,
        config=SolverConfig(solver_id=PLUGIN_ID, name="Probe Log", config_id=LOG_RESULT_ID),
        id=LOG_RESULT_ID,
        name="Probe Log",
        status=SolverStatus.COMPLETED,
        tables={"probes": table},
    )
