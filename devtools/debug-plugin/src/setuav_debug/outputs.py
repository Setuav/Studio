"""Outputs: files a plugin makes and Studio keeps with the project.

Two steps, the second made from the first one's files, and a step that always fails.
"""

from __future__ import annotations

import csv
import time
from typing import TYPE_CHECKING, Any, ClassVar

from setuav_studio.api import OperationContribution, ParameterField
from setuav_studio.solver.base import AbstractSolver
from setuav_studio.solver.results import SolverResult, SummaryItem, TableColumn, TableDefinition

from .probe import probe_steps

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from setuav_studio.api import StudioAPI
    from setuav_studio.operations import Session

FILES = "debug.sample_files"
REPORT = "debug.sample_report"
FAILURE = "debug.sample_failure"
OUTPUT_NAME = "Sample Output"
_LIST = "components.csv"


class _SampleSolver(AbstractSolver):
    KIND = "output"

    def _work(self, doing: str) -> None:
        """Take as many steps as the settings say, reporting each."""
        steps = probe_steps()
        for step in range(1, steps + 1):
            if self.token is not None:
                self.token.check_cancelled()
                self.token.report_progress(step, steps, f"{doing}, step {step} of {steps}")
            time.sleep(0.05)

    def _folder(self) -> Path:
        assert self.directory is not None, "Studio gives an output solver its folder"
        return self.directory


class SampleFilesSolver(_SampleSolver):
    """A list of the project's components, and a folder with a text file for each."""

    LABEL = "Sample Files"

    def run(self) -> SolverResult:
        self._work("Writing the files")
        assert self.project is not None
        components = [
            (str(c.get("name") or c["id"]), float(c.get("mass") or 0.0))
            for c in self.project.data.get("components", [])
        ]
        folder = self._folder()
        with (folder / _LIST).open("w", encoding="utf-8", newline="") as file:
            csv.writer(file).writerows([("name", "mass"), *components])
        (folder / "notes").mkdir()
        for number, (name, mass) in enumerate(components, start=1):
            (folder / "notes" / f"{number:03}.txt").write_text(
                f"{name}: {mass:g} g\n", encoding="utf-8"
            )
        result = SolverResult(
            FILES,
            self.config,
            name=self.LABEL,
            artifacts={"Component List": _LIST, "Notes": "notes"},
            summary={
                "components": SummaryItem("components", len(components)),
            },
            tables={
                "components": TableDefinition(
                    "components",
                    title="Components",
                    columns=[
                        TableColumn("name", "Component"),
                        TableColumn("mass", "Mass", unit="g", quantity_id="mass"),
                    ],
                    data={
                        "name": [name for name, _mass in components],
                        "mass": [mass for _name, mass in components],
                    },
                )
            },
        )
        if not components:
            result.warnings.append("The project has no components, so the files are empty")
        return result


class SampleReportSolver(_SampleSolver):
    """A report on the files of the step before it."""

    LABEL = "Sample Report"
    INPUTS: ClassVar[dict[str, str]] = {"files": FILES}

    def run(self) -> SolverResult:
        started = time.perf_counter()
        self._work("Reading the files")
        with (self.input_directories["files"] / _LIST).open(encoding="utf-8", newline="") as file:
            masses = [float(row["mass"]) for row in csv.DictReader(file)]
        text = f"# Sample Report\n\n{len(masses)} components, {sum(masses):g} g\n"
        (self._folder() / "report.md").write_text(text, encoding="utf-8")
        return SolverResult(
            REPORT,
            self.config,
            name=self.LABEL,
            artifacts={"Report": "report.md"},
            summary={
                "total_mass": SummaryItem(
                    "total_mass", round(sum(masses), 3), unit="g", quantity_id="mass"
                ),
                "making_time": SummaryItem(
                    "making_time",
                    round((time.perf_counter() - started) / 60, 4),
                    unit="min",
                    quantity_id="duration",
                ),
            },
        )


class SampleFailureSolver(_SampleSolver):
    """A step that always fails, to see how Studio shows it."""

    LABEL = "Sample Failure"
    INPUTS: ClassVar[dict[str, str]] = {"files": FILES}

    def run(self) -> SolverResult:
        self._work("Failing on purpose")
        raise ValueError("this step always fails; the one before it is kept")


OUTPUT_SOLVERS: dict[str, type[AbstractSolver]] = {
    FILES: SampleFilesSolver,
    REPORT: SampleReportSolver,
    FAILURE: SampleFailureSolver,
}


def output_steps(*, fail: bool) -> Sequence[str]:
    """The steps of a sample output, or of one that ``fail``s after its files."""
    return (FILES, FAILURE if fail else REPORT)


def start_output(api: StudioAPI, *, fail: bool = False) -> None:
    """Make a sample output in the background, telling how it goes in the status bar."""

    def ended(solver_id: str, outcome: str, detail: Any) -> None:
        label = OUTPUT_SOLVERS[solver_id].LABEL
        if outcome == "failed":
            api.show_status(f"{label} failed: {detail}", "error")
        elif outcome != "skipped":
            level = "success" if outcome == "completed" else "warning"
            api.show_status(f"{label} {outcome}", level, 5000)

    if api.project is None:
        api.show_status("Open or create a project first.", "warning", 3000)
        return
    api.run_output(output_steps(fail=fail), name=OUTPUT_NAME, on_step=ended)


def _make_files(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    warnings: list[str] = []

    def ended(_solver_id: str, outcome: str, detail: Any) -> None:
        if outcome == "completed":
            warnings.extend(detail.warnings)

    output_id = session.run_output(
        output_steps(fail=inputs["fail"]), name=inputs["name"] or OUTPUT_NAME, on_step=ended
    )
    return {**session.run("output.get", output=f"#{output_id}"), "warnings": warnings}


MAKE_FILES = OperationContribution(
    "debug.make_files",
    "Make Sample Files",
    "Make an output with a list of the project's components, a text file for each and a "
    "report, and wait for it. `name` is what Studio shows it by; with `fail` its second step "
    "fails.",
    _make_files,
    inputs=(
        ParameterField(
            key="name",
            label="Name",
            field_type=str,
            default=None,
            optional=True,
            allow_formula=False,
        ),
        ParameterField(key="fail", label="Fail", field_type=bool, default=False, optional=True),
    ),
    mutates=True,
    undoable=False,
    makes_output=True,
)
