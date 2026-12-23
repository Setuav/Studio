"""Projects as values, for scripts: opened, copied, changed, analysed and saved.

    from setuav_studio import Formula, Length, Project, run_all
    from setuav_studio.analyses import LevelFlight
    from setuav_studio.components import LiftingSurface

    talon = Project.open("talon.suav")
    talon.half_span = Length(700, "mm")
    talon.main_wing.span = Formula("2 * half_span")
    talon.fin = LiftingSurface(span=300, root_chord=150, attach_to=talon.fuselage)

    variants = []
    for half_span in (600, 675, 750):
        variant = talon.copy()
        variant.half_span = half_span
        variants.append(variant)
    results = run_all(variants, LevelFlight(alpha_step=2.0))

What a script does goes through the operations, as what the user interface, the
command line and MCP do.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import warnings
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, overload

from setuav_studio.analyses import Analysis
from setuav_studio.components import NewComponent
from setuav_studio.units.measures import MEASURES, Mass, Measure

if TYPE_CHECKING:
    from setuav_studio.operations import OperationError, Session
    from setuav_studio.operations.names import FieldRef
    from setuav_studio.project import ProjectDocument
    from setuav_studio.solver.results import SolverResult, SummaryItem, TableDefinition

#: What a copy of a project leaves behind: results are of the design they ran on.
_RESULTS = ("solver_results", "outputs")
#: One thread each for the numeric libraries of the processes of :func:`run_all`,
#: which otherwise wait for each other's.
_ONE_THREAD = dict.fromkeys(
    ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"), "1"
)


@dataclass(frozen=True)
class Formula:
    """What a field or constant is set to so that it follows other values:
    ``Formula("2 * half_span")``, written as the editors show formulas."""

    text: str


class Number(float):
    """A new constant without a unit: ``project.taper = Number(0.6)``."""


class Project:
    """A project a script works on; as many are open at once as it needs.

    Its components, records and constants are its attributes, by the names formulas
    use, and the fields of a component or record that one's:
    ``project.main_wing.span = 1200``. A bare number is in the unit of its field, and a
    measure, such as ``Length(1.2, "m")``, is put in it.

    A name the project has not is added by what it is set to: a measure, a
    :class:`Number` or a :class:`Formula` makes a constant, a type of
    ``setuav_studio.components`` a component. Set to a bare number it is an error, as
    a name that is mistyped is. ``del project.fin`` removes what has the name.
    """

    session: Session

    def __init__(self, session: Session) -> None:
        object.__setattr__(self, "session", session)

    @classmethod
    def open(cls, path: str | Path) -> Project:
        """The project of the ``.suav`` file at ``path``."""
        from setuav_studio.operations import Session

        project = cls(Session.headless())
        info = project.session.run("project.open", path=str(path))
        for issue in filter(None, (*info["plugin_issues"], info["format_warning"])):
            warnings.warn(issue, stacklevel=2)
        return project

    @classmethod
    def _of(cls, path: Path, data: dict[str, Any]) -> Project:
        """A project of ``data`` with no file of its own yet, named as ``path``."""
        from setuav_studio.operations import Session
        from setuav_studio.project import ProjectDocument

        project = cls(Session.headless())
        document = ProjectDocument(path=path, data=data, modified=True, untitled=True)
        project.session.api._host.set_project(document)
        return project

    @property
    def document(self) -> ProjectDocument:
        return self.session.require_project()

    def copy(self) -> Project:
        """A project of its own with this one's design and analyses, without their
        results and the outputs. It has no file until it is saved to one."""
        return self._of(self.document.path, self._design())

    def _design(self) -> dict[str, Any]:
        data = self.document.snapshot().data
        return {key: value for key, value in data.items() if key not in _RESULTS}

    def save(self, path: str | Path | None = None) -> None:
        """Save the project to its file, or to ``path``, which becomes its file."""
        self.session.run("project.save", path=None if path is None else str(path))

    @property
    def mass(self) -> Mass:
        """The aircraft's mass."""
        return Mass(self.session.api.get_aircraft_mass_properties().mass_kg, "kg")

    def run(self, analysis: Analysis | str, *, timeout: float | None = None) -> Result:
        """Analyse the design as it is now and return the result; the project keeps
        nothing of it.

        ``analysis`` is one of ``setuav_studio.analyses``, such as
        ``LevelFlight(alpha_step=2.0)``, or the name of one the project has, run with
        its settings. It is stopped when ``timeout`` seconds pass first.

        @throws OperationError It cannot run or fails; the message says why.
        """
        trial, analysis_id = self._trial(analysis)
        return Result(trial._solve(analysis_id, timeout))

    def _trial(self, analysis: Analysis | str) -> tuple[Project, str]:
        """A copy with the analysis to run and the analysis's id in it."""
        trial = self.copy()
        session = trial.session
        session.on_progress = self.session.on_progress
        if isinstance(analysis, str):
            return trial, session.names.analysis(analysis).config_id
        analysis_id = session.run("analysis.add", solver=analysis.solver_id)["id"]
        session.run("analysis.set", analysis=f"#{analysis_id}", values=analysis.fields)
        return trial, analysis_id

    def _solve(self, analysis_id: str, timeout: float | None) -> SolverResult:
        self.session.run("analysis.run", analysis=f"#{analysis_id}", timeout=timeout)
        return self.document.results_of_config(analysis_id)[-1]

    def __getitem__(self, name: str) -> _Item:
        """The component or record ``name`` names, or ``#<id>``."""
        return _Item(self, f"#{self.session.names.item(name).id}")

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") or name == "session":
            raise AttributeError(name)
        if name in self.session.names:
            return self[name]
        constant = self._constant(name)
        if constant is None:
            raise AttributeError(self._not_named(name))
        return _measured(constant["value"], constant["quantity"])

    def __setattr__(self, name: str, value: Any) -> None:
        if hasattr(type(self), name):
            raise AttributeError(f"{name} is not set")
        constant = self._constant(name)
        there = constant is not None or name in self.session.names
        if isinstance(value, NewComponent):
            if there:
                raise AttributeError(f"The project already has {name}; delete it first")
            self._add_component(name, value)
        elif there and constant is None:
            raise AttributeError(f"{name} is not set; set one of its fields")
        elif there or isinstance(value, Measure | Number | Formula):
            self._set_constant(name, value, constant["quantity"] if constant else None)
        else:
            raise AttributeError(
                f"{self._not_named(name)} A new constant is set to a Length or another "
                "measure, a Number or a Formula."
            )

    def __delattr__(self, name: str) -> None:
        if name in self.session.names:
            item = self.session.names.item(name)
            self.session.run(f"{item.kind}.remove", **{item.kind: f"#{item.id}"})
        elif self._constant(name) is not None:
            self.session.run("parameter.remove", name=name)
        else:
            raise AttributeError(self._not_named(name))

    def _constant(self, name: str) -> dict[str, Any] | None:
        return next((p for p in self.session.api.parameters() if p["name"] == name), None)

    def _set_constant(self, name: str, value: Any, quantity: str | None) -> None:
        """Set the constant ``name``, of ``quantity``, or add it."""
        from setuav_studio.operations.errors import api_errors

        inputs: dict[str, Any] = {"value": value}
        if isinstance(value, Formula):
            inputs = {"formula": value.text}
        elif isinstance(value, Measure):
            quantity = quantity or value.quantity
            with api_errors():
                inputs = {"value": value.within(quantity, name), "quantity": quantity}
        self.session.run("parameter.set", name=name, **inputs)

    def _add_component(self, name: str, new: NewComponent) -> None:
        """Add ``new`` as ``name`` with its fields set, or nothing when one is refused."""
        label = name.replace("_", " ").title()
        target = new.attach_to
        with self.session.transaction(f"Add {label}"):
            added = self.session.run(
                "component.add",
                type=new.type_id,
                name=label,
                attach_to=None if target is None else target._name,
            )
            if added["name"] != name:
                raise AttributeError(f"A component cannot have the name {name!r}")
            component = self[name]
            for key, value in new.fields.items():
                setattr(component, key, value)

    def _not_named(self, name: str) -> str:
        """Why ``name`` names nothing in the project."""
        import difflib

        known = [item.name for item in self.session.names.items()]
        known += [p["name"] for p in self.session.api.parameters()]
        closest = difflib.get_close_matches(name, known)
        hint = f"; did you mean {' or '.join(closest)}?" if closest else "."
        return f"The project has no {name!r}{hint}"

    def __repr__(self) -> str:
        items = "".join(f"\n  {item.name}" for item in self.session.names.items())
        return f"{self.document.name}, {self.mass:.0f} g{items}"


class _Item:
    """A component or record of a :class:`Project`, with its fields as attributes.

    ``name`` is its ``#<id>``, which holds when the component is renamed. A field of
    a group, such as ``front_latch.width``, or of a table's row,
    ``sections[0].tip_chord``, is reached through the group or the row.
    """

    def __init__(self, project: Project, name: str, group: str = "") -> None:
        for key, value in (("_project", project), ("_name", name), ("_group", group)):
            object.__setattr__(self, key, value)

    def _field(self, key: str) -> FieldRef:
        return self._project.session.names.field(f"{self._name}.{self._group}{key}")

    def __getattr__(self, key: str) -> Any:
        if key.startswith("_"):
            raise AttributeError(key)
        from setuav_studio.api import TableParameterField
        from setuav_studio.operations import NOT_FOUND, OperationError

        try:
            place = self._field(key)
        except OperationError as error:
            if error.code != NOT_FOUND:
                raise
            fields = error.details.get("fields", ())
            if any(field.startswith(f"{self._group}{key}.") for field in fields):
                return _Item(self._project, self._name, f"{self._group}{key}.")
            raise AttributeError(str(error)) from None
        if isinstance(place.field, TableParameterField):
            return _Table(self._project, self._name, place.field.key)
        value = self._project.session.api.get_field(place.item.data, place.field.key)
        return _measured(value, place.field.quantity)

    def __setattr__(self, key: str, value: Any) -> None:
        from setuav_studio.operations import NOT_FOUND, OperationError

        try:
            place = self._field(key)
        except OperationError as error:
            if error.code != NOT_FOUND:
                raise
            raise AttributeError(str(error)) from None
        given = {"formula": value.text} if isinstance(value, Formula) else {"value": value}
        name = f"#{place.item.id}.{place.field.key}"
        self._project.session.run("field.set", field=name, **given)

    def __repr__(self) -> str:
        fields = [
            field
            for field in self._project.session.run("field.list", item=self._name)
            if field["key"].startswith(self._group)
        ]
        lines = [self._project.session.names.item(self._name).name]
        for field in fields:
            unit = f" {field['unit']}" if field["unit"] else ""
            formula = f"  {field['formula']}" if field["formula"] else ""
            value = field["value"]
            text = f"{len(value)} rows" if field["kind"] == "table" else repr(value)
            lines.append(f"  {field['key']} = {text}{unit}{formula}")
        return "\n".join(lines)


class _Table(Sequence[_Item]):
    """The rows of a table of a component or record, from 0, as they are now."""

    def __init__(self, project: Project, name: str, key: str) -> None:
        self._project, self._name, self._key = project, name, key

    def _rows(self) -> list[Any]:
        place = self._project.session.names.field(f"{self._name}.{self._key}")
        return self._project.session.api.get_field(place.item.data, self._key)

    def __len__(self) -> int:
        return len(self._rows())

    @overload
    def __getitem__(self, index: int) -> _Item: ...
    @overload
    def __getitem__(self, index: slice) -> list[_Item]: ...
    def __getitem__(self, index: int | slice) -> _Item | list[_Item]:
        count = len(self)
        if isinstance(index, slice):
            return [self[row] for row in range(*index.indices(count))]
        if not -count <= index < count:
            raise IndexError(f"{self._key} has {count} rows, from 0; not {index}")
        return _Item(self._project, self._name, f"{self._key}[{index % count}].")

    def __repr__(self) -> str:
        return "\n".join(map(repr, self))


def _measured(value: Any, quantity: str | None) -> Any:
    """``value`` as a script reads it: a number of a quantity as a measure, a list or
    mapping as a copy."""
    if quantity is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return deepcopy(value)
    return MEASURES[quantity].of(value)


class Result:
    """What an analysis gave: its summary's values are its attributes, those of a
    quantity as measures (``result.stall_speed.to("km/h")``).

    A run of :func:`run_all` that failed has why in :attr:`error`, which reading
    anything else of it raises.
    """

    def __init__(self, result: SolverResult | None, error: OperationError | None = None) -> None:
        self._result = result
        self.error = error

    def _get(self) -> SolverResult:
        if self._result is None:
            assert self.error is not None
            raise self.error
        return self._result

    @property
    def summary(self) -> dict[str, SummaryItem]:
        return self._get().summary

    @property
    def tables(self) -> dict[str, TableDefinition]:
        """The tables by id: rows to go through, or ``to_csv()``."""
        return self._get().tables

    @property
    def warnings(self) -> list[str]:
        """What keeps the result from being what it is taken for."""
        return self._get().warnings

    def __getattr__(self, key: str) -> Any:
        if key.startswith("_"):
            raise AttributeError(key)
        item = self.summary.get(key)
        if item is None:
            raise AttributeError(f"The result has no {key!r}; it has {', '.join(self.summary)}")
        measure = MEASURES.get(item.quantity_id or "")
        if measure is None or isinstance(item.value, bool | str):
            return item.value
        return measure(item.value, item.unit) if item.unit else measure.of(item.value)

    def __repr__(self) -> str:
        if self.error is not None:
            return f"Failed: {self.error}"
        lines = []
        for key, item in self.summary.items():
            value = getattr(self, key)
            unit = value.unit if isinstance(value, Measure) else item.unit
            shown = float(value) if isinstance(value, Measure) else value
            lines.append(f"{key} = {shown!r} {unit}".rstrip())
        return "\n".join(lines)


def run_all(
    projects: Iterable[Project],
    analysis: Analysis | str,
    *,
    timeout: float | None = None,
    workers: int | None = None,
) -> list[Result]:
    """Run ``analysis`` on the design of each of ``projects``, as :meth:`Project.run`
    does, at the same time, and return the results in their order. Each runs in a
    process of its own, ``workers`` at once: by default half as many as the computer
    has logical processors.

    One that fails does not stop the others: its result says why.
    """
    asked = []
    for project in projects:
        trial, analysis_id = project._trial(analysis)
        place = {"path": str(trial.document.path), "design": trial._design()}
        asked.append(json.dumps({**place, "analysis": analysis_id, "timeout": timeout}))
    running: set[subprocess.Popen[bytes]] = set()
    with tempfile.TemporaryDirectory(prefix="setuav-runs-") as folder:
        pool = ThreadPoolExecutor(workers or max(1, (os.cpu_count() or 2) // 2))
        try:
            results = [
                pool.submit(_run_apart, run, Path(folder) / f"{index}.json", running)
                for index, run in enumerate(asked)
            ]
            return [result.result() for result in results]
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            for process in list(running):
                process.kill()
            raise
        finally:
            pool.shutdown()


def _run_apart(asked: str, file: Path, running: set[subprocess.Popen[bytes]]) -> Result:
    """Run what is ``asked`` in a process that :func:`run_file` answers in, through
    ``file``."""
    from setuav_studio.operations import FAILED, OperationError
    from setuav_studio.plugin import module_command
    from setuav_studio.solver.results import SolverResult

    file.write_text(asked, encoding="utf-8")
    process = subprocess.Popen(
        module_command("setuav_studio.cli.job", str(file)),
        env={**os.environ, **_ONE_THREAD},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    running.add(process)
    try:
        _, errors = process.communicate()
    finally:
        running.discard(process)
    if process.returncode != 0:
        said = errors.decode(errors="replace").strip().splitlines()
        reason = said[-1] if said else f"it ended with code {process.returncode}"
        return Result(None, OperationError(FAILED, f"The analysis's process failed: {reason}"))
    given = json.loads(file.read_text(encoding="utf-8"))
    if "error" in given:
        return Result(None, OperationError(**given["error"]))
    return Result(SolverResult.from_dict(given["result"]))


def run_file(file: Path) -> None:
    """Run the analysis of the design :func:`run_all` wrote to ``file``, and write its
    result, or why it failed, there."""
    from setuav_studio.operations import OperationError

    asked = json.loads(file.read_text(encoding="utf-8"))
    project = Project._of(Path(asked["path"]), asked["design"])
    try:
        given = {"result": project._solve(asked["analysis"], asked["timeout"]).to_dict()}
    except OperationError as error:
        given = {"error": error.to_dict()}
    file.write_text(json.dumps(given), encoding="utf-8")


__all__ = ["Formula", "Number", "Project", "Result", "run_all", "run_file"]
