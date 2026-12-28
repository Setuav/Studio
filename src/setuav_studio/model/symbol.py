"""Universal Component Symbol Extractor and Live Domain Scope Context Builder.

Exposes live component models and calculated geometric properties (e.g. main_wing.area)
for equations, expressions, and constraints evaluation.
"""

from __future__ import annotations

import ast
import keyword
import re
import unicodedata
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from setuav_studio.model.component import Component, GenericComponent
from setuav_studio.model.expression import (
    DELETED,
    STANDARD_SYMBOLS,
    rewrite_project_formulas,
    rewrite_root_identifiers,
)
from setuav_studio.model.scope import (
    extension_alias,
    extension_features,
    project_records,
    record_values,
)

_TURKISH_ASCII = str.maketrans(
    {
        "\u0131": "i",
        "\u0130": "i",
        "I": "i",
        "\u011f": "g",
        "\u011e": "g",
        "\u015f": "s",
        "\u015e": "s",
        "\u00e7": "c",
        "\u00c7": "c",
        "\u00f6": "o",
        "\u00d6": "o",
        "\u00fc": "u",
        "\u00dc": "u",
    }
)


def slugify_identifier(name: str, fallback: str = "component") -> str:
    """Convert a human-readable component name into a valid ASCII Python identifier."""
    folded = name.translate(_TURKISH_ASCII)
    ascii_text = unicodedata.normalize("NFKD", folded).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")
    if not slug:
        slug = re.sub(r"[^a-z0-9]+", "_", fallback.lower()).strip("_") or "component"
    if slug[0].isdigit() or keyword.iskeyword(slug):
        slug = f"c_{slug}"
    return slug


@dataclass(frozen=True)
class ComponentSymbolMap:
    """Bijective mapping between canonical stored component IDs and user-facing name symbols."""

    id_to_symbol: dict[str, str]
    symbol_to_id: dict[str, str]

    def to_display(self, expression: str) -> str:
        """Translate stored component IDs in ``expression`` to current display symbols."""
        return rewrite_root_identifiers(expression, self.id_to_symbol)

    def to_storage(self, expression: str) -> str:
        """Translate display symbols in ``expression`` back to canonical stored component IDs."""
        return rewrite_root_identifiers(expression, self.symbol_to_id)


def _item_ids(project_data: dict[str, Any]) -> set[str]:
    """The ids of the features and records of ``project_data``, as written and as
    identifiers; formulas name them by these."""
    ids = [
        str(feature["id"])
        for _cid, feature in extension_features(project_data.get("components", []))
    ]
    ids += [str(record["id"]) for record in project_records(project_data)]
    return {*ids, *(item_id.replace("-", "_") for item_id in ids)}


def _reserved_names(p_dict: dict[str, Any]) -> set[str]:
    """What no component is called in formulas: functions, constants, plugins' data,
    features and records."""
    reserved: set[str] = set(STANDARD_SYMBOLS.keys()) | {"total_mass"}
    raw_params = p_dict.get("parameters", {})
    if isinstance(raw_params, dict):
        for k in raw_params:
            reserved.add(str(k))
            reserved.add(str(k).replace("-", "_"))
    raw_exts = p_dict.get("extensions", {})
    if isinstance(raw_exts, dict):
        for k in raw_exts:
            reserved.add(str(k))
            reserved.add(str(k).replace("-", "_"))
            alias = extension_alias(str(k))
            if alias:
                reserved.add(alias)
    return reserved | _item_ids(p_dict)


def build_component_symbol_map(project_data: dict[str, Any] | Any) -> ComponentSymbolMap:
    """Build deterministic canonical-id <-> display-symbol map from a project's components."""
    from setuav_studio.project.document import ProjectDocument

    raw_data = project_data.data if isinstance(project_data, ProjectDocument) else project_data
    p_dict: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}
    components = p_dict.get("components", [])

    all_clean_ids: set[str] = set()
    if isinstance(components, list):
        for comp in components:
            if isinstance(comp, dict) and comp.get("id"):
                all_clean_ids.add(str(comp["id"]).replace("-", "_"))

    id_to_symbol: dict[str, str] = {}
    symbol_to_id: dict[str, str] = {}
    used = _reserved_names(p_dict)

    if isinstance(components, list):
        for comp in components:
            if not isinstance(comp, dict):
                continue
            raw_id = str(comp.get("id") or "")
            if not raw_id:
                continue
            clean_id = raw_id.replace("-", "_")
            raw_name = str(comp.get("name") or "").strip()
            base = slugify_identifier(raw_name, fallback=clean_id) if raw_name else clean_id
            candidate = base
            suffix = 2
            while candidate in used or (candidate in all_clean_ids and candidate != clean_id):
                candidate = f"{base}_{suffix}"
                suffix += 1
            id_to_symbol[clean_id] = candidate
            symbol_to_id[candidate] = clean_id
            used.add(candidate)

    return ComponentSymbolMap(id_to_symbol=id_to_symbol, symbol_to_id=symbol_to_id)


def create_model_for_component(
    component: dict[str, Any],
    api: Any | None = None,
) -> Component:
    """Instantiate the registered domain model for a component."""
    if api is not None:
        return api.create_component_model(component)
    return GenericComponent(component)


def build_component_models(components: Any, api: Any | None = None) -> list[Component]:
    """Instantiate a domain model for each component and link each to the one it
    attaches to; none for one whose values ``api`` cannot read."""
    if not isinstance(components, list):
        return []
    models = [
        create_model_for_component(deepcopy(comp), api)
        for comp in components
        if isinstance(comp, dict) and (api is None or api.unreadable(comp) is None)
    ]
    model_by_id = {model.id: model for model in models if model.id}
    if api is not None:
        data_by_id = {component_id: model.raw_data for component_id, model in model_by_id.items()}
        for model in models:
            model.read_fields_with(api.fields, data_by_id)
    for model in models:
        target_model = model_by_id.get(model.attach_to or "")
        if target_model is not None:
            target_model.add_child_model(model)
    return models


def component_names(models: list[Component], symbols: ComponentSymbolMap) -> dict[str, Component]:
    """What formulas call each of ``models``: its id, its symbol, and a part of another
    also by its own name and the end of its id; the first that has a name keeps it."""
    names: dict[str, Component] = {}
    for model in models:
        if model.id:
            names[model.id.replace("-", "_")] = model
            names[model.id] = model
    for model in models:
        symbol = symbols.id_to_symbol.get(model.id.replace("-", "_"))
        if symbol:
            names.setdefault(symbol, model)
    for model in models:
        for name, child in model.children.items():
            if name.isidentifier():
                names.setdefault(name, child)
    return names


def rewrite_component_values(
    project_data: dict[str, Any],
    rewritten: Callable[[dict[str, Any], str, str], str | None],
    *,
    split_flat_names: bool = False,
) -> bool:
    """Write the values formulas and constraints read of components as they are written
    now, for an upgrade that renames some; return whether a formula changed.

    ``rewritten(component, owner, value)`` gives what stands now for ``owner.value``,
    where ``owner`` names ``component``, such as ``wing.sections[0].span`` for the value
    ``section_0.span`` of ``wing``; None for one that stays, or is no value.
    ``split_flat_names`` also writes ``wing_span``, once a name of its own, as
    ``wing.span``.
    """
    models = build_component_models(project_data.get("components"))
    names = component_names(models, build_component_symbol_map(project_data))
    reserved = _reserved_names(project_data)
    ids = sorted((model.id.replace("-", "_") for model in models), key=len, reverse=True)

    def value(chain: _Chain, own_names: frozenset[str]) -> tuple[int, str] | None:
        """How many of the steps of ``chain`` have another text now, and it."""
        root, steps = chain
        if root in own_names or root in reserved:
            return None
        owner, component, flat = root, names.get(root), ""
        if component is None and split_flat_names:
            owner = next((clean for clean in ids if root.startswith(f"{clean}_")), "")
            component, flat = names.get(owner), root[len(owner) + 1 :]
        if component is None:
            return None
        done = 0
        while not flat and done < len(steps):
            child = component.children.get(steps[done].removeprefix("."))
            if child is None:
                break
            component, owner, done = child, owner + steps[done], done + 1
        for end in range(len(steps), done - (1 if flat else 0), -1):
            text = f".{flat}" if flat else ""
            text += "".join(steps[done:end])
            found = rewritten(component.raw_data, owner, text.removeprefix("."))
            if found is not None:
                return end, found
        return (0, f"{owner}.{flat}") if flat else None

    changed = rewrite_project_formulas(
        project_data,
        lambda formula, own_names: _rewrite_chains(formula, lambda c: value(c, own_names)),
    )
    return changed > 0


def rewrite_row_indexes(
    project_data: dict[str, Any],
    item: Mapping[str, Any],
    table: str,
    moved: Mapping[int, int | None],
) -> None:
    """Have the formulas and constraints that read a row of ``table``, a table field of
    the component or record ``item`` such as ``segments[2].sections``, read it at its
    new index, that ``moved`` gives by the old one; at ``deleted``, which is an error,
    where it gives None: another row may have taken that place."""
    row_value = re.compile(rf"{re.escape(table)}\[(\d+)\](.*)", re.DOTALL)

    def rewritten(owner: str, value: str) -> str | None:
        match = row_value.fullmatch(value)
        if match is None or int(match[1]) not in moved:
            return None
        index = moved[int(match[1])]
        return f"{owner}.{table}[{DELETED if index is None else index}]{match[2]}"

    if any(item is record for record in project_records(project_data)):
        names = {str(item["id"]), str(item["id"]).replace("-", "_")}

        def record_row(chain: _Chain, own_names: frozenset[str]) -> tuple[int, str] | None:
            root, steps = chain
            text = rewritten(root, "".join(steps).removeprefix("."))
            return (len(steps), text) if text and root in names - own_names else None

        rewrite_project_formulas(
            project_data,
            lambda formula, own_names: _rewrite_chains(formula, lambda c: record_row(c, own_names)),
        )
        return
    rewrite_component_values(
        project_data,
        lambda component, owner, value: (
            rewritten(owner, value) if component.get("id") == item["id"] else None
        ),
    )


# A name in a formula and the steps that follow it, as they are written: ``wing``, and
# ``.sections``, ``[0]`` and ``.span``.
_Chain = tuple[str, list[str]]


def _rewrite_chains(formula: str, rewrite: Callable[[_Chain], tuple[int, str] | None]) -> str:
    """``formula`` with the names in it that ``rewrite`` gives another text: of how many
    of their steps, and what. One that cannot be read stays."""
    start = len(formula) - len(formula.lstrip().removeprefix("=").lstrip())
    source = formula[start:].encode()
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError:
        return formula
    lines = [0]
    for line in source.splitlines(keepends=True):
        lines.append(lines[-1] + len(line))
    edits: list[tuple[int, int, str]] = []

    def visit(node: ast.AST) -> None:
        steps: list[tuple[str, ast.expr]] = []
        inner = node
        while isinstance(inner, ast.Attribute | ast.Subscript):
            if isinstance(inner, ast.Attribute):
                steps.append((f".{inner.attr}", inner))
            elif isinstance(inner.slice, ast.Constant):
                steps.append((f"[{inner.slice.value}]", inner))
            else:
                break
            inner = inner.value
        if not isinstance(inner, ast.Name):
            for child in ast.iter_child_nodes(node):
                visit(child)
            return
        steps.reverse()
        found = rewrite((inner.id, [step for step, _ in steps]))
        if found is not None:
            count, text = found
            last = steps[count - 1][1] if count else inner
            begin = lines[inner.lineno - 1] + inner.col_offset
            assert last.end_lineno is not None and last.end_col_offset is not None
            edits.append((begin, lines[last.end_lineno - 1] + last.end_col_offset, text))

    visit(tree.body)
    for begin, end, text in sorted(edits, reverse=True):
        source = source[:begin] + text.encode() + source[end:]
    return formula[:start] + source.decode()


def build_evaluation_context(
    project_data: dict[str, Any],
    api: Any | None = None,
) -> dict[str, Any]:
    """Build complete evaluation context containing resolved parameters and live domain model objects."""
    from setuav_studio.model.scope import build_universal_scope

    return build_universal_scope(project_data, api=api)


def get_available_symbols_metadata(  # noqa: C901
    project_data: dict[str, Any] | Any,
    api: Any | None = None,
) -> dict[str, Any]:
    """Return categorized symbols with documentation and current evaluated values for UI assistance."""
    from setuav_studio.project.document import ProjectDocument

    raw_data = project_data.data if isinstance(project_data, ProjectDocument) else project_data
    p_dict: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}

    context = build_evaluation_context(p_dict, api)

    constants_list: list[dict[str, Any]] = []
    components_list: list[dict[str, Any]] = []

    # 1. Global Project Parameters
    from setuav_studio.units import QUANTITIES, get_quantity_for_unit

    raw_params = p_dict.get("parameters", {})
    for k, v in raw_params.items():
        curr_val = context.get(k, v)
        quantity = ""
        unit = ""
        if isinstance(v, dict):
            quantity = str(v.get("quantity") or "")
            legacy_unit = str(v.get("unit") or "")
            if not quantity and legacy_unit:
                quantity = get_quantity_for_unit(legacy_unit) or ""
            qty_def = QUANTITIES.get(quantity)
            if qty_def is not None:
                unit = qty_def.units[qty_def.base_unit_id].symbol
            else:
                unit = legacy_unit
        constants_list.append(
            {
                "key": k,
                "value": curr_val,
                "quantity": quantity,
                "unit": unit,
                "expression": f"{k}",
            }
        )

    # 2. Components and their properties
    symbol_map = build_component_symbol_map(p_dict)
    components = p_dict.get("components", [])
    models_by_id: dict[str, Component] = {}
    if isinstance(components, list):
        for built_model in build_component_models(components, api):
            if built_model.id:
                models_by_id[built_model.id.replace("-", "_")] = built_model

    if isinstance(components, list):
        for comp in components:
            if not isinstance(comp, dict):
                continue
            raw_id = str(comp.get("id") or "")
            cid = raw_id.replace("-", "_")
            symbol = symbol_map.id_to_symbol.get(cid, cid)
            cname = str(comp.get("name") or cid)
            # Subparts are listed under the component they are part of.
            target_raw = str(comp.get("attach_to") or "")
            is_subpart = api is not None and comp.get("type") in api.subpart_types
            parent_id = target_raw.replace("-", "_") if target_raw and is_subpart else None
            model: Any = models_by_id.get(cid)
            if model is None:
                model = context.get(cid)

            # Its fields and the cells of their tables, such as a wing section's root
            # chord; of a type no active plugin declares, what its parameters hold.
            values: dict[str, Any] = {}
            if api is not None and model is not None:
                for field in (f for listed in api.fields(comp) for f in listed.with_cells(comp)):
                    try:
                        values[field.key] = model.value_of(field)
                    except AttributeError:
                        continue
            if api is None or api.get_component_type(str(comp.get("type"))) is None:
                for key, value in (comp.get("parameters") or {}).items():
                    values.setdefault(key, value)
            # Where on its target its anchor is
            for key, value in (comp.get("anchor") or {}).items():
                values[f"anchor.{key}"] = value
            props: list[dict[str, Any]] = [
                {"key": key, "value": value, "expression": f"{symbol}.{key}"}
                for key, value in values.items()
                if isinstance(value, (int, float))
            ]
            seen_props = set(values)

            # Plugin extension scalar metrics/properties (e.g. main_wing.print3d.total_mass)
            comp_exts = comp.get("extensions")
            if isinstance(comp_exts, dict):
                _append_extension_properties(
                    props,
                    seen_props,
                    comp_exts,
                    root_prefix=symbol,
                )

            child_aliases: list[str] = []
            if parent_id and parent_id in models_by_id:
                parent_model = models_by_id[parent_id]
                for alias, child_model in parent_model.children.items():
                    if getattr(child_model, "id", None) == raw_id and alias.isidentifier():
                        child_aliases.append(alias)

            components_list.append(
                {
                    "id": cid,
                    "symbol": symbol,
                    "raw_id": raw_id,
                    "name": cname,
                    "type": comp.get("type", ""),
                    "parent_id": parent_id,
                    "child_aliases": child_aliases,
                    "properties": props,
                }
            )

    # 3. Records, listed under the component they are about
    components_by_id = {str(c.get("id") or ""): c for c in components if isinstance(c, dict)}
    for record in project_records(p_dict):
        record_id = str(record["id"]).replace("-", "_")
        components_list.append(
            {
                "id": record_id,
                "raw_id": str(record["id"]),
                "name": str(record.get("name") or record_id),
                "type": str(record.get("type") or ""),
                "parent_id": str(record["target"]).replace("-", "_")
                if record.get("target")
                else None,
                "properties": [
                    {"key": key, "value": value, "expression": f"{record_id}.{key}"}
                    for key, value in record_values(record, api, components_by_id).items()
                    if isinstance(value, (int, float, str, bool)) and not key.startswith("_")
                ],
            }
        )

    # Plugin features stored on components, listed under their component
    for component_id, feature in extension_features(components):
        feature_id = str(feature["id"]).replace("-", "_")
        components_list.append(
            {
                "id": feature_id,
                "raw_id": str(feature["id"]),
                "name": str(feature.get("name") or feature_id),
                "type": str(feature.get("type") or ""),
                "parent_id": component_id.replace("-", "_"),
                "properties": [
                    {"key": key, "value": value, "expression": f"{feature_id}.{key}"}
                    for key, value in feature["parameters"].items()
                    if isinstance(value, (int, float, str, bool)) and not key.startswith("_")
                ],
            }
        )

    # 4. Project-level plugin extensions with scalar/summary metrics
    raw_project_exts = p_dict.get("extensions")
    if isinstance(raw_project_exts, dict):
        for ext_ns, ext_val in raw_project_exts.items():
            if not isinstance(ext_val, dict):
                continue
            alias = extension_alias(str(ext_ns))
            if not alias:
                continue
            ext_props: list[dict[str, Any]] = []
            _collect_nested_scalars(ext_props, set(), ext_val, prefix="", expr_prefix=alias)
            if ext_props:
                components_list.append(
                    {
                        "id": alias,
                        "symbol": alias,
                        "raw_id": str(ext_ns),
                        "name": alias,
                        "type": "extension",
                        "parent_id": None,
                        "child_aliases": [],
                        "properties": ext_props,
                    }
                )

    return {
        "constants": constants_list,
        "components": components_list,
        "context": context,
    }


def _append_extension_properties(
    props: list[dict[str, Any]],
    seen_props: set[str],
    extensions: dict[str, Any],
    *,
    root_prefix: str,
) -> None:
    for ext_ns, ext_val in extensions.items():
        if not isinstance(ext_val, dict):
            continue
        alias = extension_alias(str(ext_ns))
        if not alias:
            continue
        _collect_nested_scalars(
            props,
            seen_props,
            ext_val,
            prefix=alias,
            expr_prefix=f"{root_prefix}.{alias}",
        )


def _collect_nested_scalars(
    props: list[dict[str, Any]],
    seen_props: set[str],
    mapping: dict[str, Any],
    *,
    prefix: str,
    expr_prefix: str,
    depth: int = 0,
) -> None:
    if depth > 2:
        return
    for key, value in mapping.items():
        if not isinstance(key, str) or key.startswith("_") or key == "features":
            continue
        if not key.isidentifier():
            continue
        dotted_key = f"{prefix}.{key}" if prefix else key
        dotted_expr = f"{expr_prefix}.{key}"
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if dotted_key not in seen_props:
                props.append({"key": dotted_key, "value": value, "expression": dotted_expr})
                seen_props.add(dotted_key)
        elif isinstance(value, dict):
            _collect_nested_scalars(
                props,
                seen_props,
                value,
                prefix=dotted_key,
                expr_prefix=dotted_expr,
                depth=depth + 1,
            )
