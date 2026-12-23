"""Universal Component Symbol Extractor and Live Domain Scope Context Builder.

Exposes live component models and calculated geometric properties (e.g. main_wing.planform_area)
for equations, expressions, and constraints evaluation.
"""

from __future__ import annotations

import keyword
import re
import unicodedata
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from setuav_studio.model.component import Component, GenericComponent
from setuav_studio.model.expression import STANDARD_SYMBOLS, rewrite_root_identifiers
from setuav_studio.model.scope import (
    extension_alias,
    extension_features,
    project_records,
    record_parameters_with_defaults,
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


def build_component_symbol_map(project_data: dict[str, Any] | Any) -> ComponentSymbolMap:
    """Build deterministic canonical-id <-> display-symbol map from a project's components."""
    from setuav_studio.project.document import ProjectDocument

    raw_data = project_data.data if isinstance(project_data, ProjectDocument) else project_data
    p_dict: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}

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
    components = p_dict.get("components", [])
    reserved |= _item_ids(p_dict)

    all_clean_ids: set[str] = set()
    if isinstance(components, list):
        for comp in components:
            if isinstance(comp, dict) and comp.get("id"):
                all_clean_ids.add(str(comp["id"]).replace("-", "_"))

    id_to_symbol: dict[str, str] = {}
    symbol_to_id: dict[str, str] = {}
    used: set[str] = set(reserved)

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
            model.set_attach_target_model(target_model)
            target_model.add_child_model(model)
    return models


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

    _indexed_kinds = frozenset({"profile", "section"})

    def _property_expression(sym: str, prop_key: str) -> str:
        kind, index, subprop = [*prop_key.split("_", 2), "", ""][:3]
        if kind in _indexed_kinds and index.isdigit() and subprop:
            return f"{sym}.{kind}_{index}.{subprop}"
        return f"{sym}.{prop_key}"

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

            props: list[dict[str, Any]] = []
            seen_props: set[str] = set()

            # A) Exposed properties
            if model is not None and hasattr(model, "get_exposed_properties"):
                for pkey, pval in model.get_exposed_properties().items():
                    if isinstance(pval, (int, float, str, bool)):
                        props.append(
                            {
                                "key": pkey,
                                "value": pval,
                                "expression": _property_expression(symbol, pkey),
                            }
                        )
                        seen_props.add(pkey)

            # B) Parameters dictionary properties (e.g. motor KV, battery cell count)
            comp_params = comp.get("parameters", {})
            if isinstance(comp_params, dict):
                for pkey, pval in comp_params.items():
                    if pkey not in seen_props and isinstance(pval, (int, float, str, bool)):
                        props.append(
                            {
                                "key": pkey,
                                "value": pval,
                                "expression": f"{symbol}.{pkey}",
                            }
                        )
                        seen_props.add(pkey)

            # C) The other fields of its type and the cells of its tables, such as a wing
            # section's root chord
            for field in (
                place
                for listed in (api.component_fields(comp) if api is not None else ())
                for place in listed.with_cells(comp)
            ):
                if model is None or field.key in seen_props or not field.takes_formula:
                    continue
                try:
                    value = model.value_of(field)
                except AttributeError:
                    continue
                if isinstance(value, (int, float)):
                    props.append(
                        {
                            "key": field.key,
                            "value": value,
                            "expression": f"{symbol}.{field.key}",
                        }
                    )
                    seen_props.add(field.key)

            # D) Transform position and rotation
            tf = comp.get("transform", {})
            if isinstance(tf, dict):
                pos = tf.get("position", {})
                if isinstance(pos, dict):
                    for axis in ("x", "y", "z"):
                        if axis not in seen_props and axis in pos:
                            props.append(
                                {
                                    "key": axis,
                                    "value": pos[axis],
                                    "expression": f"{symbol}.{axis}",
                                }
                            )
                            seen_props.add(axis)

            # E) Attachment anchor numeric parameters & offsets
            anchor = comp.get("anchor")
            if isinstance(anchor, dict):
                for akey, aval in anchor.items():
                    if akey in ("_expressions", "offset"):
                        continue
                    if isinstance(aval, (int, float)) and not isinstance(aval, bool):
                        props.append(
                            {
                                "key": f"anchor.{akey}",
                                "value": aval,
                                "expression": f"{symbol}.anchor.{akey}",
                            }
                        )
                offset = anchor.get("offset")
                if isinstance(offset, dict):
                    for axis in ("x", "y", "z"):
                        oval = offset.get(axis)
                        if isinstance(oval, (int, float)) and not isinstance(oval, bool):
                            props.append(
                                {
                                    "key": f"anchor.offset.{axis}",
                                    "value": oval,
                                    "expression": f"{symbol}.anchor.offset.{axis}",
                                }
                            )

            # F) Plugin extension scalar metrics/properties (e.g. main_wing.print3d.total_mass)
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
                    for key, value in record_parameters_with_defaults(record, api).items()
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
