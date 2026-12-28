"""The fields Studio gives components of every type: symmetry, mass and envelope."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .contributions import ParameterField
from .types import TypesAPI

_CG = {"x": "CG X", "y": "CG Y", "z": "CG Z"}
_ENVELOPE = {
    "size_x": "Envelope Size X",
    "size_y": "Envelope Size Y",
    "size_z": "Envelope Size Z",
    "offset_x": "Envelope Offset X",
    "offset_y": "Envelope Offset Y",
    "offset_z": "Envelope Offset Z",
}


class CommonFieldsAPI(TypesAPI):
    """Symmetry, mass and envelope, by the component's type."""

    def mirror_plane(self, component: Mapping[str, Any]) -> str | None:
        """The plane of the vehicle ``component`` mirrors across, ``"XZ"``, ``"XY"`` or
        ``"YZ"``, its own or the one of what it attaches to; None when it is single
        (``setuav_studio.model.mirror``)."""
        from setuav_studio.model.mirror import mirror_plane

        return mirror_plane(component, self._components_by_id())

    def mirror_fields(self, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The Symmetry of a component whose type mirrors, or that mirrors with what it
        attaches to: single or a plane of the vehicle, read-only when inherited."""
        from setuav_studio.model.mirror import (
            PLANE_OPTIONS,
            inherited_owner,
            mirror_plane,
            plane_conflict,
        )

        components = self._components_by_id()
        owner = inherited_owner(component, components)
        contribution = self._component_types.get(str(component.get("type") or ""))
        if owner is None and (contribution is None or not contribution.mirrors):
            return ()

        def measure(item: Mapping[str, Any], by_id: Mapping[str, Mapping[str, Any]]) -> str:
            return mirror_plane(item, by_id) or ""

        def apply(item: dict[str, Any], value: Any, by_id: Mapping[str, Any]) -> None:
            plane = value or None
            if (error := plane_conflict(item, plane, by_id)) is not None:
                raise ValueError(error)
            if plane is None:
                item.pop("mirror", None)
            else:
                item["mirror"] = plane

        return (
            ParameterField(
                key="mirror",
                label="Symmetry",
                tooltip=(
                    "Mirrors with what it attaches to"
                    if owner is not None
                    else "Mirror the component across a plane of the vehicle through its origin"
                ),
                field_type=str,
                default="",
                options=PLANE_OPTIONS,
                allow_formula=False,
                path="mirror",
                in_parameters=False,
                readonly=owner is not None,
                measure=measure,
                apply=apply,
            ),
        )

    def mass_fields(self, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """``component``'s mass in g, read-only when it follows from its parameters,
        and its local center of gravity in mm and inertia in kg·m²: those it does not
        declare follow from its envelope."""
        from setuav_studio.utilities.mass_balance import (
            resolve_component_local_cg,
            resolve_component_local_inertia,
        )

        contribution = self._component_types.get(str(component.get("type") or ""))

        def declare(group: str, key: str) -> Callable[[dict[str, Any], Any, Any], None]:
            return lambda item, value, _components: item.setdefault(group, {}).update({key: value})

        mass = ParameterField(
            key="mass",
            label="Mass",
            unit="g",
            quantity="mass",
            min_value=0.0,
            decimals=3,
            readonly=contribution is not None and contribution.derived_mass,
            in_parameters=False,
        )
        cg = tuple(
            ParameterField(
                key=f"cg_{axis}",
                label=_CG[axis],
                unit="mm",
                quantity="length",
                decimals=3,
                path=f"local_cg_mm.{axis}",
                in_parameters=False,
                measure=lambda item, _components, i=index: resolve_component_local_cg(dict(item))[
                    i
                ],
                apply=declare("local_cg_mm", axis),
            )
            for index, axis in enumerate(("x", "y", "z"))
        )
        inertia = tuple(
            ParameterField(
                key=f"inertia_{key}",
                label=key.upper(),
                unit="kg·m²",
                quantity="inertia",
                min_value=0.0 if key in ("ixx", "iyy", "izz") else None,
                decimals=8,
                path=f"inertia_kg_m2.{key}",
                in_parameters=False,
                measure=lambda item, _components, k=key: getattr(
                    resolve_component_local_inertia(
                        dict(item), float(item.get("mass") or 0.0) / 1000.0
                    ),
                    k,
                ),
                apply=declare("inertia_kg_m2", key),
            )
            for key in ("ixx", "iyy", "izz", "ixy", "ixz", "iyz")
        )
        return (mass, *cg, *inertia)

    def envelope_fields(self, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The envelope ``component`` is given by hand: its shape, a cylinder's axis,
        its size and offset in mm, numbers only, as its volume and inertia follow
        from them; read-only when the envelope comes from its geometry, all but the
        offset when its type derives its shape and size."""
        from setuav_studio.utilities.envelope import (
            is_geometry_envelope,
            resolve_component_envelope,
            resolve_envelope_definition,
        )

        stored = component.get("envelope")
        derived = isinstance(stored, dict) and is_geometry_envelope(stored)
        contribution = self._component_types.get(str(component.get("type") or ""))
        sized = contribution.derived_envelope if contribution is not None else None
        size_derived = derived or (sized is not None and sized(component))

        def current(item: Mapping[str, Any]) -> dict[str, Any]:
            return resolve_component_envelope(dict(item))

        def setter(*keys: str) -> Callable[[dict[str, Any], Any, Any], None]:
            def apply(item: dict[str, Any], value: Any, _components: Any) -> None:
                envelope = current(item)
                definition: dict[str, Any] = {
                    "shape": envelope.get("shape", "box"),
                    "size_mm": dict(envelope.get("size_mm") or {}),
                    "offset_mm": dict(envelope.get("offset_mm") or {}),
                    "axis": envelope.get("axis", "x"),
                }
                node = definition
                for key in keys[:-1]:
                    node = node[key]
                node[keys[-1]] = value
                if definition["shape"] != "cylinder":
                    del definition["axis"]
                item["envelope"] = resolve_envelope_definition(definition)

            return apply

        def reader(*keys: str) -> Callable[[Mapping[str, Any], Any], Any]:
            def measure(item: Mapping[str, Any], _components: Any) -> Any:
                node: Any = current(item)
                for key in keys:
                    node = node.get(key) if isinstance(node, Mapping) else None
                return node

            return measure

        choices = (
            ParameterField(
                key="envelope_shape",
                label="Envelope Shape",
                field_type=str,
                default="box",
                options=(("box", "Box"), ("cylinder", "Cylinder"), ("sphere", "Sphere")),
                allow_formula=False,
                readonly=size_derived,
                measure=reader("shape"),
                apply=setter("shape"),
            ),
            ParameterField(
                key="envelope_axis",
                label="Cylinder Axis",
                field_type=str,
                default="x",
                options=(("x", "X"), ("y", "Y"), ("z", "Z")),
                allow_formula=False,
                readonly=size_derived,
                measure=lambda item, _components: current(item).get("axis", "x"),
                apply=setter("axis"),
            ),
        )
        vectors = tuple(
            ParameterField(
                key=f"envelope_{name}_{axis}",
                label=_ENVELOPE[f"{name}_{axis}"],
                unit="mm",
                quantity="length",
                min_value=0.0 if name == "size" else None,
                decimals=3,
                allow_formula=False,
                readonly=size_derived if name == "size" else derived,
                measure=reader(f"{name}_mm", axis),
                apply=setter(f"{name}_mm", axis),
            )
            for name in ("size", "offset")
            for axis in ("x", "y", "z")
        )
        return choices + vectors

    def get_aircraft_mass_properties(self) -> Any:
        """Calculate and return aggregate aircraft mass, center of gravity, and inertia tensor."""
        if self._project is None:
            from setuav_studio.model.mass import InertiaTensor, MassProperties

            return MassProperties(
                mass_kg=0.0,
                cg_body_m=(0.0, 0.0, 0.0),
                inertia_cg_kg_m2=InertiaTensor(),
            )
        return self._project.mass_properties
