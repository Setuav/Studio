"""Expression evaluation engine for mathematical parameter relations."""

from __future__ import annotations

import ast
import io
import keyword
import math
import tokenize
from collections.abc import Callable, Mapping
from typing import Any

from asteval import Interpreter


class ExpressionEvaluationError(Exception):
    """Raised when expression evaluation fails."""


STANDARD_SYMBOLS: dict[str, Any] = {
    # Constants
    "pi": math.pi,
    "e": math.e,
    "g": 9.80665,
    # Trigonometry
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "atan2": math.atan2,
    "radians": math.radians,
    "degrees": math.degrees,
    # Powers / Logs
    "sqrt": math.sqrt,
    "exp": math.exp,
    "log": math.log,
    "log10": math.log10,
    "pow": pow,
    # Rounding / Basic math
    "abs": abs,
    "min": min,
    "max": max,
    "ceil": math.ceil,
    "floor": math.floor,
    "round": round,
}


def _get_dotted_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
        val = _get_dotted_name(node.value)
        return f"{val}[{node.slice.value}]" if val else None
    if isinstance(node, ast.Attribute):
        val = _get_dotted_name(node.value)
        if val:
            return f"{val}.{node.attr}"
    return None


def _is_standard_symbol_or_chain(name: str) -> bool:
    if name in STANDARD_SYMBOLS:
        return True
    return any(name.startswith(f"{f}.") for f in STANDARD_SYMBOLS)


class ExpressionEvaluator:
    """Evaluates mathematical expressions with variable substitution and error handling.

    Expressions start with '=' (e.g. '= sqrt(aspect_ratio * wing_area)').
    Standard math functions (sin, cos, sqrt, etc.) and constants (pi, e, g)
    are built-in.
    """

    def __init__(self) -> None:
        self._aeval = Interpreter(
            usersyms=dict(STANDARD_SYMBOLS),
            use_numpy=False,
            minimal=True,
            no_print=True,
            readonly_symbols=set(STANDARD_SYMBOLS.keys()),
        )

    @staticmethod
    def is_expression(value: Any) -> bool:
        """Check if a value represents a formula/expression starting with '='."""
        return isinstance(value, str) and value.strip().startswith("=")

    @staticmethod
    def strip_prefix(expression: str) -> str:
        """Remove leading '=' from expression string."""
        trimmed = expression.strip()
        if trimmed.startswith("="):
            return trimmed[1:].strip()
        return trimmed

    def extract_symbols(self, expression: str) -> set[str]:
        """Extract all variable identifier names and dotted attribute chains used in the
        expression, such as ``wing.span`` and ``wing.sections[0].span``.

        Standard functions and constants (such as 'sin', 'pi') are excluded.
        """
        raw_expr = self.strip_prefix(expression)
        if not raw_expr:
            return set()

        try:
            tree = ast.parse(raw_expr, mode="eval")
        except SyntaxError:
            return set()

        symbols: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                name = node.id
                if not _is_standard_symbol_or_chain(name):
                    symbols.add(name)
            elif isinstance(node, ast.Attribute):
                dotted = _get_dotted_name(node)
                if dotted and not _is_standard_symbol_or_chain(dotted):
                    symbols.add(dotted)
        return symbols

    def validate(self, expression: str) -> list[str]:
        """Validate expression syntax and return a list of error messages.

        Returns an empty list if the expression is syntactically valid.
        """
        raw_expr = self.strip_prefix(expression)
        if not raw_expr:
            return ["Expression cannot be empty."]

        try:
            ast.parse(raw_expr, mode="eval")
        except SyntaxError as exc:
            return [f"Syntax error at line {exc.lineno}, offset {exc.offset}: {exc.msg}"]

        return []

    def evaluate(self, expression: str, variables: dict[str, Any] | None = None) -> Any:
        """Evaluate an expression given a dictionary of variable values.

        Raises:
            ExpressionEvaluationError: If evaluation fails or syntax is invalid.
        """
        raw_expr = self.strip_prefix(expression)
        if not raw_expr:
            raise ExpressionEvaluationError("Expression is empty.")

        errors = self.validate(raw_expr)
        if errors:
            raise ExpressionEvaluationError("; ".join(errors))

        # Clear interpreter error state and set context variables
        self._aeval.error = []
        user_vars = variables or {}
        saved_vars: dict[str, Any] = {}
        added_vars: list[str] = []
        for var_name, var_val in user_vars.items():
            if var_name in self._aeval.symtable:
                saved_vars[var_name] = self._aeval.symtable[var_name]
            else:
                added_vars.append(var_name)
            self._aeval.symtable[var_name] = var_val

        try:
            result = self._aeval(raw_expr)
            if self._aeval.error:
                err_msgs = [str(err.msg) for err in self._aeval.error]
                raise ExpressionEvaluationError("; ".join(err_msgs))
            return result
        except Exception as exc:
            if isinstance(exc, ExpressionEvaluationError):
                raise
            raise ExpressionEvaluationError(f"Failed to evaluate '{raw_expr}': {exc}") from exc
        finally:
            # Restore overwritten built-in symbols and remove temporary user variables
            for var_name in added_vars:
                self._aeval.symtable.pop(var_name, None)
            self._aeval.symtable.update(saved_vars)


def walk_expressions(  # noqa: C901
    obj: Any,
    callback: Callable[[str, str], str | None],
    path: str = "",
) -> int:
    """Recursively traverse a project dictionary and visit every expression string.

    Args:
        obj: Dictionary, list, or primitive to traverse.
        callback: Function receiving (expression_str, human_readable_location).
                  Should return the new expression string if modified, or None if unchanged.
        path: Dot-notated path for display / debugging.

    Returns:
        Total number of expressions modified by callback.
    """
    count = 0
    if isinstance(obj, dict):
        # 1. '_expressions' sub-dictionary
        if "_expressions" in obj and isinstance(obj["_expressions"], dict):
            for prop in list(obj["_expressions"]):
                expr = get_expression(obj, prop)
                if expr is not None and ExpressionEvaluator.is_expression(expr):
                    loc = f"{path} -> {prop}" if path else prop
                    res = callback(expr, loc)
                    if res is not None and res != expr:
                        set_expression(obj, prop, res)
                        count += 1

        # 2. Iterate through dictionary items
        for k, v in list(obj.items()):
            if k == "_expressions":
                continue
            item_path = f"{path} -> {k}" if path else k
            if ExpressionEvaluator.is_expression(v):
                res = callback(v, item_path)
                if res is not None and res != v:
                    obj[k] = res
                    count += 1
            elif isinstance(v, (dict, list)):
                sub_path = item_path
                if isinstance(v, dict) and ("name" in v or "id" in v):
                    name_tag = v.get("name") or v.get("id")
                    sub_path = f"{path} -> {name_tag}" if path else str(name_tag)
                count += walk_expressions(v, callback, sub_path)

    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            sub_path = f"{path}[{idx}]"
            if isinstance(item, dict) and ("name" in item or "id" in item):
                name_tag = item.get("name") or item.get("id")
                sub_path = f"{path} -> {name_tag}" if path else str(name_tag)
            if isinstance(item, (dict, list)):
                count += walk_expressions(item, callback, sub_path)

    return count


def rewrite_root_identifiers(expression: str, mapping: Mapping[str, str]) -> str:
    """Replace root identifier tokens in an expression according to ``mapping``.

    Uses Python's tokenizer so attribute names after ``.`` (e.g. ``other.foo``)
    and string literals are never modified, while preserving whitespace and any
    leading ``=`` prefix.
    """
    if not expression or not mapping:
        return expression

    stripped = expression.lstrip()
    leading_ws = expression[: len(expression) - len(stripped)]
    if stripped.startswith("="):
        prefix = leading_ws + "="
        body = stripped[1:]
    else:
        prefix = leading_ws
        body = stripped

    if not body:
        return expression

    lines = body.splitlines(keepends=True)
    line_offsets: list[int] = []
    offset = 0
    for line in lines:
        line_offsets.append(offset)
        offset += len(line)

    replacements: list[tuple[int, int, str]] = []
    prev_sig_type: int | None = None
    prev_sig_str: str = ""
    ignored_types = {
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.COMMENT,
        tokenize.ENCODING,
        tokenize.ENDMARKER,
    }

    try:
        for tok in tokenize.generate_tokens(io.StringIO(body).readline):
            tok_type, tok_str, start, end, _ = tok
            if tok_type in ignored_types:
                continue
            if (
                tok_type == tokenize.NAME
                and not keyword.iskeyword(tok_str)
                and not (prev_sig_type == tokenize.OP and prev_sig_str == ".")
                and tok_str in mapping
            ):
                target = mapping[tok_str]
                if target != tok_str:
                    start_idx = line_offsets[start[0] - 1] + start[1]
                    end_idx = line_offsets[end[0] - 1] + end[1]
                    replacements.append((start_idx, end_idx, target))
            prev_sig_type = tok_type
            prev_sig_str = tok_str
    except (tokenize.TokenError, IndentationError):
        pass

    if not replacements:
        return expression

    out: list[str] = []
    cursor = 0
    for start_idx, end_idx, target in replacements:
        out.append(body[cursor:start_idx])
        out.append(target)
        cursor = end_idx
    out.append(body[cursor:])
    return prefix + "".join(out)


def rewrite_project_formulas(
    project_data: dict[str, Any],
    rewrite: Callable[[str, frozenset[str]], str],
) -> int:
    """Rewrite every formula of the project and the rules of its constraints; return how
    many changed. ``rewrite(formula, own_names)`` gives the new text; ``own_names`` are
    a constraint's own variables, which hide the project's names in its rule."""

    def _rewrite(expr: str, _loc: str) -> str | None:
        updated = rewrite(expr, frozenset())
        return updated if updated != expr else None

    count = walk_expressions(project_data, _rewrite)

    from setuav_studio.model.constraint import constraint_records

    for constraint in constraint_records(project_data):
        rule = constraint.get("parameters")
        expr = rule.get("expression") if isinstance(rule, dict) else None
        if not isinstance(rule, dict) or not isinstance(expr, str) or not expr.strip():
            continue
        local_vars = rule.get("variables")
        updated = rewrite(expr, frozenset(local_vars if isinstance(local_vars, dict) else ()))
        if updated != expr:
            rule["expression"] = updated
            count += 1

    return count


def rewrite_project_expression_identifiers(
    project_data: dict[str, Any],
    mapping: Mapping[str, str],
) -> int:
    """Rewrite root identifier references across project formulas and constraints."""
    active_map = {k: v for k, v in mapping.items() if k and v and k != v}
    if not isinstance(project_data, dict) or not active_map:
        return 0
    return rewrite_project_formulas(
        project_data,
        lambda expr, own: rewrite_root_identifiers(
            expr, {k: v for k, v in active_map.items() if k not in own}
        ),
    )


def find_symbol_usages_in_project(  # noqa: C901
    project_data: dict[str, Any],
    symbol: str,
) -> list[tuple[str, str]]:
    """Scan the project for all expressions that reference the given parameter or component symbol.

    Returns:
        List of tuples: (human_readable_location, expression_string)
    """
    if not isinstance(project_data, dict) or not symbol.strip():
        return []

    evaluator = ExpressionEvaluator()
    raw_sym = symbol.strip()
    clean_sym = raw_sym.replace("-", "_")

    component_ids: set[str] = set()
    known_roots: set[str] = set()
    raw_params = project_data.get("parameters")
    if isinstance(raw_params, dict):
        for key in raw_params:
            k = str(key)
            known_roots.add(k)
            known_roots.add(k.replace("-", "_"))
    raw_components = project_data.get("components")
    if isinstance(raw_components, list):
        for comp in raw_components:
            if isinstance(comp, dict) and comp.get("id"):
                cid = str(comp["id"])
                clean_cid = cid.replace("-", "_")
                component_ids.add(cid)
                component_ids.add(clean_cid)
                known_roots.add(cid)
                known_roots.add(clean_cid)
    is_component = raw_sym in component_ids or clean_sym in component_ids

    def _references_symbol(expr: str) -> bool:
        for s in evaluator.extract_symbols(expr):
            root = s.split(".", 1)[0]
            if root in (clean_sym, raw_sym):
                return True
            if is_component and root.startswith(f"{clean_sym}_") and root not in known_roots:
                return True
        return False

    usages: list[tuple[str, str]] = []

    def _inspect(expr: str, loc: str) -> str | None:
        if _references_symbol(expr):
            usages.append((loc, expr))
        return None

    walk_expressions(project_data, _inspect)

    from setuav_studio.model.constraint import constraint_records

    for constraint in constraint_records(project_data):
        rule = constraint.get("parameters")
        expr = rule.get("expression") if isinstance(rule, dict) else None
        if not isinstance(rule, dict) or not isinstance(expr, str) or not expr.strip():
            continue
        if ExpressionEvaluator.is_expression(expr):
            continue
        local_vars = rule.get("variables")
        if isinstance(local_vars, dict) and (raw_sym in local_vars or clean_sym in local_vars):
            continue
        if _references_symbol(expr):
            name_tag = constraint.get("name") or constraint.get("id") or "constraint"
            usages.append((f"constraints -> {name_tag} -> expression", expr))

    return usages


def evaluate_numeric_input(
    value: Any,
    scope: dict[str, Any] | None = None,
) -> tuple[float, str | None]:
    """Evaluate a numeric literal or '=...' formula without mutating model state.

    Returns ``(numeric_value, stored_expression_or_none)``.
    Raises ``ExpressionEvaluationError`` or ``ValueError`` when invalid.
    """
    if isinstance(value, bool):
        raise ValueError("Boolean value is not numeric")
    if isinstance(value, (int, float)):
        num = float(value)
        if not math.isfinite(num):
            raise ValueError("Numeric value must be finite")
        return num, None

    val_str = str(value).strip() if value is not None else ""
    if not val_str:
        raise ValueError("Value cannot be empty")

    if ExpressionEvaluator.is_expression(val_str):
        res = ExpressionEvaluator().evaluate(val_str, scope or {})
        if isinstance(res, bool) or not isinstance(res, (int, float)):
            raise ExpressionEvaluationError(f"Expression '{val_str}' did not evaluate to a number")
        num = float(res)
        if not math.isfinite(num):
            raise ExpressionEvaluationError(
                f"Expression '{val_str}' evaluated to a non-finite number"
            )
        return num, val_str

    num = float(val_str)
    if not math.isfinite(num):
        raise ValueError("Numeric value must be finite")
    return num, None


def normalize_equation_input(text: str) -> str:
    """Normalize input from an equation editor dialog.

    Finite numeric literals (including scientific notation like '1e-3') remain numeric
    strings; non-numeric formula text is prefixed with '=' if not already prefixed.
    """
    clean = text.strip()
    if not clean or ExpressionEvaluator.is_expression(clean):
        return clean
    try:
        num = float(clean)
    except ValueError:
        return f"={clean}"
    return clean if math.isfinite(num) else f"={clean}"


def get_expression(node: Any, key: str) -> str | None:
    """Return the stored expression string for key on node, or None if unset."""
    if not isinstance(node, dict):
        return None
    exprs = node.get("_expressions")
    if not isinstance(exprs, dict):
        return None
    expr = exprs.get(key)
    if isinstance(expr, str) and expr.strip():
        return expr
    return None


def set_expression(node: Any, key: str, expr: str | None) -> None:
    """Store or clear an expression string for key under node['_expressions']."""
    if not isinstance(node, dict):
        return
    clean = expr.strip() if isinstance(expr, str) else ""
    if clean:
        if not clean.startswith("="):
            clean = f"={clean}"
        exprs = node.get("_expressions")
        if not isinstance(exprs, dict):
            exprs = {}
            node["_expressions"] = exprs
        exprs[key] = clean
        return

    exprs = node.get("_expressions")
    if isinstance(exprs, dict):
        exprs.pop(key, None)
        if not exprs:
            node.pop("_expressions", None)
