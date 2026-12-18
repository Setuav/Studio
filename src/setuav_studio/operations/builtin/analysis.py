"""The project's analyses: adding, setting and running them, and reading results."""

from __future__ import annotations

import dataclasses
import difflib
from typing import TYPE_CHECKING, Any

from setuav_studio.api.contributions import OperationContribution, ParameterField

from ..errors import (
    CANCELLED,
    CONFLICT,
    FAILED,
    INVALID_VALUE,
    NOT_FOUND,
    OperationError,
    api_errors,
)
from .component import _text
from .describe import field_info

if TYPE_CHECKING:
    from setuav_studio.solver import SolverConfig
    from setuav_studio.solver.results import SolverResult

    from ..session import Session


def _result_state(session: Session, config: SolverConfig) -> str:
    """``current``, ``stale`` or ``none``: whether its latest result still holds."""
    from setuav_studio.solver.chain import Chain

    project = session.require_project()
    if not project.results_of_config(config.config_id):
        return "none"
    try:
        fresh = Chain(session.api, config.config_id).fresh_result(config.config_id)
    except ValueError:
        return "stale"
    return "current" if fresh is not None else "stale"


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
        "result": _result_state(session, config),
    }


def _solver_fields(session: Session, config: SolverConfig) -> list[ParameterField]:
    solver_cls = session.api.get_solver_class(config.solver_id)
    return list(solver_cls.PARAMETER_FIELDS) if solver_cls else []


def _list(session: Session, _inputs: dict[str, Any]) -> list[dict[str, Any]]:
    session.require_project()
    return [_describe(session, c) for c in session.api.get_solver_configs().values()]


def _get(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    config = session.names.analysis(inputs["analysis"])
    return {
        **_describe(session, config),
        "fields": [
            {**field_info(f), "value": config.parameters.get(f.key, f.default)}
            for f in _solver_fields(session, config)
        ],
    }


def _add(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    with api_errors():
        config = session.api.add_analysis(inputs["solver"], inputs["name"])
    return _describe(session, config)


def _set(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    from setuav_studio.model.expression import set_expression
    from setuav_studio.solver.chain import Chain

    api = session.api
    names = session.names
    config = names.analysis(inputs["analysis"])
    fields = {f.key: f for f in _solver_fields(session, config)}
    parameters = dict(config.parameters)
    for key, value in (inputs["values"] or {}).items():
        field = fields.get(str(key))
        if field is None:
            raise OperationError(
                NOT_FOUND,
                f"{config.name} has no field {key!r}",
                closest=difflib.get_close_matches(str(key), list(fields)),
                fields=list(fields),
            )
        try:
            parameters[field.key] = field.check(value)
        except ValueError as error:
            raise OperationError(INVALID_VALUE, str(error), field=field.key) from error
        set_expression(parameters, field.key, None)
    name = config.name
    if inputs["name"] is not None:
        name = inputs["name"].strip()
        if not name:
            raise OperationError(INVALID_VALUE, "An analysis's name cannot be empty")
        if any(
            c.name == name and c.config_id != config.config_id
            for c in api.get_solver_configs().values()
        ):
            raise OperationError(CONFLICT, f"Another analysis is named {name!r}")
    taken = dict(config.inputs)
    solver_cls = api.get_solver_class(config.solver_id)
    declared = solver_cls.INPUTS if solver_cls else {}
    for key, other in (inputs["inputs"] or {}).items():
        if key not in declared:
            raise OperationError(
                NOT_FOUND, f"{config.name} takes no input {key!r}", inputs=sorted(declared)
            )
        if other in (None, ""):
            taken.pop(key, None)
        else:
            taken[key] = names.analysis(str(other)).config_id
    updated = dataclasses.replace(config, name=name, parameters=parameters, inputs=taken)
    api.add_solver_config(updated)
    with api_errors():
        Chain(api, updated.config_id)  # Refuse inputs that name the wrong solver or loop.
    return _get(session, {"analysis": "#" + updated.config_id})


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

    with api_errors():
        api.run_analysis(config.config_id, on_step=on_step)
    if not session.wait_until(lambda: bool(ended), inputs["timeout"]):
        raise OperationError(
            FAILED, f"{config.name} did not end within {inputs['timeout']} s", steps=steps
        )
    outcome = ended["outcome"]
    if outcome == "cancelled":
        raise OperationError(CANCELLED, f"{config.name} was cancelled", steps=steps)
    if outcome != "completed":
        raise OperationError(FAILED, f"{config.name} did not complete", steps=steps)
    return {"analysis": config.name, "steps": steps, "result": _result_info(ended["detail"])}


def _results(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    config = session.names.analysis(inputs["analysis"])
    results = session.require_project().results_of_config(config.config_id)
    if not results:
        raise OperationError(NOT_FOUND, f"{config.name} has no result; run it with analysis.run")
    latest = results[-1]
    found: dict[str, Any] = {
        "analysis": config.name,
        "state": _result_state(session, config),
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
        "Add an analysis of `solver` (types.list lists them) with its defaults for the "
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
        "analysis.run",
        "Run Analysis",
        "Run an analysis, after those it takes results from whose results are missing or "
        "stale, and wait for it; `timeout` in seconds. Gives each step's outcome and the "
        "result's summary and tables.",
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
        "The latest result of an analysis: its summary and tables, values in their "
        "units; with `table`, that table's rows, the first `limit` of them.",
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
