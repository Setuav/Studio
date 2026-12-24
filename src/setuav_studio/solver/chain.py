"""Running an analysis with the analyses it takes results from.

An analysis names, in its configuration's ``inputs``, the analyses whose
results it takes. Running it runs first those whose latest result is missing
or stale, each after the one before, as tasks that wait for each other; an
analysis is stale when the project, its configuration, its inputs or its
solver's version changed since its result was computed, which the result's
fingerprint records.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from functools import partial
from typing import TYPE_CHECKING, Any

from .results import SolverResult

if TYPE_CHECKING:
    from setuav_studio.api.solvers import SolversAPI
    from setuav_studio.project import ProjectDocument
    from setuav_studio.task import TaskProgress

    from .base import SolverConfig


# What a project keeps beside its design: its analyses and outputs, and what saving it
# records of the Studio and the plugins it was saved with.
_BESIDE_THE_DESIGN = (
    "solver_configs",
    "solver_results",
    "outputs",
    "scripts",
    "script_results",
    "format_version",
    "studio_version",
    "data_versions",
    "plugins",
)


def project_state(project: ProjectDocument) -> str:
    """A digest of the project's design: its data without its analyses, their results,
    its outputs, its components' colors and what it was saved with."""
    data = {key: value for key, value in project.data.items() if key not in _BESIDE_THE_DESIGN}
    data["components"] = [
        {key: value for key, value in component.items() if key != "color"}
        for component in data.get("components") or ()
    ]
    text = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _clone_result(result: SolverResult) -> SolverResult:
    """Detached copy of ``result`` safe to pass to a background worker thread."""
    return SolverResult.from_dict(result.to_dict())


class Chain:
    """The analyses ``config_id`` takes results from, planned on the open project.

    @throws ValueError An input names no analysis of the project, one of another
        solver than declared, or the inputs loop.
    """

    def __init__(self, api: SolversAPI, config_id: str) -> None:
        self._api = api
        project = api.project
        if project is None:
            raise RuntimeError("No project is open.")
        self._project = project
        self._fingerprints: dict[str, str] = {}
        self._configs: dict[str, SolverConfig] = {}
        self._declared: dict[str, dict[str, str]] = {}
        self._fresh: dict[str, SolverResult | None] = {}
        self.order: list[SolverConfig] = []
        self._visit(config_id, ())

    def fingerprint(self, config_id: str) -> str:
        """The fingerprint a result of ``config_id`` computed now has."""
        return self._fingerprints[config_id]

    def fresh_result(self, config_id: str) -> SolverResult | None:
        """The latest result of ``config_id`` if it is current, else None.

        Cached for the lifetime of this ``Chain`` so each analysis is checked once.
        """
        if config_id in self._fresh:
            return self._fresh[config_id]
        project = self._api.project
        results = project.results_of_config(config_id) if project is not None else []
        latest = results[-1] if results else None
        result: SolverResult | None = None
        if latest is not None and latest.fingerprint == self._fingerprints.get(config_id):
            result = latest
        self._fresh[config_id] = result
        return result

    def stale(self) -> list[SolverConfig]:
        """The analyses to run, inputs first, planned backward from the target.

        The target always runs. A fresh input of a step that will run is reused
        without inspecting its own inputs; a missing or stale input runs too.
        """
        target = self.order[-1]
        will_run: set[str] = {target.config_id}
        visited: set[str] = set()

        def plan(config_id: str) -> None:
            if config_id in visited:
                return
            visited.add(config_id)
            config = self._configs[config_id]
            for name in self._declared[config_id]:
                input_id = config.inputs[name]
                if input_id in will_run:
                    continue
                if self.fresh_result(input_id) is None:
                    will_run.add(input_id)
                    plan(input_id)

        plan(target.config_id)
        return [c for c in self.order if c.config_id in will_run]

    def _visit(self, config_id: str, path: tuple[str, ...]) -> None:
        if config_id in path:
            raise ValueError("The analyses' inputs loop")
        if config_id in self._fingerprints:
            return
        config = self._api.get_solver_config(config_id)
        if config is None:
            raise ValueError(f"No analysis {config_id!r} in the project")
        solver_cls = self._api.get_solver_class(config.solver_id)
        if solver_cls is None:
            raise ValueError(f"No registered solver found for '{config.solver_id}'")
        declared = dict(getattr(solver_cls, "INPUTS", {}) or {})
        for name, solver_id in declared.items():
            input_id = config.inputs.get(name)
            source = self._api.get_solver_config(input_id) if input_id else None
            if source is None:
                raise ValueError(f"Analysis '{config.name}' needs its input '{name}'")
            if source.solver_id != solver_id:
                raise ValueError(
                    f"Analysis '{config.name}' takes a {solver_id} analysis as '{name}', "
                    f"not '{source.name}'"
                )
            self._visit(source.config_id, (*path, config_id))
        state = solver_cls.input_state(self._project)
        settings = {key: value for key, value in config.to_dict().items() if key != "name"}
        parts = [solver_cls.VERSION, state, json.dumps(settings, sort_keys=True, default=str)]
        parts += [self._fingerprints[config.inputs[name]] for name in sorted(declared)]
        self._fingerprints[config_id] = hashlib.sha256(json.dumps(parts).encode()).hexdigest()
        self._configs[config_id] = config
        self._declared[config_id] = declared
        self.order.append(config)


def run_chain(
    api: SolversAPI,
    config_id: str,
    *,
    on_step: Callable[[SolverConfig, str, Any], None] | None = None,
    on_progress: Callable[[SolverConfig, TaskProgress], None] | None = None,
) -> Any:
    """Run ``config_id`` after the analyses it needs that have no current result.

    ``on_step(config, outcome, detail)`` reports each step as it ends: outcome is
    ``"completed"`` with the result, ``"failed"`` with the error, ``"cancelled"``,
    or ``"skipped"`` when a step before it failed; ``on_progress(config, progress)``
    how far the running one is. Returns the task of the last step.

    @throws ValueError The analysis cannot be planned; see :class:`Chain`.
    """
    chain = Chain(api, config_id)
    to_run = chain.stale()
    planned_ids = {config.config_id for config in to_run}
    solvers: dict[str, type[Any]] = {}
    for config in to_run:
        solver_cls = api.get_solver_class(config.solver_id)
        if solver_cls is None:
            raise ValueError(f"No registered solver found for '{config.solver_id}'")
        reason = solver_cls.unmet_requirement(chain._project)
        if reason is not None:
            raise ValueError(f"Analysis '{config.name}' cannot run. {reason}")
        solvers[config.config_id] = solver_cls

    handles: dict[str, Any] = {}
    previous: Any = None
    for config in to_run:
        solver_cls = solvers[config.config_id]
        declared = chain._declared[config.config_id]
        fresh: dict[str, SolverResult] = {}
        for name in declared:
            input_id = config.inputs[name]
            if input_id not in planned_ids:
                result = chain.fresh_result(input_id)
                assert result is not None
                fresh[name] = _clone_result(result)

        def inputs(
            config: SolverConfig = config,
            declared: dict[str, str] = declared,
            fresh: dict[str, SolverResult] = fresh,
        ) -> dict[str, SolverResult]:
            taken = {
                name: _clone_result(handles[config.inputs[name]].result)
                for name in declared
                if config.inputs[name] in handles
            }
            return {**fresh, **taken}

        def report(outcome: str, config: SolverConfig = config) -> Callable[..., None]:
            def step_ended(detail: Any = None) -> None:
                if on_step is not None:
                    on_step(config, outcome, detail)

            return step_ended

        previous = api._solver_runner.run_solver(
            solver_cls(config),
            on_complete=report("completed"),
            on_error=report("failed"),
            on_cancelled=report("cancelled"),
            on_skipped=report("skipped"),
            on_progress=partial(on_progress, config) if on_progress is not None else None,
            after=previous,
            inputs=inputs if declared else None,
            fingerprint=chain.fingerprint(config.config_id),
            run_id=config_id,
        )
        handles[config.config_id] = previous
    return previous


def result_state(api: SolversAPI, config_id: str) -> str:
    """``current``, ``stale`` or ``none``: whether the latest result of the analysis
    ``config_id`` still holds."""
    project = api.project
    if project is None or not project.results_of_config(config_id):
        return "none"
    try:
        fresh = Chain(api, config_id).fresh_result(config_id)
    except ValueError:
        return "stale"
    return "current" if fresh is not None else "stale"


__all__ = ["Chain", "project_state", "result_state", "run_chain"]
