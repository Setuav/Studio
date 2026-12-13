"""Constraint evaluation engine for project design rules and limits."""

from __future__ import annotations

import ast
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from setuav_studio.model.expression import ExpressionEvaluationError, ExpressionEvaluator
from setuav_studio.units import get_unit_manager


def parse_path_segments(path: str) -> list[str | int]:
    """Parse a dot/bracket notation path into list of key/index segments."""
    tokens = re.findall(r"[^.\[\]]+|\[\d+\]", path)
    segments: list[str | int] = []
    for token in tokens:
        if token.startswith("[") and token.endswith("]"):
            segments.append(int(token[1:-1]))
        else:
            segments.append(token)
    return segments


def _mapped_number(project_data: dict[str, Any], name: str, path: str) -> float:
    """The number a constraint variable maps to at ``path`` in the project data."""
    try:
        value = get_by_path(project_data, path)
    except (KeyError, IndexError) as exc:
        raise ExpressionEvaluationError(f"Variable '{name}': {exc}") from exc
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ExpressionEvaluationError(f"Variable '{name}': '{path}' is not a number")
    return float(value)


def get_by_path(target: Any, path: str) -> Any:
    """Retrieve value from nested dict/list using dot/bracket path."""
    segments = parse_path_segments(path)
    curr = target
    for seg in segments:
        if isinstance(seg, int):
            if not isinstance(curr, (list, tuple)) or seg >= len(curr):
                raise IndexError(f"Index {seg} out of bounds in path '{path}'")
            curr = curr[seg]
        else:
            if not isinstance(curr, dict) or seg not in curr:
                raise KeyError(f"Key '{seg}' not found in path '{path}'")
            curr = curr[seg]
    return curr


@dataclass
class ConstraintResult:
    """Outcome of evaluating a single constraint rule."""

    id: str
    name: str
    expression: str
    passed: bool
    severity: str = "warning"  # "warning" | "error" | "info"
    message: str = ""
    detail: str = ""
    description: str = ""
    enabled: bool = True
    error: str | None = None
    resolved_values: dict[str, Any] = field(default_factory=dict)


_CMP_SYMBOLS: dict[type[ast.cmpop], str] = {
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Eq: "==",
    ast.NotEq: "!=",
}


def _fmt_number(value: Any) -> str:
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        fval = float(value)
        if not math.isfinite(fval):
            return str(fval)
        return get_unit_manager().format_number(fval, None, 3)
    return str(value)


def _is_numeric(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _is_constant_node(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return True
    return isinstance(node, ast.UnaryOp) and isinstance(node.operand, ast.Constant)


def _is_simple_ref(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return True
    return isinstance(node, ast.Attribute) and _is_simple_ref(node.value)


def _format_symbol_assignments(
    resolved_values: dict[str, Any],
    to_display: Callable[[str], str],
    *,
    exclude: set[str] | None = None,
) -> str:
    skip = exclude or set()
    parts = [
        f"{to_display(sym)} = {_fmt_number(val)}"
        for sym, val in resolved_values.items()
        if sym not in skip
    ]
    return ", ".join(parts)


def _eval_node(
    node: ast.AST,
    evaluator: ExpressionEvaluator,
    eval_ctx: dict[str, Any],
) -> tuple[bool, Any]:
    try:
        return True, evaluator.evaluate(ast.unparse(node), eval_ctx)
    except ExpressionEvaluationError:
        return False, None


def _comparison_delta_note(
    op_type: type[ast.cmpop], lhs_val: float, rhs_val: float, *, passed: bool
) -> str:
    if not passed:
        if op_type in (ast.Lt, ast.LtE):
            excess = lhs_val - rhs_val
            return (
                "at limit"
                if math.isclose(excess, 0.0, abs_tol=1e-9)
                else f"exceeds by {_fmt_number(abs(excess))}"
            )
        if op_type in (ast.Gt, ast.GtE):
            shortfall = rhs_val - lhs_val
            return (
                "at limit"
                if math.isclose(shortfall, 0.0, abs_tol=1e-9)
                else f"short by {_fmt_number(abs(shortfall))}"
            )
        if op_type in (ast.Eq, ast.NotEq):
            return f"diff: {_fmt_number(abs(lhs_val - rhs_val))}"
        return ""
    if op_type in (ast.Lt, ast.LtE):
        return f"margin: {_fmt_number(abs(rhs_val - lhs_val))}"
    if op_type in (ast.Gt, ast.GtE):
        return f"margin: {_fmt_number(abs(lhs_val - rhs_val))}"
    return ""


def _build_constraint_detail(
    expr: str,
    eval_ctx: dict[str, Any],
    evaluator: ExpressionEvaluator,
    resolved_values: dict[str, Any],
    *,
    passed: bool,
    to_display: Callable[[str], str],
) -> str:
    """Build a human-readable explanation showing current evaluated values and margin/excess."""
    verb = "satisfies" if passed else "expected"
    try:
        tree = ast.parse(expr, mode="eval").body
    except SyntaxError:
        tree = None

    if isinstance(tree, ast.Compare) and len(tree.ops) == 1 and len(tree.comparators) == 1:
        op_type = type(tree.ops[0])
        op_str = _CMP_SYMBOLS.get(op_type)
        if op_str is not None:
            lhs_node = tree.left
            rhs_node = tree.comparators[0]
            lhs_ok, lhs_val = _eval_node(lhs_node, evaluator, eval_ctx)
            rhs_ok, rhs_val = _eval_node(rhs_node, evaluator, eval_ctx)
            if lhs_ok and rhs_ok:
                lhs_src = to_display(ast.unparse(lhs_node))
                rhs_src = to_display(ast.unparse(rhs_node))
                if _is_constant_node(lhs_node) and not _is_constant_node(rhs_node):
                    # Flip e.g. `1000 > total_mass` into `total_mass = 1245.3, expected < 1000`
                    flip = {
                        ast.Lt: ast.Gt,
                        ast.LtE: ast.GtE,
                        ast.Gt: ast.Lt,
                        ast.GtE: ast.LtE,
                        ast.Eq: ast.Eq,
                        ast.NotEq: ast.NotEq,
                    }
                    op_type = flip[op_type]
                    op_str = _CMP_SYMBOLS[op_type]
                    lhs_node, rhs_node = rhs_node, lhs_node
                    lhs_val, rhs_val = rhs_val, lhs_val
                    lhs_src, rhs_src = rhs_src, lhs_src

                lhs_desc = f"{lhs_src} = {_fmt_number(lhs_val)}"
                if not _is_simple_ref(lhs_node):
                    lhs_syms = evaluator.extract_symbols(ast.unparse(lhs_node))
                    sym_str = ", ".join(
                        f"{to_display(s)} = {_fmt_number(eval_ctx[s])}"
                        for s in lhs_syms
                        if s in eval_ctx
                    )
                    if sym_str:
                        lhs_desc = f"{lhs_desc} ({sym_str})"

                rhs_desc = (
                    _fmt_number(rhs_val)
                    if _is_constant_node(rhs_node)
                    else f"{rhs_src} ({_fmt_number(rhs_val)})"
                )
                note = ""
                if _is_numeric(lhs_val) and _is_numeric(rhs_val):
                    note = _comparison_delta_note(
                        op_type, float(lhs_val), float(rhs_val), passed=passed
                    )
                suffix = f" ({note})" if note else ""
                return f"{lhs_desc}, {verb} {op_str} {rhs_desc}{suffix}"

    if isinstance(tree, ast.Compare) and len(tree.ops) > 1:
        sym_str = _format_symbol_assignments(resolved_values, to_display)
        disp_expr = to_display(expr)
        if sym_str:
            return f"{sym_str}, {verb} {disp_expr}"
        return f"{'Satisfies' if passed else 'Expected'} {disp_expr}"

    sym_str = _format_symbol_assignments(resolved_values, to_display)
    state = "Condition is true" if passed else "Condition is false"
    return f"{state} ({sym_str})" if sym_str else state


class ConstraintChecker:
    """Evaluates mathematical design constraints against project state."""

    def __init__(self, evaluator: ExpressionEvaluator | None = None) -> None:
        self.evaluator = evaluator or ExpressionEvaluator()

    def extract_context(
        self,
        project_data: dict[str, Any],
        api: Any | None = None,
    ) -> dict[str, Any]:
        """Build evaluation context containing resolved parameters and component values."""
        from setuav_studio.model.symbol import build_evaluation_context

        return build_evaluation_context(project_data, api=api)

    def check_constraint(
        self,
        constraint: dict[str, Any],
        project_data: dict[str, Any],
        context: dict[str, Any] | None = None,
        api: Any | None = None,
    ) -> ConstraintResult:
        """Evaluate a single constraint against the project context."""
        cid = str(constraint.get("id") or "")
        name = str(constraint.get("name") or cid)
        expr = str(constraint.get("expression") or "").strip()
        severity = str(constraint.get("severity") or "warning")
        message = str(constraint.get("message") or "")
        description = str(constraint.get("description") or "")
        enabled = constraint.get("enabled", True)

        if not enabled:
            return ConstraintResult(
                id=cid,
                name=name,
                expression=expr,
                passed=True,
                severity=severity,
                message="Disabled",
                detail="Constraint is disabled.",
                description=description,
                enabled=False,
            )

        if not expr:
            return ConstraintResult(
                id=cid,
                name=name,
                expression=expr,
                passed=True,
                severity=severity,
                message="Empty expression",
                detail="Enter a boolean expression to evaluate.",
                description=description,
            )

        eval_ctx = dict(
            context if context is not None else self.extract_context(project_data, api=api)
        )

        var_mappings = constraint.get("variables")
        resolved_values: dict[str, Any] = {}

        def _to_display(text: str) -> str:
            from setuav_studio.model.symbol import build_component_symbol_map

            return build_component_symbol_map(project_data).to_display(text)

        # Evaluate boolean expression
        try:
            if isinstance(var_mappings, dict):
                for var_name, path in var_mappings.items():
                    eval_ctx[var_name] = _mapped_number(project_data, str(var_name), str(path))
            val = self.evaluator.evaluate(expr, eval_ctx)
            # Find symbols used in expression for reporting
            used_symbols = self.evaluator.extract_symbols(expr)
            for sym in used_symbols:
                if sym in eval_ctx:
                    resolved_values[sym] = eval_ctx[sym]

            passed = bool(val)
            detail = _build_constraint_detail(
                expr,
                eval_ctx,
                self.evaluator,
                resolved_values,
                passed=passed,
                to_display=_to_display,
            )
            if passed:
                res_msg = ""
            elif message:
                res_msg = f"{message} ({detail})" if detail else message
            else:
                res_msg = detail
            return ConstraintResult(
                id=cid,
                name=name,
                expression=expr,
                passed=passed,
                severity=severity,
                message=res_msg,
                detail=detail,
                description=description,
                enabled=True,
                resolved_values=resolved_values,
            )
        except ExpressionEvaluationError as exc:
            err_detail = str(exc)
            return ConstraintResult(
                id=cid,
                name=name,
                expression=expr,
                passed=False,
                severity=severity,
                message=message or f"Evaluation error: {err_detail}",
                detail=err_detail,
                description=description,
                enabled=True,
                error=err_detail,
                resolved_values=resolved_values,
            )

    def check_all(
        self,
        project_data: dict[str, Any],
        api: Any | None = None,
    ) -> list[ConstraintResult]:
        """Evaluate all constraints defined in project."""
        constraints = project_data.get("constraints", [])
        if not isinstance(constraints, list):
            return []

        context = self.extract_context(project_data, api=api)
        results: list[ConstraintResult] = []
        for c in constraints:
            if isinstance(c, dict):
                results.append(self.check_constraint(c, project_data, context, api=api))
        return results
