"""What a project has, as a script reads and sets it: its components, its records and
its analyses."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from copy import deepcopy
from functools import partial
from typing import TYPE_CHECKING, Any, overload

from setuav_studio import analyses, components, records
from setuav_studio.catalog import Entry
from setuav_studio.formula import Formula
from setuav_studio.kinds import Choice, Kinds, choices_of
from setuav_studio.units.measures import MEASURES, Condition, Source, read

from .results import Result, warn_of

if TYPE_CHECKING:
    from setuav_studio.api import ParameterField
    from setuav_studio.model.constraint import ConstraintResult
    from setuav_studio.operations.names import FieldRef
    from setuav_studio.solver import SolverConfig

    from .project import Project


def shown(value: Any, field: ParameterField, source: Source | None, project: Project) -> Any:
    """The ``value`` of ``field`` as a script reads it, which formulas name ``source``."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return read(value, field.quantity if field.quantity in MEASURES else None, source)
    if field.component_type is not None and isinstance(value, str):
        there = project.document.get_component(value) is not None
        return Item(project, f"#{value}") if there else None
    choices = choices_of(field)
    if choices is not None:
        if isinstance(value, list):
            return [choices.of(each) or each for each in value]
        return choices.of(value) or value
    return deepcopy(value)


def _written(kinds: Kinds[Any], type_id: str, key: str, project: Project) -> str:
    """How a script writes the choices of the field ``key``: ``Spar.sweep_mode``."""
    named = kinds.of(project.session.api).items()
    name = next((name for name, kind in named if kind.type_id == type_id), type_id)
    return f"{name}.{re.sub(r'\[\d+\]', '', key)}"


def kept(value: Any, field: ParameterField, written: Callable[[], str]) -> Any:
    """What ``field`` keeps of the ``value`` a script sets it to. ``written`` tells how a
    script writes the field's choices.

    @throws ValueError The field chooses between others, or takes a component.
    """
    if field.readonly:
        return value  # The project refuses any, and tells why.
    name = field.label or field.key
    if field.component_type is not None:
        if value is None or isinstance(value, Item):
            return value and value._name.removeprefix("#")
        raise ValueError(f"{name} takes a component, such as project.aileron, not {value!r}")
    if value is None and field.optional:
        return None
    choices = choices_of(field)
    if choices is None:
        if isinstance(value, Choice):
            raise ValueError(f"{name} has no choices; it does not take {value!r}")
        return value
    given: Any = value if field.field_type is list else [value]
    if not isinstance(given, (list, tuple)) or any(
        not isinstance(each, Choice) or choices.of(each.value) is None for each in given
    ):
        named = (each for each in choices if value in (each.name, each.value))
        example = next(named, next(iter(choices)))
        raise ValueError(
            f"{name} takes one of its choices ({choices!r}), written as "
            f"{written()}.{example}, not {value!r}"
        )
    found = [each.value for each in given]
    return found if field.field_type is list else found[0]


def _names_beside(keys: Sequence[str], group: str) -> list[str]:
    """The attributes of the group ``group`` of the fields ``keys``."""
    inner = (key[len(group) :].split(".")[0] for key in keys if key.startswith(group))
    return list(dict.fromkeys(inner))


class Item:
    """A component or record of a :class:`Project`, with its fields as attributes.

    ``name`` is its ``#<id>``, which holds when the component is renamed. A field of
    a group, such as ``front_latch.width``, or of a table's row,
    ``sections[0].tip_chord``, is reached through the group or the row.
    """

    def __init__(self, project: Project, name: str, group: str = "") -> None:
        for key, value in (("_project", project), ("_name", name), ("_group", group)):
            object.__setattr__(self, key, value)

    @property
    def name(self) -> str:
        """The name Studio shows it by."""
        item = self._project.session.names.item(self._name)
        return str(item.data.get("name") or item.name)

    def _place(self, key: str) -> FieldRef:
        return self._project.session.names.field(f"{self._name}.{self._group}{key}")

    def _keys(self) -> list[str]:
        """The keys of its fields, those of the row it is among them."""
        session = self._project.session
        data = session.names.item(self._name).data
        place, bracket, _ = self._group.rpartition("].")
        if not bracket:
            return [field.key for field in session.api.fields(data)]
        table, _, row = place.rpartition("[")
        return [cell.key for cell in session.api.row_fields(data, table, int(row))]

    def __getattr__(self, key: str) -> Any:
        if key.startswith("_"):
            raise AttributeError(key)
        from setuav_studio.api import TableParameterField
        from setuav_studio.operations import NOT_FOUND, OperationError

        try:
            place = self._place(key)
        except OperationError as error:
            if error.code != NOT_FOUND:
                raise
            fields = error.details.get("fields", ())
            if any(field.startswith(f"{self._group}{key}.") for field in fields):
                return Item(self._project, self._name, f"{self._group}{key}.")
            raise AttributeError(str(error)) from None
        if isinstance(place.field, TableParameterField):
            return Rows(self._project, self._name, place.field.key)
        value = self._project.session.api.get_field(place.item.data, place.field.key)
        source = Source.named(place.name, self._project)
        return shown(value, place.field, source, self._project)

    def __setattr__(self, key: str, value: Any) -> None:
        from setuav_studio.operations import NOT_FOUND, OperationError
        from setuav_studio.operations.errors import api_errors

        session = self._project.session
        if isinstance(value, Entry):
            if value.pick is not None:
                path = f"{self._group}{key}"
                session.run(value.pick, record=self._name, path=path, entry=value.id)
                return
            value = value.id
        if key == "name" and not self._group:
            if session.names.item(self._name).kind == "component":
                session.run("component.update", component=self._name, name=value)
            else:
                session.run("record.rename", record=self._name, name=value)
            return
        try:
            place = self._place(key)
        except OperationError as error:
            if error.code != NOT_FOUND:
                raise
            raise AttributeError(str(error)) from None
        field = place.field
        with api_errors():
            if isinstance(value, Formula):
                text = value.text(field.quantity, field.label or key, self._project)
                given = {"formula": text}
            else:
                kinds = components.KINDS if place.item.kind == "component" else records.KINDS
                type_id = str(place.item.data.get("type"))
                written = partial(_written, kinds, type_id, field.key, self._project)
                given = {"value": kept(value, field, written)}
        session.run("field.set", field=f"#{place.item.id}.{field.key}", **given)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Item) and other._where() == self._where()

    def __hash__(self) -> int:
        return hash(self._where())

    def _where(self) -> tuple[int, str, str]:
        return id(self._project), self._name, self._group

    def _picked(self) -> list[str]:
        """What is set to an entry of a catalog and is no field, such as ``motor``."""
        session = self._project.session
        kind = session.names.item(self._name).data.get("type")
        places = [each.sets for each in session.api.catalogs() if each.sets and not self._group]
        return [name for type_id, name in places if type_id == kind]

    def __dir__(self) -> list[str]:
        return ["name", *_names_beside(self._keys(), self._group), *self._picked()]

    def __repr__(self) -> str:
        session = self._project.session
        lines = [session.names.item(self._name).name]
        for field in session.run("field.list", item=self._name):
            if not field["key"].startswith(self._group):
                continue
            unit = f" {field['unit']}" if field["unit"] else ""
            formula = f"  {field['formula']}" if field["formula"] else ""
            value = field["value"]
            text = f"{len(value)} rows" if field["kind"] == "table" else repr(value)
            lines.append(f"  {field['key']} = {text}{unit}{formula}")
        return "\n".join(lines)


class Rows(Sequence[Item]):
    """The rows of a table of a component or record, from 0, as they are now. ``append``
    adds one and ``del`` removes it, as the table's editor does."""

    def __init__(self, project: Project, name: str, key: str) -> None:
        self._project, self._name, self._key = project, name, key

    @property
    def _table(self) -> str:
        return f"{self._name}.{self._key}"

    def append(self) -> Item:
        """Add a row at the end, with the values its editor gives a new one, and return
        it: ``project.main_wing.sections.append().span = Length.mm(200)``."""
        added = self._project.session.run("row.add", table=self._table)
        return self[added["index"]]

    def __delitem__(self, index: int) -> None:
        self._project.session.run("row.remove", table=self._table, index=self._row(index))

    def __len__(self) -> int:
        place = self._project.session.names.field(self._table)
        return len(self._project.session.api.get_field(place.item.data, self._key))

    @overload
    def __getitem__(self, index: int) -> Item: ...
    @overload
    def __getitem__(self, index: slice) -> list[Item]: ...
    def __getitem__(self, index: int | slice) -> Item | list[Item]:
        if isinstance(index, slice):
            return [self[row] for row in range(*index.indices(len(self)))]
        return Item(self._project, self._name, f"{self._key}[{self._row(index)}].")

    def _row(self, index: int) -> int:
        """The row ``index``, which counts from the end when negative."""
        count = len(self)
        if not -count <= index < count:
            raise IndexError(f"{self._key} has {count} rows, from 0; not {index}")
        return index % count

    def __repr__(self) -> str:
        return "\n".join(map(repr, self))


class ConstraintItem(Item):
    """A constraint of a :class:`Project`, and whether the design keeps it now."""

    def _checked(self) -> ConstraintResult:
        from setuav_studio.model.constraint import ConstraintChecker

        session = self._project.session
        record = session.names.item(self._name).data
        return ConstraintChecker().check_constraint(
            record, self._project.document.data, api=session.api
        )

    @property
    def passed(self) -> bool:
        """Whether it holds; one that is off does."""
        return self._checked().passed

    @property
    def message(self) -> str:
        """Why it does not hold; empty when it does."""
        return self._checked().message

    def __setattr__(self, key: str, value: Any) -> None:
        if key == "expression":
            if not isinstance(value, Condition):
                raise TypeError(
                    "A constraint takes a comparison of the project's values, such as "
                    f"project.mass < Mass.kg(2), not {value!r}"
                )
            if value.source.projects != {self._project}:
                raise ValueError("The constraint takes values of another project")
            value = value.source.text
        super().__setattr__(key, value)

    def __dir__(self) -> list[str]:
        return ["message", "passed", *super().__dir__()]


class AnalysisItem:
    """An analysis of a :class:`Project`, with its settings as attributes."""

    def __init__(self, project: Project, config_id: str) -> None:
        for key, value in (("_project", project), ("_id", config_id)):
            object.__setattr__(self, key, value)

    @property
    def _config(self) -> SolverConfig:
        return self._project.session.names.analysis(f"#{self._id}")

    @property
    def name(self) -> str:
        """The name Studio shows it by."""
        return self._config.name

    def run(self, *, timeout: float | None = None) -> Result:
        """Run it on the design as it is now and return the result, which the project
        keeps. It is stopped when ``timeout`` seconds pass first.

        @throws OperationError It cannot run or fails; the message says why.
        """
        self._project.session.run("analysis.run", analysis=f"#{self._id}", timeout=timeout)
        result = self.result
        warn_of([(self.name, result)])
        return result

    @property
    def result(self) -> Result:
        """The latest result.

        @throws OperationError It has not run.
        """
        from setuav_studio.operations import NOT_FOUND, OperationError

        results = self._project.document.results_of_config(self._id)
        if not results:
            raise OperationError(NOT_FOUND, f"{self.name} has no result; run it")
        return Result(results[-1])

    def _field(self, key: str) -> ParameterField:
        import difflib

        fields = {f.key: f for f in self._project.session.api.analysis_fields(self._config)}
        if key not in fields:
            closest = difflib.get_close_matches(key, fields)
            hint = f"did you mean {' or '.join(closest)}?" if closest else ""
            hint = hint or f"it has {', '.join(fields)}"
            raise AttributeError(f"{self.name} has no field {key!r}; {hint}")
        return fields[key]

    def __getattr__(self, key: str) -> Any:
        if key.startswith("_"):
            raise AttributeError(key)
        field = self._field(key)
        value = self._project.session.api.get_field(self._config, key)
        return shown(value, field, None, self._project)

    def __setattr__(self, key: str, value: Any) -> None:
        from setuav_studio.operations.errors import api_errors

        if key == "name":
            self._project.session.run("analysis.set", analysis=f"#{self._id}", name=value)
            return
        field = self._field(key)
        with api_errors():
            if isinstance(value, Formula):
                raise ValueError(f"{field.label or key} takes a value, not a formula")
            solver_id = self._config.solver_id
            written = partial(_written, analyses.KINDS, solver_id, key, self._project)
            values = {key: kept(value, field, written)}
        self._project.session.run("analysis.set", analysis=f"#{self._id}", values=values)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, AnalysisItem) and other._where() == self._where()

    def __hash__(self) -> int:
        return hash(self._where())

    def _where(self) -> tuple[int, str]:
        return id(self._project), self._id

    def __dir__(self) -> list[str]:
        fields = self._project.session.api.analysis_fields(self._config)
        return ["name", "result", "run", *(field.key for field in fields)]

    def __repr__(self) -> str:
        fields = self._project.session.api.analysis_fields(self._config)
        lines = [self.name]
        for field in fields:
            value = getattr(self, field.key)
            unit = "" if field.quantity in MEASURES or not field.unit else f" {field.unit}"
            text = value.name if isinstance(value, Item) else str(value)
            lines.append(f"  {field.key} = {text}{unit}")
        return "\n".join(lines)


__all__ = ["AnalysisItem", "ConstraintItem", "Item", "Rows"]
