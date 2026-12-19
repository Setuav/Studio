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

# User interface modules that still edit raw, with their number of raw edits. The list only
# shrinks: a count that drops must be lowered here, and a module that reaches none leaves it.
_RAW_EDITS_LEFT = {
    "plugins/electrical_propulsion/ui/editors/battery.py": 12,
    "plugins/electrical_propulsion/ui/editors/propulsor.py": 18,
    "plugins/geometry/ui/editors/boom.py": 2,
    "plugins/geometry/ui/editors/control_surface.py": 10,
    "plugins/geometry/ui/editors/fuselage/editor.py": 1,
    "plugins/geometry/ui/editors/fuselage/polygon_rows.py": 2,
    "plugins/geometry/ui/editors/fuselage/scale_dialog.py": 1,
    "plugins/geometry/ui/editors/fuselage/sections_section.py": 5,
    "plugins/geometry/ui/editors/lifting_surface/editor.py": 1,
    "plugins/geometry/ui/editors/lifting_surface/planform_section.py": 3,
    "plugins/geometry/ui/editors/lifting_surface/sections_section.py": 2,
    "plugins/geometry/ui/editors/pod.py": 6,
    "plugins/geometry/ui/editors/root_fairing.py": 4,
    "plugins/geometry/ui/editors/tip_cap.py": 2,
    "setuav_studio/ui/editor/analysis_plot.py": 1,
    "setuav_studio/ui/editor/component.py": 5,
    "setuav_studio/ui/editor/constraint.py": 5,
    "setuav_studio/ui/editor/envelope.py": 1,
    "setuav_studio/ui/editor/mass.py": 2,
    "setuav_studio/ui/editor/solver_config.py": 1,
    "setuav_studio/ui/editor/transform.py": 2,
    "setuav_studio/ui/panels/project_explorer/dialog_actions.py": 4,
    "setuav_studio/ui/panels/project_explorer/operations.py": 3,
}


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


def test_user_interface_edits_project_data_only_through_the_api() -> None:
    raw_edits: dict[str, int] = {}
    for module, tree in _modules(_SRC):
        if "ui" not in module.split("/"):
            continue
        count = sum(1 for node in ast.walk(tree) if _is_raw_edit(node))
        if count:
            raw_edits[module] = count
    assert raw_edits == _RAW_EDITS_LEFT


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
