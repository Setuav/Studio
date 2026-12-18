"""The project's components: listing, adding, removing, attaching and placing them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from setuav_studio.api.contributions import OperationContribution, ParameterField

from ..errors import CONFLICT, INVALID_VALUE, OperationError, api_errors

if TYPE_CHECKING:
    from ..names import Item
    from ..session import Session


def _text(key: str, label: str, *, optional: bool = False) -> ParameterField:
    return ParameterField(
        key=key,
        label=label,
        field_type=str,
        default=None if optional else "",
        optional=optional,
        allow_formula=False,
    )


_COMPONENT = _text("component", "Component")


def _symbol(session: Session, component_id: str | None) -> str | None:
    """The name ``component_id``'s component goes by, or None."""
    if not component_id:
        return None
    for item in session.names.items():
        if item.kind == "component" and item.id == component_id:
            return item.name
    return component_id


def _summary(session: Session, component: dict[str, Any]) -> dict[str, Any]:
    api = session.api
    type_id = str(component.get("type") or "")
    contribution = api.get_component_type(type_id)
    return {
        "name": _symbol(session, str(component.get("id") or "")),
        "id": component.get("id"),
        "label": component.get("name"),
        "type": type_id,
        "subpart": bool(contribution and contribution.subpart),
        "attach_to": _symbol(session, component.get("attach_to")),
    }


def _list(session: Session, inputs: dict[str, Any]) -> list[dict[str, Any]]:
    project = session.require_project()
    return [
        _summary(session, c)
        for c in project.data.get("components") or ()
        if isinstance(c, dict)
        and c.get("id")
        and (not inputs["type"] or c.get("type") == inputs["type"])
    ]


def _get(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    from setuav_studio.utilities.transform import get_local_transform

    api = session.api
    component = session.names.component(inputs["component"]).data
    component_id = str(component["id"])
    contribution = api.get_component_type(str(component.get("type") or ""))
    (x, y, z), (roll, pitch, yaw) = get_local_transform(component)
    anchor_contribution, anchor = api.component_anchor(component)
    components = [
        c for c in session.require_project().data.get("components") or () if isinstance(c, dict)
    ]
    return {
        **_summary(session, component),
        "mass": component.get("mass"),
        "mass_derived": bool(contribution and contribution.derived_mass),
        "color": component.get("color"),
        "position": {"x": x, "y": y, "z": z},
        "rotation": {"roll": roll, "pitch": pitch, "yaw": yaw},
        "anchor": (
            None
            if anchor_contribution is None or anchor is None
            else {
                "type": anchor_contribution.id,
                "name": anchor_contribution.name,
                "values": {f.key: anchor.get(f.key) for f in api.anchor_fields(component)},
            }
        ),
        "anchors": [a.id for a in api.component_anchors(component)],
        "attached": [
            _symbol(session, str(c["id"])) for c in components if c.get("attach_to") == component_id
        ],
        "records": [str(r.get("id")) for r in api.records(target=component_id)],
    }


def _add(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    api = session.api
    attach_to = session.names.component(inputs["attach_to"]).id if inputs["attach_to"] else None
    with api_errors():
        created = api.add_component(inputs["type"], attach_to, name=inputs["name"])
    return _summary(session, created)


def _remove(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    api = session.api
    item = session.names.component(inputs["component"])
    names = {i.id: i.name for i in session.names.items() if i.kind == "component"}
    removed = api.component_deletion_scope([item.id])
    api.delete_components([item.id], f"Delete {item.data.get('name') or item.name}")
    return {"removed": sorted(names.get(i, i) for i in removed)}


def _attach(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    api = session.api
    item = session.names.component(inputs["component"])
    target = session.names.component(inputs["to"]).id if inputs["to"] else None
    with api_errors():
        api.attach_component(item.data, target, preserve_world_transform=inputs["keep_position"])
    return _get(session, {"component": "#" + item.id})


def _place(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    api = session.api
    item = session.names.component(inputs["component"])
    if inputs["anchor"] is not None:
        with api_errors():
            api.set_component_anchor(item.data, inputs["anchor"] or None)
    for key, value in (inputs["anchor_values"] or {}).items():
        with api_errors():
            api.set_anchor_field(item.data, str(key), value)
    if inputs["position"] or inputs["rotation"]:
        with api_errors():
            api.place_component(item.data, inputs["position"], inputs["rotation"])
    return _get(session, {"component": "#" + item.id})


def _update(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    api = session.api
    item = _component_for_update(session, inputs)
    component = item.data
    name = inputs["name"]
    if name is not None:
        name = name.strip()
        if not name:
            raise OperationError(INVALID_VALUE, "A component's name cannot be empty")
        taken = {
            str(c.get("name") or "")
            for c in session.require_project().data.get("components") or ()
            if isinstance(c, dict) and c is not component
        }
        if name in taken:
            raise OperationError(CONFLICT, f"Another component is named {name!r}")
        api.edit_component(
            component,
            f"Rename {component.get('name')} to {name}",
            lambda: component.update(name=name),
        )
    if inputs["mass"] is not None:
        from setuav_studio.model.expression import set_expression

        mass = inputs["mass"]

        def set_mass() -> None:
            component["mass"] = mass
            set_expression(component, "mass", None)

        api.edit_component(component, "Change component mass", set_mass)
    if inputs["color"] is not None:
        with api_errors():
            api.set_component_color(item.id, inputs["color"] or None)
    return _get(session, {"component": "#" + item.id})


def _component_for_update(session: Session, inputs: dict[str, Any]) -> Item:
    item = session.names.component(inputs["component"])
    contribution = session.api.get_component_type(str(item.data.get("type") or ""))
    if inputs["mass"] is not None and contribution is not None and contribution.derived_mass:
        raise OperationError(INVALID_VALUE, f"{item.name}'s mass follows from its parameters")
    return item


OPERATIONS = (
    OperationContribution(
        "component.list",
        "List Components",
        "The project's components, or those of `type`: the name formulas use, the id, "
        "the label shown, the type and what each is attached to.",
        _list,
        inputs=(_text("type", "Type", optional=True),),
    ),
    OperationContribution(
        "component.get",
        "Get Component",
        "A component's placement, mass (g), color, anchor, the components attached to "
        "it and its records. Its fields come from field.list.",
        _get,
        inputs=(_COMPONENT,),
    ),
    OperationContribution(
        "component.add",
        "Add Component",
        "Add a component of `type` as the toolbar does, attached to `attach_to` or where "
        "its type puts it; a subpart needs `attach_to`. `name` is the label, numbered "
        "when taken.",
        _add,
        inputs=(
            _text("type", "Type"),
            _text("attach_to", "Attach To", optional=True),
            _text("name", "Name", optional=True),
        ),
        mutates=True,
    ),
    OperationContribution(
        "component.remove",
        "Remove Component",
        "Remove a component with its subparts and records; what was attached to it "
        "stays where it is, on the vehicle.",
        _remove,
        inputs=(_COMPONENT,),
        mutates=True,
    ),
    OperationContribution(
        "component.attach",
        "Attach Component",
        "Attach a component to `to`, or to the vehicle when it is not given. With "
        "`keep_position` (the default) it stays where it is; else it keeps its numbers "
        "and moves with its new frame. Its anchor is cleared.",
        _attach,
        inputs=(
            _COMPONENT,
            _text("to", "To", optional=True),
            ParameterField(
                key="keep_position",
                label="Keep Position",
                field_type=bool,
                default=True,
                optional=True,
            ),
        ),
        mutates=True,
    ),
    OperationContribution(
        "component.place",
        "Place Component",
        "Place a component: `anchor` picks one of its anchors by id ('' for none), "
        "`anchor_values` sets the anchor's fields, `position` (mm; the anchor's offset "
        "when anchored) and `rotation` (degrees) set the axes given.",
        _place,
        inputs=(
            _COMPONENT,
            _text("anchor", "Anchor", optional=True),
            ParameterField(
                key="anchor_values",
                label="Anchor Values",
                field_type=dict,
                default=None,
                optional=True,
                allow_formula=False,
            ),
            ParameterField(
                key="position",
                label="Position",
                field_type=dict,
                default=None,
                optional=True,
                allow_formula=False,
            ),
            ParameterField(
                key="rotation",
                label="Rotation",
                field_type=dict,
                default=None,
                optional=True,
                allow_formula=False,
            ),
        ),
        mutates=True,
    ),
    OperationContribution(
        "component.update",
        "Update Component",
        "Rename a component, set its mass (g) unless it follows from its parameters, or "
        "its #RRGGBB color ('' for the default).",
        _update,
        inputs=(
            _COMPONENT,
            _text("name", "Name", optional=True),
            ParameterField(
                key="mass",
                label="Mass",
                unit="g",
                quantity="mass",
                default=None,
                min_value=0.0,
                optional=True,
                allow_formula=False,
            ),
            _text("color", "Color", optional=True),
        ),
        mutates=True,
    ),
)

__all__ = ["OPERATIONS"]
