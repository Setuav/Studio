"""Universal Evaluation Scope and Expression Context Builder for Setuav Studio.

Constructs the symbol dictionary used by the expression evaluation engine,
exposing component domain models, parameters, and plugin extensions.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any


class DotDict(dict):
    """Dictionary supporting dot-notation attribute access for nested keys."""

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        if name in self:
            return self[name]
        clean = name.replace("-", "_").lower()
        hyphen = name.replace("_", "-").lower()
        if clean in self:
            return self[clean]
        if hyphen in self:
            return self[hyphen]
        for k, v in self.items():
            if str(k).replace("-", "_").lower() == clean:
                return v
        pos = self.get("position")
        if isinstance(pos, dict) and clean in pos:
            return pos[clean]
        geom = self.get("geometry")
        if isinstance(geom, dict) and clean in geom:
            return geom[clean]
        params = self.get("parameters")
        if isinstance(params, dict):
            if clean in params:
                return params[clean]
            pgeom = params.get("geometry")
            if isinstance(pgeom, dict) and clean in pgeom:
                return pgeom[clean]
        raise AttributeError(f"'{self.__class__.__name__}' object has no attribute or key '{name}'")

    def __setattr__(self, name: str, value: Any) -> None:
        self[name] = value

    def __getitem__(self, key: Any) -> Any:
        try:
            return super().__getitem__(key)
        except KeyError:
            if isinstance(key, str):
                hyphen = key.replace("_", "-")
                if hyphen in self:
                    return super().__getitem__(hyphen)
                clean = key.replace("-", "_").lower()
                for k, v in self.items():
                    if str(k).replace("-", "_").lower() == clean:
                        return v
            raise


def to_dot_dict(val: Any) -> Any:
    """Recursively convert dictionaries and lists to DotDict."""
    if isinstance(val, dict) and not isinstance(val, DotDict):
        return DotDict({k: to_dot_dict(v) for k, v in val.items()})
    if isinstance(val, (list, tuple)):
        return [to_dot_dict(x) for x in val]
    return val


def extension_alias(namespace: str) -> str:
    """Short Python-identifier alias for an extension namespace.

    Reverse-domain namespaces such as ``"com.setuav.print3d"`` map to their
    final segment (``"print3d"``); hyphens become underscores. Returns ``""``
    if the resulting token is not a valid identifier.
    """
    tail = str(namespace).rsplit(".", 1)[-1].replace("-", "_").strip()
    return tail if tail.isidentifier() else ""


def _populate_extension_scope(scope: dict[str, Any], extensions: Any) -> None:
    if not isinstance(extensions, dict):
        return
    for ext_key, ext_val in extensions.items():
        if not isinstance(ext_val, dict):
            continue
        clean_ext_key = str(ext_key).replace("-", "_")
        ext_dot = to_dot_dict(ext_val)
        scope[clean_ext_key] = ext_dot
        if ext_key != clean_ext_key:
            scope[ext_key] = ext_dot
        alias = extension_alias(str(ext_key))
        if alias and alias not in scope:
            scope[alias] = ext_dot

        cfg = ext_val.get("configuration")
        if isinstance(cfg, dict):
            cfg_id = str(cfg.get("id") or f"{clean_ext_key}_configuration").replace("-", "_")
            cfg_dot = to_dot_dict(cfg)
            scope[cfg_id] = cfg_dot
            scope[f"{clean_ext_key}_configuration"] = cfg_dot
            ext_dot[cfg_id] = cfg_dot


def _report_unreadable(
    diagnostics: list[dict[str, str]] | None, item_id: str, error: ValueError | str
) -> None:
    if diagnostics is not None:
        diagnostics.append(
            {
                "component_id": item_id,
                "path": "",
                "expression": "",
                "message": f"Its values cannot be read: {error}",
            }
        )


def _report_unreadable_components(
    diagnostics: list[dict[str, str]] | None, components: Any, api: Any | None
) -> None:
    """Report each component whose values ``api`` cannot read, which gives no model."""
    if api is None or diagnostics is None or not isinstance(components, list):
        return
    for component in components:
        if isinstance(component, dict) and (error := api.unreadable(component)):
            _report_unreadable(diagnostics, str(component.get("id") or ""), error)


def build_project_base_scope(
    project_data: dict[str, Any] | Any,
    api: Any | None = None,
    diagnostics: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Build the non-parameter project scope (components, extensions, features, mass totals).

    A component or record whose values its type cannot read gives none; why goes
    in ``diagnostics`` when given.
    """
    from setuav_studio.model.symbol import build_component_models, build_component_symbol_map
    from setuav_studio.project.document import ProjectDocument
    from setuav_studio.utilities.mass_balance import resolve_aircraft_total_mass_g

    raw_data = project_data.data if isinstance(project_data, ProjectDocument) else project_data
    p_dict: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}

    scope: dict[str, Any] = {}

    # 1. Materialized Components (canonical IDs first, then display symbols and short child aliases)
    components = p_dict.get("components", [])
    symbol_map = build_component_symbol_map(p_dict)
    models_list = build_component_models(components, api)
    _report_unreadable_components(diagnostics, components, api)
    for model in models_list:
        raw_cid = model.id
        if not raw_cid:
            continue
        clean_cid = raw_cid.replace("-", "_")
        scope[clean_cid] = model
        if raw_cid != clean_cid:
            scope[raw_cid] = model

        # Flat property names (e.g. main_wing_planform_area)
        try:
            exposed = model.get_exposed_properties()
        except ValueError as error:
            _report_unreadable(diagnostics, raw_cid, error)
            continue
        for prop_name, prop_val in exposed.items():
            if isinstance(prop_val, (int, float, bool, str)):
                scope[f"{clean_cid}_{prop_name}"] = prop_val

    for model in models_list:
        clean_cid = model.id.replace("-", "_") if model.id else ""
        display_sym = symbol_map.id_to_symbol.get(clean_cid)
        if display_sym and display_sym not in scope:
            scope[display_sym] = model

    for model in models_list:
        for child_name, child_model in model.children.items():
            if child_name.isidentifier() and child_name not in scope:
                scope[child_name] = child_model

    # 2. Generic Plugin Extensions (e.g. Propulsion, Structures, etc.)
    _populate_extension_scope(scope, p_dict.get("extensions", {}))

    # 3. Plugin features stored on components (e.g. structural skins and ribs)
    for _component_id, feature in extension_features(components):
        feature_id = str(feature["id"])
        feature_dot = to_dot_dict(feature["parameters"])
        scope[feature_id.replace("-", "_")] = feature_dot
        scope[feature_id] = feature_dot

    # 4. Records, named by their id like features
    for record in project_records(p_dict):
        record_id = str(record["id"])
        try:
            record_dot = to_dot_dict(record_parameters_with_defaults(record, api))
        except ValueError as error:
            _report_unreadable(diagnostics, record_id, error)
            continue
        scope[record_id.replace("-", "_")] = record_dot
        scope[record_id] = record_dot

    # 5. Project level mass totals (single source of truth from mass_balance)
    total_mass = resolve_aircraft_total_mass_g(p_dict)
    scope["total_mass"] = total_mass
    scope["mtow"] = total_mass

    return scope


def build_universal_scope_with_diagnostics(
    project_data: dict[str, Any] | Any,
    api: Any | None = None,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Build the universal evaluation scope and return its diagnostics: global
    parameters that do not resolve, and components and records whose values cannot
    be read."""
    from setuav_studio.model.parameter import ParameterResolver
    from setuav_studio.project.document import ProjectDocument

    raw_data = project_data.data if isinstance(project_data, ProjectDocument) else project_data
    p_dict: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}

    diagnostics: list[dict[str, str]] = []
    scope = build_project_base_scope(p_dict, api=api, diagnostics=diagnostics)

    resolver = ParameterResolver()
    raw_params = p_dict.get("parameters", {})
    if isinstance(raw_params, dict):
        resolution = resolver.resolve_all(raw_params, base_scope=scope)
        resolved_params = resolution.values
        diagnostics += resolution.diagnostics
    else:
        resolved_params = {}

    for k, v in resolved_params.items():
        clean_k = k.replace("-", "_")
        scope[k] = v
        if clean_k != k:
            scope[clean_k] = v

    return scope, diagnostics


def build_universal_scope(
    project_data: dict[str, Any] | Any,
    api: Any | None = None,
) -> dict[str, Any]:
    """Build the universal evaluation scope containing resolved parameters, models, and extensions."""
    scope, _ = build_universal_scope_with_diagnostics(project_data, api=api)
    return scope


def record_parameters_with_defaults(
    record: Mapping[str, Any], api: Any | None = None
) -> dict[str, Any]:
    """Copy of ``record['parameters']`` overlaid with declared field defaults when ``api`` is given.

    @throws ValueError The record holds data its type cannot read.
    """
    raw = record.get("parameters")
    params = deepcopy(raw) if isinstance(raw, dict) else {}
    record_fields: Any = getattr(api, "record_fields", None) if api is not None else None
    if callable(record_fields):
        fields: Any = record_fields(record)
        for field in fields:
            field.read(params)
            node = field.container(params)
            missing = node is None or field.location[-1] not in node
            if missing and field.default is not None:
                field.write(params, deepcopy(field.default))
    return params


def project_records(project_data: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The records of ``project_data`` that formulas can name: those with an id and
    parameters."""
    records = project_data.get("records")
    return [
        record
        for record in (records if isinstance(records, list) else [])
        if isinstance(record, dict)
        and record.get("id")
        and isinstance(record.get("parameters"), dict)
    ]


def extension_features(components: Any) -> list[tuple[str, dict[str, Any]]]:
    """Plugin features stored on components, as ``(component_id, feature)`` pairs.

    A plugin keeps them in ``component["extensions"][<namespace>]["features"]``, a list
    of mappings with an ``id`` and their ``parameters``.
    """
    found: list[tuple[str, dict[str, Any]]] = []
    for component in components if isinstance(components, list) else []:
        extensions = component.get("extensions") if isinstance(component, dict) else None
        if not isinstance(extensions, dict):
            continue
        for data in extensions.values():
            features = data.get("features") if isinstance(data, dict) else None
            for feature in features if isinstance(features, list) else []:
                if (
                    isinstance(feature, dict)
                    and feature.get("id")
                    and isinstance(feature.get("parameters"), dict)
                ):
                    found.append((str(component["id"]), feature))
    return found


__all__ = [
    "DotDict",
    "build_project_base_scope",
    "build_universal_scope",
    "build_universal_scope_with_diagnostics",
    "extension_alias",
    "extension_features",
    "project_records",
    "record_parameters_with_defaults",
    "to_dot_dict",
]
