"""Base definitions for core solvers and configuration objects."""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from copy import deepcopy
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from setuav_studio.api.contributions import ParameterField
    from setuav_studio.project.document import ProjectDocument
    from setuav_studio.task.types import CancellationToken

    from .results import SolverResult, SummaryItem


class SolverStatus(StrEnum):
    """Execution status of a solver task."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class SolverConfig:
    """Input configuration for a solver execution.

    Holds the solver parameters required for an analysis.
    """

    solver_id: str
    name: str = "Analysis Config"
    parameters: dict[str, Any] = field(default_factory=dict)
    config_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    # The analyses whose results this one takes, by the input names its solver's
    # ``INPUTS`` declares: input name -> config id.
    inputs: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize configuration to a dictionary."""
        data = {
            "config_id": self.config_id,
            "solver_id": self.solver_id,
            "name": self.name,
            "parameters": deepcopy(self.parameters),
        }
        if self.inputs:
            data["inputs"] = dict(self.inputs)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SolverConfig:
        """Deserialize configuration from a dictionary."""
        return cls(
            config_id=str(data["config_id"]),
            solver_id=str(data["solver_id"]),
            name=str(data["name"]),
            parameters=deepcopy(data["parameters"]),
            inputs={str(k): str(v) for k, v in (data.get("inputs") or {}).items()},
        )


class AbstractSolver(ABC):
    """Abstract base class for all engineering solvers in Setuav Studio.

    Solvers receive an immutable SolverConfig and produce a SolverResult.
    ``PARAMETER_FIELDS`` declares the editable schema of ``SolverConfig.parameters``.
    """

    PARAMETER_FIELDS: ClassVar[list[ParameterField]] = []
    # What the solver's result is. An "analysis" is a study of the design: the
    # user adds it, and its latest result shows under Analyses. An "output" is
    # what the solver makes, files kept with the project: each run adds its
    # result to an output, see ``StudioAPI.run_output``.
    KIND: ClassVar[Literal["analysis", "output"]] = "analysis"
    # The results the solver takes from other solvers: input name -> solver id.
    # An analysis's configuration names the analyses in ``inputs``; Studio runs
    # those first when their results are missing or stale. An output solver
    # takes them from its output. Either way they are in ``self.inputs``.
    INPUTS: ClassVar[dict[str, str]] = {}
    # The analysis type as the user reads it, e.g. "Flight Performance".
    LABEL: ClassVar[str] = ""
    # Summary keys by the group the results summary shows them under, in order.
    SUMMARY_GROUPS: ClassVar[dict[str, tuple[str, ...]]] = {}

    @classmethod
    def grouped_summary(cls, items: Iterable[SummaryItem]) -> dict[str, SummaryItem]:
        """``items`` by key, each in its ``SUMMARY_GROUPS`` group and in that order.

        An item no group names keeps its own group and comes after them.
        """
        group_of = {key: group for group, keys in cls.SUMMARY_GROUPS.items() for key in keys}
        order = list(cls.SUMMARY_GROUPS)
        grouped = [
            replace(item, group=group_of[item.key]) if item.key in group_of else item
            for item in items
        ]
        grouped.sort(
            key=lambda item: order.index(item.group) if item.group in order else len(order)
        )
        return {item.key: item for item in grouped}

    @classmethod
    def default_parameters(cls, project: ProjectDocument | None = None) -> dict[str, Any]:
        """Return the default value of every declared parameter.

        Given ``project``, a field that names a component of a ``component_type``
        and has no default names the project's first one.
        """
        components = project.data.get("components") or () if project is not None else ()
        values: dict[str, Any] = {}
        for spec in cls.PARAMETER_FIELDS:
            value = deepcopy(spec.default)
            if spec.component_type and not value:
                value = next(
                    (
                        str(c["id"])
                        for c in components
                        if isinstance(c, dict) and c.get("type") == spec.component_type
                    ),
                    value,
                )
            values[spec.key] = value
        return values

    @classmethod
    def input_state(cls, project: ProjectDocument) -> str:
        """What of ``project`` the solver reads, as text: its result is stale once
        this changes. By default the whole project but its analyses; a solver
        that reads less gives just that, so other changes keep its result."""
        from .chain import project_state

        return project_state(project)

    @classmethod
    def result_usable(cls, result: SolverResult) -> bool:
        """Whether ``result`` can still be used, as a later step's input: a solver
        whose result points at files says False once they are gone."""
        return True

    @classmethod
    def save_artifact(
        cls, result: SolverResult, artifact: str, source: Path, destination: Path
    ) -> None:
        """Copy ``source``, the file or folder of the output result's ``artifact``,
        to ``destination``, replacing what is there. A solver that saves a file
        otherwise, STLs in a folder per material for example, overrides it."""
        import shutil

        if source.is_dir():
            if destination.is_dir():
                shutil.rmtree(destination)
            shutil.copytree(source, destination)
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)

    @classmethod
    def unmet_requirement(cls, project: ProjectDocument) -> str | None:
        """What the design lacks for this analysis, as a sentence, or None when it can run.

        While a reason is returned, the analysis cannot be added or started.
        """
        return None

    def check_parameter_ranges(self) -> None:
        """Raise ValueError for a numeric parameter outside its declared range."""
        for spec in self.PARAMETER_FIELDS:
            value = self.config.parameters.get(spec.key, spec.default)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            error = spec.range_error(value)
            if error is not None:
                raise ValueError(f"{error}.")

    def __init__(self, config: SolverConfig, project: Any | None = None) -> None:
        self.config = config
        self.project = project
        self.status = SolverStatus.QUEUED
        self.progress: float = 0.0
        self.error_message: str | None = None
        self._cancel_requested: bool = False
        self.token: CancellationToken | None = None
        # The results of the solvers named in INPUTS.
        self.inputs: dict[str, SolverResult] = {}
        # An output solver's folder for its files: those its result's artifacts
        # name are kept with the project, the rest only while it is open.
        self.directory: Path | None = None
        # The folders of the inputs' files, by input name.
        self.input_directories: dict[str, Path] = {}

    @property
    def is_cancel_requested(self) -> bool:
        """Return whether cancellation was requested directly or via the task token."""
        return self._cancel_requested or (self.token is not None and self.token.is_cancelled)

    def cancel(self) -> None:
        """Request cancellation of the solver run."""
        self._cancel_requested = True
        if self.token is not None:
            self.token.cancel()

    @abstractmethod
    def run(self) -> SolverResult:
        """Execute the solver algorithm and return the solver result.

        Must be implemented by concrete solvers. Long-running solvers should
        periodically check self.is_cancel_requested and update self.progress.
        """
        ...
