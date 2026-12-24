"""Layering rules: the user interface edits through the API, and the core knows no plugin."""

from __future__ import annotations

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"

# Raw edits of project data. The user interface goes through fields, rows and operations,
# so scripts, the CLI and MCP edit with the same rules.
_RAW_EDITS = frozenset(
    {
        "edit_project",
        "edit_component",
        "edit_component_extension",
        "edit_project_extension",
        "set_expression",
    }
)


def _modules(root: Path) -> list[tuple[str, ast.Module]]:
    return [
        (path.relative_to(_SRC).as_posix(), ast.parse(path.read_text(encoding="utf-8")))
        for path in sorted(root.rglob("*.py"))
    ]


def _is_raw_edit(node: ast.AST) -> bool:
    """A call of a raw project edit: an ``edit_*`` method, or the ``set_expression``
    function (a widget's own ``set_expression`` method is not one)."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id in _RAW_EDITS
    return isinstance(func, ast.Attribute) and func.attr in _RAW_EDITS - {"set_expression"}


def _names_extensions(node: ast.AST) -> bool:
    """Whether ``node`` is a subscript of ``"extensions"`` or of something in them."""
    while isinstance(node, ast.Subscript):
        key = node.slice
        if isinstance(key, ast.Constant) and key.value == "extensions":
            return True
        node = node.value
    return False


def _writes_extensions(node: ast.AST) -> bool:
    """Whether ``node`` writes plugin extension data directly: an assignment or
    deletion into ``[...]["extensions"]``, or ``setdefault("extensions", ...)``.
    Extensions hold what plugins derive; what the user sets is a field."""
    if isinstance(node, (ast.Assign, ast.Delete)):
        return any(_names_extensions(target) for target in node.targets)
    if isinstance(node, (ast.AugAssign, ast.AnnAssign)):
        return _names_extensions(node.target)
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "setdefault"
        and bool(node.args)
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "extensions"
    )


def test_user_interface_edits_project_data_only_through_the_api() -> None:
    raw_edits = [
        f"{module}:{getattr(node, 'lineno', 0)}"
        for module, tree in _modules(_SRC)
        if "ui" in module.split("/")
        for node in ast.walk(tree)
        if _is_raw_edit(node) or _writes_extensions(node)
    ]
    assert raw_edits == []


# The widgets that evaluate a formula, which the project keeps with component ids.
_FORMULA_WIDGETS = frozenset(
    {
        "setuav_studio/ui/dialog/expression_dialog.py",
        "setuav_studio/ui/widget/spinbox.py",
        "setuav_studio/ui/widget/table.py",
    }
)


def test_editors_take_and_give_formulas_as_they_show_them() -> None:
    """Editors get formulas from the API with formula symbols and give them back so;
    only the formula widgets map the symbols to component ids, to evaluate."""
    mapping = [
        f"{module}:{node.lineno}"
        for module, tree in _modules(_SRC)
        if "ui" in module.split("/") and module not in _FORMULA_WIDGETS
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and node.id == "build_component_symbol_map"
    ]
    assert mapping == []


def test_core_imports_no_plugin() -> None:
    imports: list[str] = []
    for module, tree in _modules(_SRC / "setuav_studio"):
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            imports += [
                f"{module}: {name}" for name in names if name.partition(".")[0] == "plugins"
            ]
    assert imports == []
