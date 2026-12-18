"""Running an analysis with the analyses it takes results from.

An analysis names, in its configuration's ``inputs``, the analyses whose
results it takes. Running it runs first those whose latest result is missing
or stale, each after the one before, as tasks that wait for each other; an
analysis is stale when the project, its configuration or its inputs changed
since its result was computed, which the result's fingerprint records.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from setuav_studio.task.types import TaskStatus

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.project import ProjectDocument

    from .base import SolverConfig
    from .results import SolverResult


def project_state(project: ProjectDocument) -> str:
    """A digest of the project's data, without its analyses and their results."""
    data = {
        key: value
        for key, value in project.data.items()
        if key not in ("solver_configs", "solver_results")
    }
    text = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Chain:
    """The analyses ``config_id`` takes results from, planned on the open project.

    @throws ValueError An input names no analysis of the project, one of another
        solver than declared, or the inputs loop.
    """

    def __init__(self, api: StudioAPI, config_id: str) -> None:
        self._api = api
        project = api.project
        if project is None:
            raise RuntimeError("No project is open.")
        self._project = project
        self._fingerprints: dict[str, str] = {}
        self.order: list[SolverConfig] = []
        self._visit(config_id, ())

    def fingerprint(self, config_id: str) -> str:
        """The fingerprint a result of ``config_id`` computed now has."""
        return self._fingerprints[config_id]

    def fresh_result(self, config_id: str) -> SolverResult | None:
        """The latest result of ``config_id`` if it is current, else None."""
        project = self._api.project
        results = project.results_of_config(config_id) if project is not None else []
        latest = results[-1] if results else None
        if latest is None or latest.fingerprint != self._fingerprints.get(config_id):
            return None
        solver_cls = self._api.get_solver_class(latest.config.solver_id)
        if solver_cls is not None and not solver_cls.result_usable(latest):
            return None
        return latest

    def stale(self) -> list[SolverConfig]:
        """The analyses to run, inputs first: the target, and each input without a
        current result."""
        target = self.order[-1]
        return [c for c in self.order if c is target or self.fresh_result(c.config_id) is None]

    def _visit(self, config_id: str, path: tuple[str, ...]) -> None:
        if config_id in path:
            raise ValueError("The analyses' inputs loop")
        if config_id in self._fingerprints:
            return
        config = self._api.get_solver_config(config_id)
        if config is None:
            raise ValueError(f"No analysis {config_id!r} in the project")
        solver_cls = self._api.get_solver_class(config.solver_id)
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
        state = solver_cls.input_state(self._project) if solver_cls is not None else ""
        parts = [state, json.dumps(config.to_dict(), sort_keys=True, default=str)]
        parts += [self._fingerprints[config.inputs[name]] for name in sorted(declared)]
        self._fingerprints[config_id] = hashlib.sha256("|".join(parts).encode()).hexdigest()
        self.order.append(config)


def run_chain(
    api: StudioAPI,
    config_id: str,
    *,
    on_step: Callable[[SolverConfig, str, Any], None] | None = None,
) -> Any:
    """Run ``config_id`` after the analyses it needs that have no current result.

    ``on_step(config, outcome, detail)`` reports each step as it ends: outcome is
    ``"completed"`` with the result, ``"failed"`` with the error, ``"cancelled"``,
    or ``"skipped"`` when a step before it failed. Returns the task of the last step.

    @throws ValueError The analysis cannot be planned; see :class:`Chain`.
    """
    chain = Chain(api, config_id)
    handles: dict[str, Any] = {}
    previous: Any = None
    for config in chain.stale():
        solver_cls = api.get_solver_class(config.solver_id)
        if solver_cls is None:
            raise ValueError(f"No registered solver found for '{config.solver_id}'")
        declared = dict(getattr(solver_cls, "INPUTS", {}) or {})
        fresh = {
            name: chain.fresh_result(config.inputs[name])
            for name in declared
            if config.inputs[name] not in handles
        }

        def inputs(
            config: SolverConfig = config,
            declared: dict[str, str] = declared,
            fresh: dict[str, Any] = fresh,
        ) -> dict[str, SolverResult]:
            taken = {
                name: handles[config.inputs[name]].result
                for name in declared
                if config.inputs[name] in handles
            }
            return {**fresh, **taken}

        def report(outcome: str, config: SolverConfig = config) -> Callable[..., None]:
            def step_ended(detail: Any = None) -> None:
                handle = handles.get(config.config_id)
                skipped = handle is not None and handle.status == TaskStatus.SKIPPED
                if on_step is not None:
                    on_step(config, "skipped" if skipped else outcome, detail)

            return step_ended

        previous = api._solver_runner.run_solver(
            solver_cls(config),
            on_complete=report("completed"),
            on_error=report("failed"),
            on_cancelled=report("cancelled"),
            after=previous,
            inputs=inputs if declared else None,
            fingerprint=chain.fingerprint(config.config_id),
        )
        handles[config.config_id] = previous
    return previous


__all__ = ["Chain", "project_state", "run_chain"]
