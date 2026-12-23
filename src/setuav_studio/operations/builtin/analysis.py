"""The project's analyses: adding, setting and running them, and reading results."""

from __future__ import annotations

import difflib
from typing import TYPE_CHECKING, Any

from setuav_studio.api.contributions import OperationContribution, ParameterField
from setuav_studio.solver.chain import result_state

from ..errors import (
    CANCELLED,
    FAILED,
    NOT_FOUND,
    OperationError,
    api_errors,
)
from .component import _text
from .describe import field_info

if TYPE_CHECKING:
    from setuav_studio.solver import SolverConfig
    from setuav_studio.solver.results import SolverResult
    from setuav_studio.task import TaskProgress

    from ..session import Session


def _describe(session: Session, config: SolverConfig) -> dict[str, Any]:
    api = session.api
    solver_cls = api.get_solver_class(config.solver_id)
    configs = api.get_solver_configs()
    current = api.get_current_solver_config()
    return {
        "name": config.name,
        "id": config.config_id,
        "solver": config.solver_id,
        "solver_label": solver_cls.LABEL if solver_cls else None,
        "active": current is not None and current.config_id == config.config_id,
        "running": config.config_id in api.running_analyses(),
        "inputs": {k: configs[v].name if v in configs else None for k, v in config.inputs.items()},
        "result": result_state(session.api, config.config_id),
    }


def _list(session: Session, _inputs: dict[str, Any]) -> list[dict[str, Any]]:
    session.require_project()
    return [_describe(session, c) for c in session.api.get_solver_configs().values()]


def _get(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    config = session.names.analysis(inputs["analysis"])
    return {
        **_describe(session, config),
        "fields": [
            {**field_info(f), "value": session.api.get_field(config, f.key)}
            for f in session.api.analysis_fields(config)
        ],
    }


def _add(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    solver = session.names.solver(inputs["solver"])
    with api_errors():
        config = session.api.add_analysis(solver, inputs["name"])
    return _describe(session, config)


def _set(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    api = session.api
    names = session.names
    config = names.analysis(inputs["analysis"])
    keys = [f.key for f in api.analysis_fields(config)]
    for key, value in (inputs["values"] or {}).items():
        if key not in keys:
            raise OperationError(
                NOT_FOUND,
                f"{config.name} has no field {key!r}",
                closest=difflib.get_close_matches(str(key), keys),
                fields=keys,
            )
        with api_errors():
            api.set_field(config, key, value)
    with api_errors():
        if inputs["name"] is not None:
            api.rename_analysis(config.config_id, inputs["name"])
        if inputs["inputs"]:
            api.set_analysis_inputs(
                config.config_id,
                {
                    key: None if other in (None, "") else names.analysis(str(other)).config_id
                    for key, other in inputs["inputs"].items()
                },
            )
    return _get(session, {"analysis": "#" + config.config_id})


def _remove(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    config = session.names.analysis(inputs["analysis"])
    session.api.remove_solver_config(config.config_id)
    return {"removed": config.name}


def _result_info(result: SolverResult) -> dict[str, Any]:
    return {
        "id": result.id,
        "status": str(result.status),
        "timestamp": result.timestamp,
        "execution_time_ms": result.execution_time_ms,
        "summary": {
            key: {"value": item.value, "unit": item.unit or None, "label": item.label}
            for key, item in result.summary.items()
        },
        "tables": [
            {
                "id": table.id,
                "title": table.title,
                "rows": table.row_count(),
                "columns": [
                    {"key": c.key, "unit": c.unit or None, "label": c.label} for c in table.columns
                ],
            }
            for table in result.tables.values()
        ],
        "warnings": list(result.warnings),
    }


def _run(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    api = session.api
    config = session.names.analysis(inputs["analysis"])
    steps: list[dict[str, Any]] = []
    ended: dict[str, Any] = {}

    def on_step(step: SolverConfig, outcome: str, detail: Any) -> None:
        steps.append(
            {"analysis": step.name, "outcome": outcome}
            | ({"error": str(detail)} if outcome == "failed" else {})
        )
        if step.config_id == config.config_id:
            ended.update(outcome=outcome, detail=detail)

    def on_progress(step: SolverConfig, progress: TaskProgress) -> None:
        if session.on_progress is not None:
            session.on_progress(step.name, progress)

    with api_errors():
        api.run_analysis(config.config_id, on_step=on_step, on_progress=on_progress)
    try:
        in_time = session.wait_until(lambda: bool(ended), inputs["timeout"])
    except BaseException:
        # Interrupted, or its progress callback failed: nobody waits for it any more.
        api.cancel_analysis(config.config_id)
        raise
    if not in_time:
        api.cancel_analysis(config.config_id)
        raise OperationError(
            FAILED,
            f"{config.name} was stopped: it did not end within {inputs['timeout']:g} s",
            steps=steps,
        )
    outcome = ended["outcome"]
    if outcome == "cancelled":
        raise OperationError(CANCELLED, f"{config.name} was cancelled", steps=steps)
    if outcome != "completed":
        failed = next(step for step in steps if step["outcome"] == "failed")
        message = f"{failed['analysis']} failed: {failed['error']}"
        if outcome == "skipped":
            message = f"{config.name} did not run, as {message}"
        raise OperationError(FAILED, message, steps=steps)
    return {"analysis": config.name, "steps": steps, "result": _result_info(ended["detail"])}


def _results(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    config = session.names.analysis(inputs["analysis"])
    results = session.require_project().results_of_config(config.config_id)
    if not results:
        raise OperationError(NOT_FOUND, f"{config.name} has no result; run it with analysis.run")
    latest = results[-1]
    found: dict[str, Any] = {
        "analysis": config.name,
        "state": result_state(session.api, config.config_id),
        **_result_info(latest),
    }
    if inputs["table"]:
        table = latest.tables.get(inputs["table"])
        if table is None:
            raise OperationError(
                NOT_FOUND,
                f"{config.name}'s result has no table {inputs['table']!r}",
                tables=list(latest.tables),
            )
        rows = table.to_rows()
        found["rows"] = rows if inputs["limit"] is None else rows[: inputs["limit"]]
    return found


_ANALYSIS = _text("analysis", "Analysis")

OPERATIONS = (
    OperationContribution(
        "analysis.list",
        "List Analyses",
        "The project's analyses: name, solver, the analyses they take results from and "
        "whether their latest result is current, stale or none.",
        _list,
    ),
    OperationContribution(
        "analysis.get",
        "Get Analysis",
        "An analysis, by its name or #<id>, with its fields and their values.",
        _get,
        inputs=(_ANALYSIS,),
    ),
    OperationContribution(
        "analysis.add",
        "Add Analysis",
        "Add an analysis of `solver`, by its id (types.list lists them) or the last words "
        "of it no other ends in (level_flight), with its defaults for the "
        "project; `name` defaults to the solver's, numbered when taken.",
        _add,
        inputs=(_text("solver", "Solver"), _text("name", "Name", optional=True)),
        mutates=True,
    ),
    OperationContribution(
        "analysis.set",
        "Set Analysis",
        "Set an analysis's field `values` (each as its field takes it, in its unit), its "
        "`name`, or its `inputs`: input name to the analysis it takes results from ('' "
        "to clear).",
        _set,
        inputs=(
            _ANALYSIS,
            ParameterField(
                key="values",
                label="Values",
                field_type=dict,
                default=None,
                optional=True,
                allow_formula=False,
            ),
            _text("name", "Name", optional=True),
            ParameterField(
                key="inputs",
                label="Inputs",
                field_type=dict,
                default=None,
                optional=True,
                allow_formula=False,
            ),
        ),
        mutates=True,
    ),
    OperationContribution(
        "analysis.remove",
        "Remove Analysis",
        "Remove an analysis and its results.",
        _remove,
        inputs=(_ANALYSIS,),
        mutates=True,
    ),
    OperationContribution(
        "analysis.run",
        "Run Analysis",
        "Run an analysis, after those it takes results from whose results are missing or "
        "stale, and wait for it; it is stopped when `timeout` seconds pass first. Gives "
        "each step's outcome and the result's summary, tables and warnings.",
        _run,
        inputs=(
            _ANALYSIS,
            ParameterField(
                key="timeout",
                label="Timeout",
                unit="s",
                default=None,
                min_value=0.0,
                exclusive_min=True,
                optional=True,
                allow_formula=False,
            ),
        ),
        mutates=True,
        undoable=False,
    ),
    OperationContribution(
        "analysis.results",
        "Analysis Results",
        "The latest result of an analysis: its summary, tables and warnings, values in "
        "their units; with `table`, that table's rows, the first `limit` of them.",
        _results,
        inputs=(
            _ANALYSIS,
            _text("table", "Table", optional=True),
            ParameterField(
                key="limit",
                label="Limit",
                field_type=int,
                default=None,
                min_value=1,
                optional=True,
                allow_formula=False,
            ),
        ),
    ),
)

__all__ = ["OPERATIONS"]
