"""Collect the texts of Studio or a plugin into Qt's ``.ts`` files and compile them.

``lupdate`` finds what the interface writes with ``tr`` and ``translate``. The core names
things without Qt, a field by its ``label``: these names are found in the code by the
classes they are given to, and a solver's by its ``LABEL``.
"""

from __future__ import annotations

import ast
import inspect
import re
import shutil
import subprocess
import sys
from collections import ChainMap
from collections.abc import Callable, Iterable, Iterator, Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from xml.etree import ElementTree

import setuav_studio
from setuav_studio.api import (
    ActionContribution,
    AttachmentAnchorContribution,
    ComponentMenuItemContribution,
    ComponentTreeNodeContribution,
    ComponentTypeContribution,
    ParameterField,
    Problem,
    ProjectTreeNodeContribution,
    RecordTypeContribution,
    SceneContribution,
    TableParameterField,
    ToolbarContribution,
    ToolbarMenuItemContribution,
    ToolContribution,
)
from setuav_studio.solver.results import (
    PlotDefinition,
    PlotSeriesDef,
    SummaryItem,
    TableColumn,
    TableDefinition,
)
from setuav_studio.task.types import CancellationToken
from setuav_studio.units.quantities import QuantityDefinition, UnitDefinition

# What the interface shows of each class the core names things with.
_SHOWN = {
    *("label", "title", "name", "group", "tooltip", "category", "options"),
    *("x_label", "y_label", "message", "source"),
}
_NAMING = (
    ActionContribution,
    AttachmentAnchorContribution,
    ComponentMenuItemContribution,
    ComponentTreeNodeContribution,
    ComponentTypeContribution,
    ParameterField,
    PlotDefinition,
    PlotSeriesDef,
    Problem,
    ProjectTreeNodeContribution,
    QuantityDefinition,
    RecordTypeContribution,
    SceneContribution,
    SummaryItem,
    TableColumn,
    TableDefinition,
    TableParameterField,
    ToolbarContribution,
    ToolbarMenuItemContribution,
    ToolContribution,
    UnitDefinition,
    CancellationToken.report_progress,
)
# The key of a field or a column, which names it in code.
_KEY = re.compile(r"[a-z0-9_-]+")
# The languages of Studio, a file each.
STUDIO_FILES = Path(setuav_studio.__file__).parent / "assets" / "translations"


class TranslationError(Exception):
    """The texts could not be collected or compiled."""


def translate_plugin(plugin: Any, language: str) -> Path:
    """Bring the plugin's ``<language>.ts`` up to its texts, in the folder its
    ``translations`` names, and compile it; its path. A name Studio translates is left to
    Studio."""
    folder = getattr(plugin, "translations", None)
    if not folder:
        raise TranslationError(
            f"{plugin.id} has no folder for its translations: name one in its class, such as "
            'translations = "translations"'
        )
    package = Path(inspect.getfile(sys.modules[plugin.__module__])).parent
    ts_file = package / folder / f"{language}.ts"
    studio = STUDIO_FILES / f"studio_{language}.ts"
    known = texts_of(studio, "Studio") if studio.is_file() else ()
    update(package, plugin.id, ts_file, language, known=known)
    compile_file(ts_file)
    return ts_file


def update(
    folder: Path, context: str, ts_file: Path, language: str, *, known: Iterable[str] = ()
) -> None:
    """Bring ``ts_file`` up to the texts in the Python files of ``folder``: new ones are
    added, changed ones marked and those gone removed; for English only those with a
    plural. The core's names go in ``context``, without those in ``known``."""
    sources = sorted(folder.rglob("*.py"))
    names = sorted(core_names(sources) - set(known))
    ts_file.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as scratch:
        listed = Path(scratch) / "names.py"
        listed.write_text(
            "".join(f"translate({context!r}, {name!r})\n" for name in names), encoding="utf-8"
        )
        arguments = Path(scratch) / "files.lst"
        arguments.write_text("\n".join(map(str, [*sources, listed])), encoding="utf-8")
        _run(
            "lupdate",
            f"@{arguments}",
            *("-locations", "none", "-no-obsolete"),
            *(("-pluralonly",) if language == "en" else ()),
            *("-source-language", "en", "-target-language", language),
            *("-ts", str(ts_file)),
        )


def compile_file(ts_file: Path, qm_file: Path | None = None) -> None:
    """Compile ``ts_file`` to the ``.qm`` file Studio reads, beside it."""
    _run("lrelease", "-silent", str(ts_file), "-qm", str(qm_file or ts_file.with_suffix(".qm")))


def unfinished(ts_file: Path) -> list[str]:
    """The texts in ``ts_file`` without a translation, or whose English has changed."""
    return [
        message.findtext("source", "")
        for message in ElementTree.parse(ts_file).iter("message")
        if (translation := message.find("translation")) is None
        or translation.get("type") == "unfinished"
    ]


def texts_of(ts_file: Path, context: str) -> set[str]:
    """The texts of ``context`` in ``ts_file``."""
    return {
        message.findtext("source", "")
        for found in ElementTree.parse(ts_file).iter("context")
        if found.findtext("name") == context
        for message in found.iter("message")
    }


def core_names(sources: Iterable[Path]) -> set[str]:
    """The names given in ``sources`` to what the interface shows, such as the ``label`` of a
    ``ParameterField``; also through a function that hands its argument on to one, or from
    a constant, and the ``LABEL`` of a solver."""
    names: set[str] = set()
    # Each call with the constants of its module, and after them those of the others.
    calls: list[tuple[ast.Call, ChainMap[str, ast.expr]]] = []
    shared: dict[str, ast.expr] = {}
    functions: dict[str, ast.FunctionDef] = {}
    for source in sources:
        constants = ChainMap({}, shared)
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                calls.append((node, constants))
            elif isinstance(node, ast.FunctionDef):
                functions[node.name] = node
            elif isinstance(node, ast.Assign | ast.AnnAssign) and node.value:
                name = node.targets[0] if isinstance(node, ast.Assign) else node.target
                if isinstance(name, ast.Name):
                    constants[name.id] = node.value
                    if name.id == "LABEL":
                        names.update(_literals(node.value, constants))
        shared |= constants.maps[0]

    naming = {kind.__name__: _parameters(kind) for kind in _NAMING}
    # A function that names by an argument names by it wherever it is called.
    while added := _functions_that_name(functions, naming):
        naming |= added
    for call, constants in calls:
        for argument in _shown_arguments(call, naming):
            names.update(_literals(argument, constants))
    return {text for text in names if re.search(r"[^\W\d_]", text) and not _KEY.fullmatch(text)}


def _parameters(kind: Callable[..., Any]) -> list[tuple[str, bool]]:
    """The arguments of ``kind`` in order, each with whether the interface shows it."""
    names = [name for name in inspect.signature(kind).parameters if name != "self"]
    return [(name, name in _SHOWN) for name in names]


def _functions_that_name(
    functions: dict[str, ast.FunctionDef], naming: dict[str, list[tuple[str, bool]]]
) -> dict[str, list[tuple[str, bool]]]:
    added = {}
    for name, function in functions.items():
        if name in naming:
            continue
        handed_on = {
            node.id
            for call in ast.walk(function)
            if isinstance(call, ast.Call)
            for argument in _shown_arguments(call, naming)
            for node in ast.walk(argument)
            if isinstance(node, ast.Name)
        }
        arguments = [a.arg for a in (*function.args.posonlyargs, *function.args.args)]
        if arguments[:1] in (["self"], ["cls"]):
            arguments = arguments[1:]
        arguments += [a.arg for a in function.args.kwonlyargs]
        if handed_on & set(arguments):
            added[name] = [(argument, argument in handed_on) for argument in arguments]
    return added


def _shown_arguments(
    call: ast.Call, naming: dict[str, list[tuple[str, bool]]]
) -> Iterator[ast.expr]:
    function = call.func
    name = function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")
    if name == "replace":  # of dataclasses, which copies what names a thing
        yield from (keyword.value for keyword in call.keywords if keyword.arg in _SHOWN)
    parameters = naming.get(name)
    if parameters is None:
        return
    for argument, (_, is_shown) in zip(call.args, parameters, strict=False):
        if is_shown:
            yield argument
    shown = {parameter for parameter, is_shown in parameters if is_shown}
    for keyword in call.keywords:
        if keyword.arg in shown:
            yield keyword.value


def _literals(argument: ast.expr, constants: Mapping[str, ast.expr]) -> Iterator[str]:
    """The texts in ``argument``: itself, either of a choice, the labels of options, or
    those of the constant it is or is taken from."""
    found: list[ast.expr] = []
    if isinstance(argument, ast.Constant):
        if isinstance(argument.value, str):
            yield argument.value
    elif isinstance(argument, ast.IfExp):
        found = [argument.body, argument.orelse]
    elif isinstance(argument, ast.BoolOp):
        found = argument.values
    elif isinstance(argument, ast.Tuple | ast.List):
        # An option is a value with its label, or a label alone.
        found = [o.elts[-1] if isinstance(o, ast.Tuple) else o for o in argument.elts]
    elif isinstance(argument, ast.Dict):
        found = argument.values
    elif isinstance(argument, ast.Subscript):
        found = [argument.value]
    elif isinstance(argument, ast.Call) and ast.unparse(argument.func) == "tuple":
        listed = constants.get(ast.unparse(argument.args[0]))
        # Of a dictionary, its keys.
        found = [k for k in listed.keys if k] if isinstance(listed, ast.Dict) else argument.args
    elif isinstance(argument, ast.Name) and argument.id.isupper() and argument.id in constants:
        found = [constants[argument.id]]
    for part in found:
        yield from _literals(part, constants)


def _run(tool: str, *arguments: str) -> None:
    program = shutil.which(f"pyside6-{tool}", path=str(Path(sys.executable).parent))
    if program is None:
        raise TranslationError(
            f"pyside6-{tool} is not beside {sys.executable}: run this with the Python the "
            "plugin is developed with"
        )
    done = subprocess.run([program, *arguments], capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise TranslationError(f"{tool} failed: {done.stderr or done.stdout}")
