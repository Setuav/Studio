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

#: The record type of a design constraint: a rule about the whole project.
CONSTRAINT_TYPE = "org.setuav.core:constraint"


def constraint_records(project_data: dict[str, Any]) -> list[dict[str, Any]]:
    """The project's constraints, its records of :data:`CONSTRAINT_TYPE`."""
    records = project_data.get("records")
    return [
        r
        for r in (records if isinstance(records, list) else ())
        if isinstance(r, dict) and r.get("type") == CONSTRAINT_TYPE
    ]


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

    @property
    def problem_severity(self) -> str | None:
        """How severe a problem the constraint is: its own severity when violated, an
        error when it cannot be evaluated, None when it holds or is disabled."""
        if self.passed or not self.enabled:
            return None
        if self.error:
            return "error"
        return self.severity if self.severity in ("error", "info") else "warning"


_CMP_SYMBOLS: dict[type[ast.cmpop], str] = {
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Eq: "==",
    ast.NotEq: "!=",
}


def _quantity_of(node: ast.AST, project_data: dict[str, Any], api: Any | None) -> str | None:
    """The quantity of the constant, component or record value ``node`` names; None for
    anything else, such as a number or a calculation."""
    if not isinstance(node, (ast.Name, ast.Attribute)):
        return None
    name, _, key = ast.unparse(node).partition(".")
    if not key:
        constant = (project_data.get("parameters") or {}).get(name)
        if constant is None and name == "total_mass":
            return "mass"
        return constant.get("quantity") if isinstance(constant, dict) else None
    if api is None:
        return None
    for item in (*(project_data.get("components") or ()), *(project_data.get("records") or ())):
        if str(item.get("id")).replace("-", "_") == name:
            fields = (f for listed in api.fields(item) for f in listed.with_cells(item))
            return next((f.quantity for f in fields if f.key == key), None)
    return None


def _fmt_number(value: Any, quantity: str | None = None) -> str:
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        fval = float(value)
        if not math.isfinite(fval):
            return str(fval)
        return get_unit_manager().format_value(fval, quantity, 3)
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


def _is_scalar_value(value: Any) -> bool:
    return isinstance(value, bool) or _is_numeric(value)


def _format_symbol_assignments(
    resolved_values: dict[str, Any],
    to_display: Callable[[str], str],
) -> str:
    parts = [
        f"{to_display(sym)} = {_fmt_number(val)}"
        for sym, val in resolved_values.items()
        if _is_scalar_value(val)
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
    op_type: type[ast.cmpop],
    lhs_val: float,
    rhs_val: float,
    quantity: str | None,
    *,
    passed: bool,
    worded: Callable[[str], str],
) -> str:
    def amount(text: str, number: float) -> str:
        return worded(text).format(amount=_fmt_number(abs(number), quantity))

    if not passed:
        if op_type in (ast.Lt, ast.LtE):
            excess = lhs_val - rhs_val
            return (
                worded("at limit")
                if math.isclose(excess, 0.0, abs_tol=1e-9)
                else amount("exceeds by {amount}", excess)
            )
        if op_type in (ast.Gt, ast.GtE):
            shortfall = rhs_val - lhs_val
            return (
                worded("at limit")
                if math.isclose(shortfall, 0.0, abs_tol=1e-9)
                else amount("short by {amount}", shortfall)
            )
        if op_type in (ast.Eq, ast.NotEq):
            return amount("diff: {amount}", lhs_val - rhs_val)
        return ""
    if op_type in (ast.Lt, ast.LtE):
        return amount("margin: {amount}", rhs_val - lhs_val)
    if op_type in (ast.Gt, ast.GtE):
        return amount("margin: {amount}", lhs_val - rhs_val)
    return ""


def _build_constraint_detail(
    expr: str,
    eval_ctx: dict[str, Any],
    evaluator: ExpressionEvaluator,
    resolved_values: dict[str, Any],
    *,
    passed: bool,
    to_display: Callable[[str], str],
    quantity_of: Callable[[ast.AST], str | None],
    worded: Callable[[str], str],
) -> str:
    """Build a concise explanation showing evaluated values and margin/excess, in the
    unit of the first compared value whose quantity is known."""
    try:
        tree = ast.parse(expr, mode="eval").body
    except SyntaxError:
        tree = None
    sides = [tree.left, *tree.comparators] if isinstance(tree, ast.Compare) else []
    quantity = next(filter(None, map(quantity_of, sides)), None)

    if isinstance(tree, ast.Compare) and len(tree.ops) == 1 and len(tree.comparators) == 1:
        op_type = type(tree.ops[0])
        op_str = _CMP_SYMBOLS.get(op_type)
        if op_str is not None:
            lhs_node = tree.left
            rhs_node = tree.comparators[0]
            lhs_ok, lhs_val = _eval_node(lhs_node, evaluator, eval_ctx)
            rhs_ok, rhs_val = _eval_node(rhs_node, evaluator, eval_ctx)
            if lhs_ok and rhs_ok and _is_scalar_value(lhs_val) and _is_scalar_value(rhs_val):
                if _is_constant_node(lhs_node) and not _is_constant_node(rhs_node):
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
                    lhs_val, rhs_val = rhs_val, lhs_val

                lhs_text = _fmt_number(lhs_val, quantity)
                rhs_text = _fmt_number(rhs_val, quantity)
                note = ""
                if _is_numeric(lhs_val) and _is_numeric(rhs_val):
                    note = _comparison_delta_note(
                        op_type,
                        float(lhs_val),
                        float(rhs_val),
                        quantity,
                        passed=passed,
                        worded=worded,
                    )
                suffix = f" ({note})" if note else ""
                if passed:
                    return f"{lhs_text} {op_str} {rhs_text}{suffix}"
                expected = worded("{value}, expected {limit}")
                return expected.format(value=lhs_text, limit=f"{op_str} {rhs_text}") + suffix

    if isinstance(tree, ast.Compare) and len(tree.ops) > 1:
        evals = [_eval_node(n, evaluator, eval_ctx) for n in sides]
        if all(ok and _is_scalar_value(v) for ok, v in evals):
            ops = [_CMP_SYMBOLS.get(type(op), "?") for op in tree.ops]
            parts = [_fmt_number(evals[0][1], quantity)]
            for op_sym, (_ok, v) in zip(ops, evals[1:], strict=True):
                parts.append(f"{op_sym} {_fmt_number(v, quantity)}")
            chain = " ".join(parts)
            return chain if passed else worded("Failed: {values}").format(values=chain)

    sym_str = _format_symbol_assignments(resolved_values, to_display)
    state = worded("Condition is true") if passed else worded("Condition is false")
    return f"{state} ({sym_str})" if sym_str else state


class ConstraintChecker:
    """Evaluates mathematical design constraints against project state."""

    def __init__(
        self,
        evaluator: ExpressionEvaluator | None = None,
        *,
        worded: Callable[[str], str] = str,
    ) -> None:
        """``worded`` gives the English words of a result as they are to be read."""
        self.evaluator = evaluator or ExpressionEvaluator()
        self._worded = worded

    def extract_context(
        self,
        project_data: dict[str, Any],
        api: Any | None = None,
    ) -> dict[str, Any]:
        """The evaluation context with resolved parameters and component values: the one
        ``api`` shares for its own project, else built for ``project_data``."""
        from setuav_studio.model.symbol import build_evaluation_context

        project = api.project if api is not None else None
        if api is not None and project is not None and project.data is project_data:
            return api.formula_scope()
        return build_evaluation_context(project_data, api=api)

    def check_constraint(
        self,
        constraint: dict[str, Any],
        project_data: dict[str, Any],
        context: dict[str, Any] | None = None,
        api: Any | None = None,
    ) -> ConstraintResult:
        """Evaluate a single constraint record against the project context."""
        cid = str(constraint.get("id") or "")
        name = str(constraint.get("name") or cid)
        rule = constraint.get("parameters")
        rule = rule if isinstance(rule, dict) else {}
        expr = str(rule.get("expression") or "").strip()
        severity = str(rule.get("severity") or "warning")
        message = str(rule.get("message") or "")
        description = str(rule.get("description") or "")
        enabled = rule.get("enabled", True)

        if not enabled:
            return ConstraintResult(
                id=cid,
                name=name,
                expression=expr,
                passed=True,
                severity=severity,
                message=self._worded("Disabled"),
                detail=self._worded("Constraint is disabled."),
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
                message=self._worded("Empty expression"),
                detail=self._worded("Enter a boolean expression to evaluate."),
                description=description,
            )

        eval_ctx = dict(
            context if context is not None else self.extract_context(project_data, api=api)
        )

        var_mappings = rule.get("variables")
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
                quantity_of=lambda node: _quantity_of(node, project_data, api),
                worded=self._worded,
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
            res_msg = self._worded("Evaluation error: {error}").format(error=err_detail)
            return ConstraintResult(
                id=cid,
                name=name,
                expression=expr,
                passed=False,
                severity=severity,
                message=f"{message} ({res_msg})" if message else res_msg,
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
        constraints = constraint_records(project_data)
        if not constraints:
            return []
        context = self.extract_context(project_data, api=api)
        return [self.check_constraint(c, project_data, context, api=api) for c in constraints]
