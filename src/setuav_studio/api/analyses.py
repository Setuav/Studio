"""The project's analyses: adding, naming, linking and removing them."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import TYPE_CHECKING

from .editing import EditingAPI
from .errors import NameTakenError

if TYPE_CHECKING:
    from setuav_studio.solver.base import SolverConfig


class AnalysesAPI(EditingAPI):
    """Adding, naming, linking and removing analyses."""

    def add_analysis(self, solver_id: str, name: str | None = None) -> SolverConfig:
        """Add an analysis of ``solver_id`` with its solver's default parameters for
        the project, as one undoable edit, make it the active one and return it.

        Its name is ``name`` or the solver's ``LABEL``, numbered when taken.

        @throws ValueError No solver ``solver_id`` is registered.
        """
        from setuav_studio.solver import SolverConfig

        project = self._project
        if project is None:
            raise RuntimeError("No project is open.")
        solver_cls = self.get_solver_class(solver_id)
        if solver_cls is None:
            raise ValueError(f"Unknown solver: {solver_id}")
        if solver_cls.KIND != "analysis":
            raise ValueError(f"{solver_id} makes outputs, not analyses; see run_output")
        config = SolverConfig(
            solver_id=solver_id,
            name=(name or "").strip() or solver_cls.LABEL or solver_id,
            parameters=solver_cls.default_parameters(project),
        )
        self.add_solver_config(config)
        return project.solver_configs[config.config_id]

    def add_solver_config(self, config: SolverConfig) -> None:
        """Add or update a SolverConfig in the current project, as one undoable
        edit, and make it the active one.

        A new config whose name another analysis already has is numbered, like
        components: "Alpha Sweep Analysis 2"; an update keeps its name.
        """
        project = self._project
        if project is None:
            return
        existing = project.solver_configs
        if config.config_id not in existing:
            taken = {other.name for other in existing.values()}
            base, suffix, name = config.name, 2, config.name
            while name in taken:
                name = f"{base} {suffix}"
                suffix += 1
            config = dataclasses.replace(config, name=name)
        if not isinstance(project.data.get("solver_configs"), dict):
            project.data["solver_configs"] = {}
        self.edit_project(
            f"Set analysis '{config.name}'", lambda: project.add_solver_config(config)
        )
        self.set_current_solver_config(config.config_id)

    def rename_analysis(self, config_id: str, name: str) -> None:
        """Name the analysis ``config_id`` ``name`` as one undoable edit.

        @throws KeyError The project has no such analysis.
        @throws ValueError The name is empty.
        @throws NameTakenError Another analysis has the name.
        """
        project = self._require_project()
        config = self._analysis(config_id)
        clean = name.strip()
        if not clean:
            raise ValueError("An analysis's name cannot be empty")
        if clean == config.name:
            return
        if any(c.name == clean for c in project.solver_configs.values()):
            raise NameTakenError(f"Another analysis is named {clean!r}")
        renamed = dataclasses.replace(config, name=clean)
        self.edit_project(f"Rename analysis to {clean}", lambda: project.add_solver_config(renamed))

    def set_analysis_inputs(self, config_id: str, inputs: Mapping[str, str | None]) -> None:
        """Make the analyses ``inputs`` names, by input name and config id, give the
        analysis ``config_id`` the results its solver takes, as one undoable edit; None
        takes an input away.

        @throws KeyError The project has no such analysis or input analysis, or the
            solver takes no such input.
        @throws ValueError An input analysis has another solver, or the inputs loop.
        """
        from setuav_studio.solver.chain import Chain

        project = self._require_project()
        config = self._analysis(config_id)
        solver_cls = self.get_solver_class(config.solver_id)
        declared = solver_cls.INPUTS if solver_cls is not None else {}
        taken = dict(config.inputs)
        for key, other in inputs.items():
            if key not in declared:
                takes = ", ".join(sorted(declared)) or "none"
                raise KeyError(f"{config.name} takes no input {key!r}; it takes {takes}")
            if other is None:
                taken.pop(key, None)
            else:
                taken[key] = self._analysis(other).config_id
        updated = dataclasses.replace(config, inputs=taken)
        with self.transaction(f"Set inputs of {config.name}"):
            self.edit_project(
                f"Set inputs of {config.name}", lambda: project.add_solver_config(updated)
            )
            if declared.keys() <= taken.keys():
                Chain(self, config_id)  # Refuses inputs of the wrong solver, or a loop.

    def remove_solver_config(self, config_id: str, description: str = "Remove analysis") -> bool:
        """Remove a SolverConfig by ID, and its results, from the current project
        as one undoable edit."""
        project = self._project
        if project is None or project.get_solver_config(config_id) is None:
            return False

        def change() -> None:
            for result in project.results_of_config(config_id):
                project.remove_solver_result(result.id)
            project.remove_solver_config(config_id)

        self.edit_project(description, change)
        if self.current_solver_config_id == config_id:
            self.set_current_solver_config(None)
        return True

    def _analysis(self, config_id: str) -> SolverConfig:
        config = self._require_project().get_solver_config(config_id)
        if config is None:
            raise KeyError(f"No analysis {config_id!r} in the project")
        return config

    def _drop_output_solver_analyses(self) -> bool:
        """Remove the analyses of solvers that make outputs, whose results then
        go: a project keeps those from when the solver was an analysis's."""
        project = self._project
        if project is None:
            return False
        stale = [
            config_id
            for config_id, config in project.solver_configs.items()
            if (cls := self.get_solver_class(config.solver_id)) is not None
            and cls.KIND != "analysis"
        ]
        for config_id in stale:
            project.remove_solver_config(config_id)
        return bool(stale)
