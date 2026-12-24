"""The types of all a script can write, as stub files that editors complete from: Studio's
and, in a folder's ``typings``, VS Code.

What a script imports is found when it runs, of the plugins and the project there are, so
an editor cannot read it from the source. The stubs say it: the component, record and
analysis types with their fields, and the names of the open project.
"""

from __future__ import annotations

import inspect
import io
import re
import tokenize
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from setuav_studio.catalog import Catalog
from setuav_studio.formula import Formula
from setuav_studio.kinds import Analysis, Choices, Kind, choices_of
from setuav_studio.units.measures import MEASURES

from .active import save
from .charts import Chart, Curve, plot
from .commands import plugin_operations
from .items import AnalysisItem, ConstraintItem
from .outputs import Output
from .project import Point, Project
from .results import Result
from .runs import run_all
from .tables import Column, Row, Table, Tables

if TYPE_CHECKING:
    from setuav_studio.api import ParameterField, StudioAPI
    from setuav_studio.solver.results import SolverResult

# A field reads as what it is of, and takes a formula and a number too.
_HEAD = """from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, Callable, Generic, TypeVar, overload

_T = TypeVar("_T")
class _Field(Generic[_T]):
    def __get__(self, item: Any, kind: Any) -> _T: ...
    def __set__(self, item: Any, value: Any) -> None: ...
class _Rows(Sequence[_T]):
    def append(self) -> _T: ...
    def __delitem__(self, index: int) -> None: ...
"""
_BASE = """
class Choice:
    name: str
    value: str
class _Unit(Generic[_T]):
    @overload
    def __get__(self, measure: None, kind: Any) -> Callable[[float], _T]: ...
    @overload
    def __get__(self, measure: object, kind: Any) -> float: ...
class Measure:
    def __add__(self, other: Any) -> Any: ...
    def __radd__(self, other: Any) -> Any: ...
    def __sub__(self, other: Any) -> Any: ...
    def __rsub__(self, other: Any) -> Any: ...
    def __mul__(self, other: Any) -> Any: ...
    def __rmul__(self, other: Any) -> Any: ...
    def __truediv__(self, other: Any) -> Any: ...
    def __rtruediv__(self, other: Any) -> Any: ...
    def __pow__(self, other: Any) -> Any: ...
    def __neg__(self) -> Any: ...
    def __abs__(self) -> Any: ...
    def __lt__(self, other: Any) -> Any: ...
    def __le__(self, other: Any) -> Any: ...
    def __gt__(self, other: Any) -> Any: ...
    def __ge__(self, other: Any) -> Any: ...
class Number(float): ...
"""
# jedi does not find a private name in another stub, so each has its own ``_Field`` and
# ``_Rows``.
_FROM_STUDIO = f"""{_HEAD}
from setuav_studio import *
from setuav_studio import Choice
"""
# What the names of a script's projects are given by, and what it adds to one.
_PROJECTS = re.compile(r"^\s*(\w+)\s*=\s*(?:Project\.\w+\(|\w+\.copy\(\))", re.MULTILINE)
_ADDED = re.compile(r"^\s*(\w+)\.(\w+)\s*=\s*(\w+)\s*[.(]", re.MULTILINE)


class _Text:
    """What a signature shows as ``text``, without quotes: jedi reads only such types."""

    def __init__(self, text: str) -> None:
        self._text = text

    def __repr__(self) -> str:
        return self._text


def _doc(text: str | None, indent: str = "    ") -> list[str]:
    if not text:
        return []
    return [f"{indent}{line}".rstrip() for line in repr(inspect.cleandoc(text)).splitlines()]


def _type(annotation: Any) -> _Text:
    """The type ``annotation`` names, as the stubs have it."""
    text = re.sub(r"\bAnalysisItem\b", "Any", str(annotation))
    return _Text(re.sub(r"\bTable\b", "_Table", text))


def _function(name: str, function: Any, gives: str | None = None, decorator: str = "") -> list[str]:
    """The stub of ``function``, which returns ``gives`` when its own annotation says less.
    What only Studio's source has is ``Any``."""
    signature = inspect.signature(function)
    given = [
        each.replace(
            default=each.empty if each.default is each.empty else _Text("..."),
            annotation=each.empty if each.annotation is each.empty else _type(each.annotation),
        )
        for each in signature.parameters.values()
    ]
    returned = signature.return_annotation if gives is None else gives
    if returned is signature.empty:
        returned = "Any"
    text = str(signature.replace(parameters=given, return_annotation=_type(returned)))
    lines = [f"def {name}{text}:", *_doc(function.__doc__), "    ..."]
    return [decorator, *lines] if decorator else lines


def _indented(lines: Iterable[str]) -> list[str]:
    return [f"    {line}" if line else line for line in lines]


def _members(kind: type, names: Iterable[str], gives: Mapping[str, str]) -> list[str]:
    """The stubs of ``names`` of the class ``kind``."""
    lines: list[str] = []
    for name in names:
        member = inspect.getattr_static(kind, name)
        if isinstance(member, property):
            lines += _function(name, member.fget, gives.get(name), "@property")
        elif isinstance(member, classmethod | staticmethod):
            decorator = f"@{type(member).__name__}"
            lines += _function(name, member.__func__, gives.get(name), decorator)
        elif inspect.isfunction(member):
            lines += _function(name, member, gives.get(name))
    return _indented(lines)


def _public(kind: type) -> list[str]:
    special = ["__len__", "__iter__"]
    if kind not in (Table, Tables, Row, Result, Output):  # A script is given these.
        special.append("__init__")
    return [name for name in vars(kind) if name in special or not name.startswith("_")]


def _class(kind: type, *, gives: Mapping[str, str] | None = None, more: Iterable[str] = ()) -> str:
    """The stub of a class of Studio's own."""
    lines = _members(kind, _public(kind), gives or {})
    return "\n".join([f"class {kind.__name__}:", *_doc(kind.__doc__), *lines, *more, "    ..."])


def _choices_class(name: str, choices: Choices) -> str:
    return "\n".join([f"class {name}(Choice):", *(f"    {each.name}: Choice" for each in choices)])


def _type_of(field: ParameterField) -> str:
    if field.quantity in MEASURES:
        return MEASURES[str(field.quantity)].__name__
    plain = {bool: "bool", int: "int", float: "float", str: "str"}
    return plain.get(field.field_type, "Any") if field.component_type is None else "Any"


def _fields(name: str, fields: Iterable[ParameterField]) -> tuple[list[str], list[str], list[str]]:
    """What the class ``name`` with ``fields`` needs: classes of its own, its attributes
    and the fields it is made with."""
    from setuav_studio.api import TableParameterField

    classes: list[str] = []
    lines: list[str] = []
    given: list[str] = []
    groups: dict[str, list[ParameterField]] = {}
    for field in fields:
        group, dot, rest = field.key.partition(".")
        if dot:
            groups.setdefault(group, []).append(replace(field, key=rest))
            continue
        own = f"_{name.lstrip('_')}_{field.key}"
        if isinstance(field, TableParameterField):
            classes += _plain_class(own, field.columns)
            kind = f"_Rows[{own}]"
        elif (choices := choices_of(field)) is not None:
            classes.append(_choices_class(own, choices))
            kind = own
            given.append(f"{field.key}: Choice = ...")
        else:
            kind = _type_of(field)
            given.append(f"{field.key}: {kind} | Formula | float = ...")
        lines += [f"    {field.key}: _Field[{kind}]", *_doc(field.label)]
    for group, inner in groups.items():
        own = f"_{name.lstrip('_')}_{group}"
        classes += _plain_class(own, inner)
        lines.append(f"    {group}: {own}")
    return classes, lines, given


def _plain_class(name: str, fields: Iterable[ParameterField]) -> list[str]:
    classes, lines, _ = _fields(name, fields)
    return [*classes, "\n".join([f"class {name}:", *(lines or ["    ..."])])]


def _kind_class(name: str, kind: type[Kind], picked: Iterable[str]) -> list[str]:
    """The stub of a type a script adds; what it reads of one in the project is that too.
    ``picked`` are set to entries of catalogs."""
    classes, lines, given = _fields(name, kind.known_fields)
    lines += [f"    {part}: Entry" for part in picked]
    given += [f"{part}: Entry = ..." for part in picked]
    own: list[str] = []
    before = ["self", "*", "name: str | None = ..."]
    if issubclass(kind, Analysis):
        own = _members(AnalysisItem, ["run", "result"], {})
    else:
        before.append("attach_to: Any = ...")
    if "rule" in inspect.signature(kind.__init__).parameters:
        before.insert(1, "rule: Any")
        own = _members(ConstraintItem, ["passed", "message"], {})
    made = f"    def __init__({', '.join([*before, *given])}) -> None: ..."
    text = [f"class {name}:", *_doc(kind.__doc__), made, "    name: str", *lines, *own]
    return [*classes, "\n".join(text)]


def _kinds_file(kinds: Mapping[str, type[Kind]], api: StudioAPI) -> str:
    picks = [each.sets for each in api.catalogs() if each.sets]
    made = [_FROM_STUDIO, "from setuav_studio import Result"]
    made.append("from setuav_studio.catalog import Entry")
    for name, kind in sorted(kinds.items()):
        picked = [part for type_id, part in picks if type_id == kind.type_id]
        made += _kind_class(name, kind, picked)
    return "\n".join([*made, ""])


def _catalog_file(api: StudioAPI) -> str:
    lines = [_FROM_STUDIO, "class Entry:", "    id: str", "    title: str"]
    for catalog in api.catalogs():
        entry = f"_{catalog.name}_entry"
        lines += [f"class {entry}(Entry):"]
        for field in catalog.fields:
            lines += [f"    {field.key}: {_type_of(field)}", *_doc(field.label)]
        lines += [
            "    ...",
            f"class _{catalog.name}:",
            f"    def search(self, text: str) -> list[{entry}]:",
            *_doc(Catalog.search.__doc__, " " * 8),
            f"    def __iter__(self) -> Iterator[{entry}]: ...",
        ]
        for name, title in catalog.entries().items() if catalog.named else ():
            lines += [f"    {name}: {entry}", *_doc(title)]
        lines.append(f"{catalog.name}: _{catalog.name}")
    return "\n".join([*lines, ""])


def _operations_file(api: StudioAPI) -> str:
    lines = [_FROM_STUDIO]
    for group, operations in plugin_operations(api).items():
        lines.append(f"class _{group}:")
        for verb, operation in operations.items():
            given = ", ".join(f"{each.key}: Any = ..." for each in operation.inputs)
            inputs = f", *, {given}" if given else ""
            lines += [
                f"    def {verb}(self, project: Project{inputs}) -> "
                f"{'Output' if operation.makes_output else 'Any'}:",
                *_doc(operation.description, " " * 8),
                "        ...",
            ]
        lines.append(f"{group}: _{group}")
    return "\n".join([*lines, ""])


def _studio_classes() -> list[str]:
    """What ``setuav_studio`` gives itself, but the project."""
    parts = [_HEAD, _BASE]
    for measure in MEASURES.values():
        name = measure.__name__
        units = [f"    {unit}: _Unit[{name}]" for unit in measure.units()]
        # Studio keeps it in one unit, which a number given without one is in.
        made = "    def __init__(self, value: float) -> None: ..."
        parts.append("\n".join([f"class {name}(Measure):", made, *units]))
    for name in ("style", "axis"):
        parts.append(_choices_class(f"_Curve_{name}", getattr(Curve, name)))
    choices = [f"    {name}: _Curve_{name}" for name in ("style", "axis")]
    attribute = "    def __getattr__(self, name: str) -> {}: ..."
    rows = "    def __getitem__(self, index: int) -> {}: ..."
    parts += [
        _class(Formula),
        _class(Point, more=[f"    {axis}: Length" for axis in Point._fields]),
        # The values of a column are of the type of those it is made of.
        _class(Column, more=[rows.format("Any"), attribute.format("list[float]")])
        .replace("class Column:", "class Column(Sequence[_T]):")
        .replace("Any", "_T"),
        _class(Row, more=[attribute.format("Any")]),
        _class(Table, more=[rows.format("Row"), attribute.format("Column")]).replace(
            "class Table:", "class _Table(Sequence[Any]):"
        ),
        _class(Tables, more=[attribute.format("_Table")]),
        _class(Curve, more=choices),
        _class(Chart),
        _class(Result, more=["    error: Exception | None", attribute.format("Any")]),
        _class(Output, more=[attribute.format("Any")]).replace(
            "class Output:", "class Output(Result):"
        ),
        *("\n".join(_function(each.__name__, each)) for each in (plot, save, run_all)),
    ]
    for measure in MEASURES.values():
        name = measure.__name__
        units = [f"    {unit}: list[float]" for unit in measure.units()]
        parts.append(
            "\n".join([f"class _{name}Column(Column[{name}]):", rows.format(name), *units])
        )
    return parts


def _table_class(name: str, columns: Mapping[str, tuple[str, str]], types: str = "") -> str:
    """The stubs of a table and its rows, by the types a column and its values have;
    ``types`` names those the script's code gives."""
    generic = f", Generic[{types}]" if types else ""
    row = f"{name}_row[{types}]" if types else f"{name}_row"
    lines = [f"class {name}_row(Row{generic}):"]
    lines += [f"    {key}: {value}" for key, (_, value) in columns.items()] or ["    ..."]
    lines.append(f"class {name}(_Table{generic}):")
    lines += [f"    {key}: {column}" for key, (column, _) in columns.items()]
    lines.append(f"    def __getitem__(self, index: int) -> {row}: ...")
    lines.append(f"    def __iter__(self) -> Iterator[{row}]: ...")
    return "\n".join(lines)


def _own_tables(tables: Iterable[Sequence[str]]) -> list[str]:
    """The stub of ``Table``, which gives a script's ``tables`` with their columns."""
    parts: list[str] = []
    making: list[str] = []
    for number, keys in enumerate(tables):
        types = [f"_{number}_{index}" for index in range(len(keys))]
        parts += [f'{each} = TypeVar("{each}")' for each in types]
        columns = {key: (f"Column[{each}]", each) for key, each in zip(keys, types, strict=True)}
        parts.append(_table_class(f"_Table_{number}", columns, ", ".join(types)))
        given = ", ".join(f"{key}: Iterable[{each}]" for key, each in zip(keys, types, strict=True))
        made = f"_Table_{number}[{', '.join(types)}]"
        making.append(f"@overload\ndef Table(title: str, /, *, {given}) -> {made}: ...")
    other = "def Table(title: str, /, **columns: Iterable[Any]) -> _Table:"
    making.append("\n".join([*(["@overload"] if making else []), other, *_doc(Table.__doc__)]))
    return [*parts, *making]


def _tables_of(text: str) -> list[tuple[str, ...]]:
    """The names of the columns of each table the script ``text`` makes, as far as it can
    be read: it may be half typed."""
    found: dict[tuple[str, ...], None] = {}
    # The columns of the tables being made, with how deep in brackets each is.
    making: list[tuple[int, list[str]]] = []
    depth = 0
    before = ["", ""]
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type in (tokenize.NL, tokenize.COMMENT):
                continue
            if token.string in ("(", "[", "{"):
                depth += 1
                if token.string == "(" and before[1] == "Table":
                    making.append((depth, []))
            elif token.string in (")", "]", "}"):
                if making and making[-1][0] == depth:
                    found[tuple(making.pop()[1])] = None
                depth -= 1
            elif token.string == "=" and making and making[-1][0] == depth:
                if before[0] in ("(", ",") and before[1] not in making[-1][1]:
                    making[-1][1].append(before[1])
            before = [before[1], token.string]
    except (tokenize.TokenError, SyntaxError):
        # What is typed is not finished; the tables before are known.
        pass
    return [keys for keys in found if keys]


def _result_classes(name: str, result: SolverResult, base: str = "Result") -> list[str]:
    """The result of the analysis ``name``, or the output of that name, which is a
    ``base``, with its values and its tables' columns."""
    parts, tables = [], []
    for key, table in result.tables.items():
        own = f"_{name}_{key.replace('-', '_')}"
        tables.append(f"    {key.replace('-', '_')}: {own}")
        columns = {
            column.key: (f"_{kind.__name__}Column", kind.__name__)
            if (kind := MEASURES.get(column.quantity_id or ""))
            else ("Column", "Any")
            for column in table.columns
            if column.key.isidentifier()
        }
        parts.append(_table_class(own, columns))
    parts.append("\n".join([f"class _{name}_tables(Tables):", *(tables or ["    ..."])]))
    values = []
    for key, item in result.summary.items():
        quantity = item.quantity_id
        kind = MEASURES[quantity].__name__ if quantity in MEASURES else type(item.value).__name__
        values += [f"    {key}: {kind if kind != 'NoneType' else 'Any'}", *_doc(item.label)]
    head = [f"class _{name}_result({base}):", f"    tables: _{name}_tables"]
    parts.append("\n".join([*head, *values]))
    return parts


class Typings:
    """The stubs for the plugins ``api`` has."""

    def __init__(self, api: StudioAPI) -> None:
        from setuav_studio import analyses, components, records

        self._api = api
        self._modules = {
            "components": components.KINDS.of(api),
            "records": records.KINDS.of(api),
            "analyses": analyses.KINDS.of(api),
        }
        self._studio = _studio_classes()
        self._files = {
            **{f"{name}.pyi": _kinds_file(kinds, api) for name, kinds in self._modules.items()},
            "catalog.pyi": _catalog_file(api),
            "operations/__init__.pyi": _operations_file(api),
        }

    def _kind(self, type_id: str) -> str:
        """The class of what is of the type ``type_id``."""
        for module, kinds in self._modules.items():
            for name, kind in kinds.items():
                if kind.type_id == type_id:
                    return f"_{module}.{name}"
        return "Any"

    def _of_project(self) -> tuple[list[str], dict[str, str]]:
        """The names of the open project with their types, and the classes these need."""
        from setuav_studio.model.symbol import slugify_identifier
        from setuav_studio.operations import Session

        api, project = self._api, self._api.project
        assert project is not None
        names = {
            item.name: self._kind(str(item.data.get("type"))) for item in Session(api).names.items()
        }
        for constant in api.parameters():
            measure = MEASURES.get(constant.get("quantity") or "")
            names[constant["name"]] = "Number" if measure is None else measure.__name__
        classes: list[str] = []
        for config in project.solver_configs.values():
            name = slugify_identifier(config.name, "analysis")
            if name in names:
                continue
            names[name] = kind = self._kind(config.solver_id)
            results = project.results_of_config(config.config_id)
            if results and kind != "Any":
                names[name] = f"_{name}"
                run = "    def run(self, *, timeout: float | None = ...) -> _{}_result: ..."
                own = [f"class _{name}({kind}):", run.format(name), f"    result: _{name}_result"]
                classes += [*_result_classes(name, results[-1]), "\n".join(own)]
        script = Project(Session(api))
        for name, output_id in script._outputs().items():
            if name not in names:
                names[name] = f"_{name}_result"
                classes += _result_classes(name, Output(script, output_id)._get(), "Output")
        return classes, names

    def added(self, text: str) -> dict[str, str]:
        """The names the script ``text`` adds to its projects, with their types."""
        projects = set(_PROJECTS.findall(text))
        types = {measure.__name__: measure.__name__ for measure in MEASURES.values()}
        types |= {"Number": "Number", "Formula": "Any"}
        for module, kinds in self._modules.items():
            types |= {name: f"_{module}.{name}" for name in kinds}
        return {
            name: types[made]
            for project, name, made in _ADDED.findall(text)
            if project in projects and made in types
        }

    def told_by(self, text: str) -> tuple[dict[str, str], list[tuple[str, ...]]]:
        """What the stubs have of the script ``text``: another has others."""
        return self.added(text), _tables_of(text)

    def files(self, text: str = "", *, project: bool) -> dict[str, str]:
        """The stubs by their paths under ``setuav_studio``: for a script of the open
        ``project``, with its names, or for one of any. Both have the names ``text`` adds
        and the tables it makes."""
        classes, names = self._of_project() if project else ([], {})
        added, tables = self.told_by(text)
        names = {**added, **names}
        gives = {
            "active": "Project",
            "copy": "Project",
            "find": "list[_T]",
            "problems": "list[Any]",
        }
        own = ["active", "open", "copy", "save", "mass", "cg", "problems"]
        find = [
            "    def find(self, kind: type[_T]) -> list[_T]:",
            *_doc(Project.find.__doc__, " " * 8),
            "        ...",
        ]
        lines = [
            "class Project:",
            *_doc(Project.__doc__),
            *_members(Project, own, gives),
            *find,
            *(
                f"    {name}: _Field[{kind}]"
                for name, kind in names.items()
                if not hasattr(Project, name)
            ),
            "    def __getattr__(self, name: str) -> Any: ...",
        ]
        modules = "from . import analyses as _analyses, components as _components"
        head = [f"{modules}, records as _records"]
        body = [*head, *self._studio, *_own_tables(tables), *classes, "\n".join(lines), ""]
        return {**self._files, "__init__.pyi": "\n".join(body)}

    @staticmethod
    def write(files: Mapping[str, str], package: Path) -> None:
        """Write the stubs into the folder ``package``, which stands for ``setuav_studio``."""
        for name, stub in files.items():
            file = package / name
            if file.exists() and file.read_text(encoding="utf-8") == stub:
                continue
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(stub, encoding="utf-8", newline="\n")


__all__ = ["Typings"]
