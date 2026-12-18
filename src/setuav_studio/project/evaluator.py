"""Project-wide Parametric Expression Evaluator for Setuav Studio.

Re-evaluates mathematical expressions across project components (their
transforms, parameters and extension data), project extension data and solver
configuration parameters whenever global parameters or configurations change.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from setuav_studio.model.expression import (
    ExpressionEvaluationError,
    ExpressionEvaluator,
    get_expression,
)
from setuav_studio.model.scope import build_universal_scope_with_diagnostics

if TYPE_CHECKING:
    from setuav_studio.project.document import ProjectDocument

CIRCULAR_DEPENDENCY_MESSAGE = "Circular dependency: expression value does not converge"

_MISSING = object()


def recompute_project_expressions(
    project: ProjectDocument | None, api: Any | None = None
) -> list[dict[str, str]]:
    """Re-evaluate all mathematical formulas stored in the project.

    Evaluates against the project's current parameter and component scope and
    stores the results in the value fields. Fields whose expression fails keep
    their last valid value; fields on a non-converging dependency cycle are
    restored to their value before this recompute. Both are reported as
    diagnostics, which are also stored on ``project.expression_diagnostics``.
    """
    if project is None:
        return []

    derive_fn = getattr(api, "derive_components", None) if api is not None else None
    last_derive_failures: list[str] = []

    def _run_derive(*, report_errors: bool = False) -> None:
        nonlocal last_derive_failures
        if callable(derive_fn):
            res = derive_fn(project, report_errors=report_errors)
            last_derive_failures = res if isinstance(res, list) else []

    _run_derive(report_errors=False)

    evaluator = ExpressionEvaluator()
    originals: dict[tuple[int, str], Any] = {}
    passes = 0
    while True:
        scope, parameter_diagnostics = build_universal_scope_with_diagnostics(project.data, api=api)
        current = _Pass(
            evaluator=evaluator,
            scope=scope,
            diagnostics=list(parameter_diagnostics),
            originals=originals,
        )
        current.visit_project(project.data)
        passes += 1
        # A dependency chain over N expression fields settles within N passes.
        if not current.changed or passes > current.evaluated:
            break
        _run_derive(report_errors=False)

    if current.changed:
        # A multi-step cycle can advance only a subset of its fields on any
        # single pass; keep sweeping until a pass adds no new unstable fields so
        # every field on (or driven by) the cycle is rolled back and reported.
        cyclic: dict[tuple[int, str], _Field] = {
            (id(changed.node), changed.key): changed for changed in current.changed
        }
        extra_passes = 0
        while extra_passes < current.evaluated:
            _run_derive(report_errors=False)
            scope, parameter_diagnostics = build_universal_scope_with_diagnostics(
                project.data, api=api
            )
            probe = _Pass(
                evaluator=evaluator,
                scope=scope,
                diagnostics=list(parameter_diagnostics),
                originals=originals,
            )
            probe.visit_project(project.data)
            extra_passes += 1
            before = len(cyclic)
            for changed in probe.changed:
                cyclic.setdefault((id(changed.node), changed.key), changed)
            if len(cyclic) == before:
                break

        for field_key, changed in cyclic.items():
            original = originals[field_key]
            if original is _MISSING:
                changed.node.pop(changed.key, None)
            else:
                changed.node[changed.key] = original
            current.diagnostics.append(changed.diagnostic(CIRCULAR_DEPENDENCY_MESSAGE))
        _run_derive(report_errors=False)

    if api is not None:
        current.diagnostics.extend(_range_diagnostics(project.data, api))

    if last_derive_failures and api is not None and callable(getattr(api, "show_status", None)):
        api.show_status("Cannot update " + "; ".join(last_derive_failures), "error", 8000)

    project.expression_diagnostics = list(current.diagnostics)
    return current.diagnostics


def _range_diagnostics(data: dict[str, Any], api: Any) -> list[dict[str, str]]:
    """Warn when a formula's evaluated result falls outside its field's declared bounds."""
    diagnostics: list[dict[str, str]] = []
    groups: tuple[tuple[Any, Any], ...] = (
        (data.get("components"), getattr(api, "component_fields", None)),
        (data.get("records"), getattr(api, "record_fields", None)),
    )
    for items, get_fields in groups:
        if not isinstance(items, list) or not callable(get_fields):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            params = item.get("parameters")
            if not isinstance(params, dict):
                continue
            item_id = str(item.get("id") or "")
            fields: Any = get_fields(item)
            for field_spec in fields:
                if field_spec.min_value is None and field_spec.max_value is None:
                    continue
                node: Any = params
                for step in field_spec.location[:-1]:
                    node = node.get(step) if isinstance(node, dict) else None
                if not isinstance(node, dict):
                    continue
                leaf = field_spec.location[-1]
                expr = get_expression(node, leaf)
                if expr is None:
                    continue
                val = node.get(leaf)
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    continue
                error = field_spec.range_error(val)
                if error is not None:
                    diagnostics.append(
                        {
                            "component_id": item_id,
                            "path": f"parameters.{'.'.join(field_spec.location)}",
                            "expression": expr,
                            "message": error,
                            "severity": "warning",
                        }
                    )
    return diagnostics


@dataclass
class _Field:
    node: dict[str, Any]
    key: str
    component_id: str
    path: str
    expression: str

    def diagnostic(self, message: str) -> dict[str, str]:
        return {
            "component_id": self.component_id,
            "path": self.path,
            "expression": self.expression,
            "message": message,
        }


@dataclass
class _Pass:
    """One evaluation sweep over every stored expression in the project."""

    evaluator: ExpressionEvaluator
    scope: dict[str, Any]
    diagnostics: list[dict[str, str]]
    originals: dict[tuple[int, str], Any]
    evaluated: int = 0
    changed: list[_Field] = field(default_factory=list)

    def visit_project(self, data: dict[str, Any]) -> None:
        components = data.get("components", [])
        if isinstance(components, list):
            for comp in components:
                if isinstance(comp, dict):
                    self.visit_component(comp)

        extensions = data.get("extensions", {})
        if isinstance(extensions, dict):
            for ext_name, ext_val in extensions.items():
                if isinstance(ext_val, dict):
                    self.visit_tree(ext_val, "", f"extensions.{ext_name}")

        records = data.get("records", [])
        if isinstance(records, list):
            for record in records:
                params = record.get("parameters") if isinstance(record, dict) else None
                if isinstance(params, dict):
                    self.visit_tree(params, str(record.get("id") or ""), "parameters")

        solver_configs = data.get("solver_configs", {})
        if isinstance(solver_configs, dict):
            for config_id, config in solver_configs.items():
                parameters = config.get("parameters") if isinstance(config, dict) else None
                if isinstance(parameters, dict):
                    self.visit_tree(parameters, "", f"solver_configs.{config_id}.parameters")

    def visit_component(self, comp: dict[str, Any]) -> None:
        component_id = str(comp.get("id") or "")
        self.visit_node(comp, component_id, "")

        tf = comp.get("transform")
        if isinstance(tf, dict):
            self.visit_node(tf.get("position"), component_id, "transform.position", ("x", "y", "z"))
            self.visit_node(
                tf.get("rotation"), component_id, "transform.rotation", ("roll", "pitch", "yaw")
            )

        anchor = comp.get("anchor")
        if isinstance(anchor, dict):
            self.visit_tree(anchor, component_id, "anchor")

        params = comp.get("parameters")
        if isinstance(params, dict):
            self.visit_tree(params, component_id, "parameters")

        # Mass properties entered on the Mass tab.
        self.visit_node(comp.get("local_cg_mm"), component_id, "local_cg_mm")
        self.visit_node(comp.get("inertia_kg_m2"), component_id, "inertia_kg_m2")

        extensions = comp.get("extensions")
        if isinstance(extensions, dict):
            for ext_name, ext_val in extensions.items():
                if isinstance(ext_val, dict):
                    self.visit_tree(ext_val, component_id, f"extensions.{ext_name}")

    def visit_tree(self, node: dict[str, Any], component_id: str, path_prefix: str) -> None:
        self.visit_node(node, component_id, path_prefix)
        for key, value in list(node.items()):
            if key == "_expressions":
                continue
            nested_prefix = f"{path_prefix}.{key}" if path_prefix else str(key)
            if isinstance(value, dict):
                self.visit_tree(value, component_id, nested_prefix)
            elif isinstance(value, list):
                for idx, item in enumerate(value):
                    if isinstance(item, dict):
                        self.visit_tree(item, component_id, f"{nested_prefix}[{idx}]")

    def visit_node(
        self,
        node: Any,
        component_id: str,
        path_prefix: str,
        keys: tuple[str, ...] | None = None,
    ) -> None:
        if not isinstance(node, dict):
            return
        if keys is None:
            raw_exprs = node.get("_expressions")
            if not isinstance(raw_exprs, dict):
                return
            keys = tuple(str(k) for k in raw_exprs)

        for key in keys:
            expr = get_expression(node, key)
            if expr is None:
                continue
            self.evaluated += 1
            entry = _Field(
                node=node,
                key=key,
                component_id=component_id,
                path=f"{path_prefix}.{key}" if path_prefix else key,
                expression=expr,
            )
            try:
                value = _evaluate_numeric_expression(self.evaluator, expr, self.scope)
            except ExpressionEvaluationError as exc:
                self.diagnostics.append(entry.diagnostic(str(exc)))
                continue
            if node.get(key) != value:
                self.originals.setdefault((id(node), key), node.get(key, _MISSING))
                node[key] = value
                self.changed.append(entry)


def _evaluate_numeric_expression(
    evaluator: ExpressionEvaluator,
    expr_str: str,
    scope: dict[str, Any],
) -> float:
    """Evaluate a stored formula and require a finite numeric result."""
    res = evaluator.evaluate(expr_str, scope)
    if isinstance(res, bool) or not isinstance(res, (int, float)):
        raise ExpressionEvaluationError(
            f"Expression '{expr_str}' did not evaluate to a numeric value"
        )
    num = float(res)
    if not math.isfinite(num):
        raise ExpressionEvaluationError(f"Expression '{expr_str}' evaluated to a non-finite value")
    return num


__all__ = [
    "CIRCULAR_DEPENDENCY_MESSAGE",
    "recompute_project_expressions",
]
