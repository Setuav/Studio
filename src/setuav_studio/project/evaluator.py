"""Project-wide Parametric Expression Evaluator for Setuav Studio.

Re-evaluates mathematical expressions across project components (their
transforms, parameters and extension data), project extension data and solver
configuration parameters whenever global parameters or configurations change.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from copy import deepcopy
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from setuav_studio.model.expression import (
    ExpressionEvaluationError,
    ExpressionEvaluator,
    get_expression,
)
from setuav_studio.model.formula_units import FormulaUnits
from setuav_studio.model.scope import build_universal_scope_with_diagnostics

if TYPE_CHECKING:
    from setuav_studio.project.document import ProjectDocument

CIRCULAR_DEPENDENCY_MESSAGE = "Circular dependency: expression value does not converge"

_MISSING = object()


def recompute_project_expressions(
    project: ProjectDocument | None, api: Any | None = None
) -> list[dict[str, str]]:
    """Re-evaluate all mathematical formulas stored in the project.

    Evaluates against the project's current parameter and component scope. The
    value of a formula on a field of a component, a record or an analysis goes in
    as the field puts a typed one, each time: a whole number's rounded, checked,
    through ``apply`` when it changes other data with it, and the component checked
    by its type; one refused leaves the item as it was. A formula elsewhere stores
    its value. Fields whose expression fails or is refused keep their last value;
    items with fields on a non-converging dependency cycle are put back as they were
    before this recompute. Both are reported as diagnostics, which are also stored
    on ``project.expression_diagnostics``.
    """
    if project is None:
        return []

    derive_fn = getattr(api, "derive_components", None) if api is not None else None
    last_derive_failures: list[str] = []

    def _run_derive() -> None:
        nonlocal last_derive_failures
        if callable(derive_fn):
            res = derive_fn(project, report_errors=False)
            last_derive_failures = res if isinstance(res, list) else []

    _run_derive()

    evaluator = ExpressionEvaluator()
    originals = _Originals()
    passes = 0
    while True:
        current = _sweep(project.data, api, evaluator, originals)
        passes += 1
        # A dependency chain over N expression fields settles within N passes.
        if not current.changed or passes > current.evaluated:
            break
        _run_derive()

    if current.changed:
        # A multi-step cycle can advance only a subset of its fields on any
        # single pass; keep sweeping until a pass adds no new unstable fields so
        # every field on (or driven by) the cycle is rolled back and reported.
        cyclic: dict[tuple[int, str], _Field] = {
            (id(changed.node), changed.key): changed for changed in current.changed
        }
        extra_passes = 0
        while extra_passes < current.evaluated:
            _run_derive()
            probe = _sweep(project.data, api, evaluator, originals)
            extra_passes += 1
            before = len(cyclic)
            for changed in probe.changed:
                cyclic.setdefault((id(changed.node), changed.key), changed)
            if len(cyclic) == before:
                break

        for changed in cyclic.values():
            originals.roll_back(changed)
            current.diagnostics.append(changed.diagnostic(CIRCULAR_DEPENDENCY_MESSAGE))
        _run_derive()

    if api is not None:
        current.diagnostics.extend(_range_diagnostics(project.data, api))

    if last_derive_failures and api is not None and callable(getattr(api, "show_status", None)):
        api.show_status("Cannot update " + "; ".join(last_derive_failures), "error", 8000)

    project.expression_diagnostics = list(current.diagnostics)
    return current.diagnostics


def _sweep(
    data: dict[str, Any], api: Any, evaluator: ExpressionEvaluator, originals: _Originals
) -> _Pass:
    """One pass: every formula evaluated and its value put in, fields first."""
    scope, parameter_diagnostics = build_universal_scope_with_diagnostics(data, api=api)
    sweep = _Pass(
        evaluator=evaluator,
        scope=scope,
        diagnostics=list(parameter_diagnostics),
        originals=originals,
        units=FormulaUnits(scope, data, api),
    )
    components = {str(c.get("id")): c for c in data.get("components") or () if isinstance(c, dict)}
    for owner in _owners(data, api):
        sweep.put_in_fields(owner, components)
    sweep.visit_project(data)
    sweep.check_units_of_rules(data)
    return sweep


@dataclass
class _Owner:
    """A component, record or analysis with its fields: ``item_id`` and ``prefix``
    name it in diagnostics, ``refusal`` is its component type's."""

    item: dict[str, Any]
    item_id: str
    prefix: str
    fields: tuple[Any, ...]
    refusal: Callable[[Any, Any, Any], str | None] | None = None


@dataclass
class _Place:
    """Where a field puts its value: ``owner`` is what its ``apply`` changes (the
    item, or a row of a table) and ``base`` where its path starts."""

    field: Any
    owner: dict[str, Any]
    base: dict[str, Any]
    path: str


def _owners(data: dict[str, Any], api: Any) -> list[_Owner]:
    """The components, records and analyses of ``data`` with the fields ``api`` has
    for them."""
    if not callable(getattr(api, "fields", None)):
        return []
    owners: list[_Owner] = []
    for component in data.get("components") or ():
        if not isinstance(component, dict):
            continue
        contribution = api.get_component_type(str(component.get("type") or ""))
        check = getattr(contribution, "check", None)
        owners.append(
            _Owner(
                component,
                str(component.get("id") or ""),
                "",
                tuple(api.fields(component)),
                contribution.refusal if check is not None else None,
            )
        )
    for record in data.get("records") or ():
        if isinstance(record, dict):
            owners.append(
                _Owner(record, str(record.get("id") or ""), "", tuple(api.fields(record)))
            )
    configs = data.get("solver_configs")
    for config_id, config in configs.items() if isinstance(configs, dict) else ():
        if not isinstance(config, dict):
            continue
        solver = api.get_solver_class(str(config.get("solver_id") or ""))
        fields = tuple(solver.PARAMETER_FIELDS) if solver is not None else ()
        owners.append(_Owner(config, "", f"solver_configs.{config_id}.", fields))
    return owners


def _places(owner: _Owner) -> Iterator[_Place]:
    """Each field of ``owner`` and the cells of its tables, row by row, each where
    it is as it is reached."""
    from setuav_studio.api.contributions import TableParameterField

    def with_cells(spec: Any, row: dict[str, Any], base: dict[str, Any], path: str):
        yield _Place(spec, row, base, path)
        if not isinstance(spec, TableParameterField) or spec.container(base) is None:
            return
        rows = spec.read(base)
        for index, cell_row in enumerate(rows if isinstance(rows, list) else ()):
            if isinstance(cell_row, dict):
                for column in spec.columns_of(cell_row):
                    cell_path = f"{path}[{index}].{'.'.join(column.location)}"
                    yield from with_cells(column, cell_row, cell_row, cell_path)

    item = owner.item
    for spec in owner.fields:
        if not spec.in_parameters:
            yield from with_cells(spec, item, item, ".".join(spec.location))
        elif isinstance(parameters := item.get("parameters"), dict):
            yield from with_cells(spec, item, parameters, f"parameters.{'.'.join(spec.location)}")


def _range_diagnostics(data: dict[str, Any], api: Any) -> list[dict[str, str]]:
    """Warn when a formula's evaluated result falls outside its field's declared bounds."""
    diagnostics: list[dict[str, str]] = []
    for owner in _owners(data, api):
        for place in _places(owner):
            spec = place.field
            if spec.min_value is None and spec.max_value is None:
                continue
            node = spec.container(place.base)
            if not isinstance(node, dict):
                continue
            leaf = spec.location[-1]
            expr = get_expression(node, leaf)
            val = node.get(leaf)
            if expr is None or isinstance(val, bool) or not isinstance(val, (int, float)):
                continue
            error = spec.range_error(val)
            if error is not None:
                diagnostics.append(
                    {
                        "component_id": owner.item_id,
                        "path": owner.prefix + place.path,
                        "expression": expr,
                        "message": error,
                        "severity": "warning",
                    }
                )
    return diagnostics


def _same(a: Any, b: Any) -> bool:
    """Whether ``a`` and ``b`` hold the same data, numbers within rounding."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[key], b[key]) for key in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b, strict=True))
    numbers = (int, float)
    if (
        isinstance(a, numbers)
        and isinstance(b, numbers)
        and not isinstance(a, bool)
        and not isinstance(b, bool)
    ):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    return type(a) is type(b) and a == b


@dataclass
class _Field:
    node: dict[str, Any]
    key: str
    component_id: str
    path: str
    expression: str
    # The component, record or analysis a field's formula put its value in; None
    # for a formula that stores its value.
    item: dict[str, Any] | None = None

    def diagnostic(self, message: str) -> dict[str, str]:
        return {
            "component_id": self.component_id,
            "path": self.path,
            "expression": self.expression,
            "message": message,
        }


@dataclass
class _Originals:
    """What the formulas changed was before this recompute: a stored value, or a
    whole item a field's formula changed."""

    values: dict[tuple[int, str], Any] = field(default_factory=dict)
    items: dict[int, dict[str, Any]] = field(default_factory=dict)

    def roll_back(self, changed: _Field) -> None:
        from setuav_studio.api.undo import restore

        if changed.item is not None:
            restore(changed.item, self.items[id(changed.item)])
            return
        original = self.values[(id(changed.node), changed.key)]
        if original is _MISSING:
            changed.node.pop(changed.key, None)
        else:
            changed.node[changed.key] = original


@dataclass
class _Pass:
    """One evaluation sweep over every stored expression in the project."""

    evaluator: ExpressionEvaluator
    scope: dict[str, Any]
    diagnostics: list[dict[str, str]]
    originals: _Originals
    units: FormulaUnits
    evaluated: int = 0
    changed: list[_Field] = field(default_factory=list)
    # The formulas a field put in, by node and key, not visited again.
    handled: set[tuple[int, str]] = field(default_factory=set)

    def put_in_fields(self, owner: _Owner, components: dict[str, Any]) -> None:
        """Put each formula's value on a field of ``owner`` in as the field puts a
        typed one; a value it or the item's type refuses leaves the item as it was."""
        from setuav_studio.api.undo import restore

        for place in _places(owner):
            spec = place.field
            node = spec.container(place.base)
            leaf = spec.location[-1]
            expr = get_expression(node, leaf) if isinstance(node, dict) else None
            if node is None or expr is None:
                continue
            self.handled.add((id(node), leaf))
            self.evaluated += 1
            entry = _Field(node, leaf, owner.item_id, owner.prefix + place.path, expr, owner.item)
            if spec.readonly or not spec.takes_formula:
                self.diagnostics.append(entry.diagnostic(f"{spec.label} does not take a formula"))
                continue
            try:
                number = _evaluate_numeric_expression(self.evaluator, expr, self.scope)
                value = spec.check(
                    round(number) if spec.field_type is int else number, limits=False
                )
            except (ExpressionEvaluationError, ValueError) as exc:
                self.diagnostics.append(entry.diagnostic(str(exc)))
                continue
            self.check_units(entry, spec.quantity)
            if spec.apply is None and leaf in node and _same(node[leaf], value):
                # Put in at its path, the value it holds changes nothing.
                continue
            before = deepcopy(owner.item)
            try:
                spec.put(place.owner, place.base, value, expr, components)
                if _same(owner.item, before):
                    # A value put in again changes nothing but rounding.
                    restore(owner.item, before)
                    continue
                error = (
                    owner.refusal(owner.item, before, components)
                    if owner.refusal is not None
                    else None
                )
            except ValueError as exc:
                error = str(exc)
            if error is not None:
                restore(owner.item, before)
                self.diagnostics.append(entry.diagnostic(error))
            else:
                self.originals.items.setdefault(id(owner.item), before)
                self.changed.append(entry)

    def check_units(self, entry: _Field, quantity: str | None = None) -> None:
        """Warn when the units of a formula do not agree, or its value, one of
        ``quantity``, is kept in another."""
        message = self.units.problem(entry.expression, quantity)
        if message is not None:
            self.diagnostics.append({**entry.diagnostic(message), "severity": "warning"})

    def check_units_of_rules(self, data: dict[str, Any]) -> None:
        """Check the units of the parameters' formulas and of the constraints."""
        from setuav_studio.model.constraint import constraint_records

        parameters = data.get("parameters")
        failed = {diagnostic["path"] for diagnostic in self.diagnostics}
        for name, entry in parameters.items() if isinstance(parameters, dict) else ():
            formula = entry.get("value") if isinstance(entry, dict) else entry
            path = f"parameters.{name}"
            if (
                isinstance(formula, str)
                and ExpressionEvaluator.is_expression(formula)
                and path not in failed
            ):
                quantity = entry.get("quantity") if isinstance(entry, dict) else None
                self.check_units(_Field(data, name, "", path, formula), quantity)
        for record in constraint_records(data):
            rule = record.get("parameters")
            if isinstance(rule, dict) and rule.get("enabled", True):
                expression = str(rule.get("expression") or "")
                record_id = str(record.get("id") or "")
                self.check_units(
                    _Field(rule, "expression", record_id, "parameters.expression", expression)
                )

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
            if expr is None or (id(node), key) in self.handled:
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
            self.check_units(entry)
            if node.get(key) != value:
                self.originals.values.setdefault((id(node), key), node.get(key, _MISSING))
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
