"""Where a component goes: what it attaches to, its anchor and its transform."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .contributions import AttachmentAnchorContribution, ComponentTypeContribution, ParameterField
from .editing import EditingAPI

# How far from its frame's origin a component is placed at most, along each axis: far
# beyond any aircraft, and near enough that a slip of the keys does not have plugins
# cut a wing root of kilometres into parts.
_MAX_POSITION_MM = 100_000.0
_PLACES = {
    "offset_x": "Offset X",
    "offset_y": "Offset Y",
    "offset_z": "Offset Z",
    "position_x": "Position X",
    "position_y": "Position Y",
    "position_z": "Position Z",
}
_ROTATIONS = {"roll": "Rotation Roll", "pitch": "Rotation Pitch", "yaw": "Rotation Yaw"}


class PlacementAPI(EditingAPI):
    """Attachment, anchors and transforms."""

    def __init__(self) -> None:
        super().__init__()
        self._attachment_anchors: dict[str, AttachmentAnchorContribution] = {}

    def register_attachment_anchor(self, contribution: AttachmentAnchorContribution) -> None:
        """Register a parametric attachment anchor type contributed by a plugin."""
        if contribution.id in self._attachment_anchors:
            raise ValueError(f"An attachment anchor is already registered for: {contribution.id}")
        self._attachment_anchors[contribution.id] = contribution
        self._track_entry(
            self._attachment_anchors,
            contribution.id,
            contribution,
            self._remove_attachment_anchor,
        )

    def _remove_attachment_anchor(self, anchor_id: str) -> None:
        """Unregister an attachment anchor type by ID."""
        self._attachment_anchors.pop(anchor_id, None)

    def attachment_anchor(self, anchor_id: str) -> AttachmentAnchorContribution | None:
        """Return the registered attachment anchor with ``anchor_id``, or None."""
        return self._attachment_anchors.get(anchor_id)

    def attachment_anchors_for(self, target_type: str) -> tuple[AttachmentAnchorContribution, ...]:
        """Return all registered attachment anchors targeting ``target_type``."""
        if not target_type:
            return ()
        return tuple(
            anchor
            for anchor in self._attachment_anchors.values()
            if anchor.target_type == target_type
        )

    def attach_component(
        self,
        component: dict[str, Any],
        target_id: str | None,
        *,
        preserve_world_transform: bool,
        description: str | None = None,
    ) -> None:
        """Attach a component to another component, or to the vehicle, with undo support.

        @param component The component to attach.
        @param target_id The component to attach to, or None for the vehicle.
        @param preserve_world_transform When True, recomputes the component's position
            and rotation relative to the new target so it stays where it is; when False,
            keeps them, so the component moves with the target's frame.
        @param description Custom undo description, or None for automatic description.
        """
        from setuav_studio.utilities.transform import attach_component

        if self._project is None:
            raise RuntimeError("No project is open.")
        if target_id != (component.get("attach_to") or None):
            contribution = self._component_types.get(str(component.get("type", "")))
            if contribution is not None and contribution.subpart:
                raise ValueError(f"A {contribution.name} stays on the component it is part of")
            if target_id is not None:
                target = self._project.get_component(target_id)
                if contribution is not None and target is not None:
                    self._check_attachment(contribution, target)

        comp_name = str(component.get("name") or component.get("id") or "component")
        cmd_desc = description or f"Attach {comp_name} to {target_id or 'Vehicle'}"

        def change() -> None:
            attach_component(
                component,
                target_id,
                self._project,
                preserve_world_transform=preserve_world_transform,
            )

        self.edit_component(component, cmd_desc, change)

    def attach_targets(self, component: Mapping[str, Any]) -> tuple[str, ...]:
        """The ids of the components ``component`` can attach to now: not itself or
        what is attached to it, and only what its type and theirs allow; none for a
        subpart, which stays on its owner."""
        from setuav_studio.utilities.transform import attached_component_ids, components_by_id

        project = self._project
        contribution = self._component_types.get(str(component.get("type", "")))
        if project is None or (contribution is not None and contribution.subpart):
            return ()
        components = components_by_id(project)
        component_id = str(component.get("id") or "")
        excluded = {component_id} | attached_component_ids(component_id, components)
        targets: list[str] = []
        for other_id, other in components.items():
            if other_id in excluded:
                continue
            if contribution is not None:
                try:
                    self._check_attachment(contribution, other)
                except ValueError:
                    continue
            elif other.get("type") in self.subpart_types:
                continue
            targets.append(other_id)
        return tuple(targets)

    def _check_attachment(
        self, contribution: ComponentTypeContribution, target: Mapping[str, Any]
    ) -> None:
        """Raise ValueError when a component of ``contribution`` cannot attach to ``target``."""
        target_type = str(target.get("type", ""))
        target_contribution = self._component_types.get(target_type)
        label = target_contribution.name if target_contribution else target_type
        if target_contribution is not None and not target_contribution.can_be_attach_target:
            raise ValueError(f"Nothing attaches to a {label}")
        if target_contribution is not None and target_contribution.subpart:
            raise ValueError(f"Nothing attaches to a {label}, a part of another component")
        allowed = contribution.attachable_targets
        if allowed is not None and target_type not in allowed:
            raise ValueError(f"A {contribution.name} does not attach to a {label}")

    def component_anchors(
        self, component: Mapping[str, Any]
    ) -> tuple[AttachmentAnchorContribution, ...]:
        """The anchors ``component`` can take on what it is attached to; none for a
        subpart or a component on the vehicle."""
        project = self._project
        if project is None or component.get("type") in self.subpart_types:
            return ()
        target_id = str(component.get("attach_to") or "")
        target = project.get_component(target_id) if target_id else None
        if target is None:
            return ()
        comp_type = str(component.get("type") or "")
        components = self._components_by_id()
        return tuple(
            anchor
            for anchor in self.attachment_anchors_for(str(target.get("type") or ""))
            if (anchor.component_types is None or comp_type in anchor.component_types)
            and (anchor.available_when is None or anchor.available_when(target, components))
        )

    def component_anchor(
        self, component: Mapping[str, Any]
    ) -> tuple[AttachmentAnchorContribution | None, dict[str, Any] | None]:
        """The anchor ``component`` is placed by, and its data; (None, None) when it
        is placed by its position."""
        raw = component.get("anchor")
        if not isinstance(raw, dict):
            return None, None
        anchor_id = str(raw.get("type") or "")
        for contribution in self.component_anchors(component):
            if contribution.id == anchor_id:
                return contribution, raw
        return None, None

    def set_component_anchor(self, component: dict[str, Any], anchor_id: str | None) -> None:
        """Place ``component`` by the anchor ``anchor_id`` with its defaults, or by its
        position when None, as one undoable edit.

        @throws ValueError ``component`` cannot take that anchor.
        """
        contribution = None
        if anchor_id is not None:
            contribution = next(
                (a for a in self.component_anchors(component) if a.id == anchor_id), None
            )
            if contribution is None:
                raise ValueError(
                    f"{component.get('name') or component.get('id')} cannot take the anchor {anchor_id!r}"
                )
        comp_contribution = self._component_types.get(str(component.get("type") or ""))
        name = str(component.get("name") or component.get("id") or "component")

        def change() -> None:
            if contribution is None:
                component.pop("anchor", None)
            else:
                component["anchor"] = contribution.create_default()
            if comp_contribution is not None and comp_contribution.on_anchor_changed is not None:
                comp_contribution.on_anchor_changed(component, anchor_id)

        label = contribution.name if contribution is not None else "Position"
        self.edit_component(component, f"Set {name} anchor to {label}", change)

    def anchor_fields(self, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The fields of the anchor ``component`` is placed by, with those its type
        adds; none without an anchor."""
        contribution, anchor = self.component_anchor(component)
        if contribution is None or anchor is None:
            return ()
        fields = contribution.fields
        base = fields(anchor) if callable(fields) else fields
        comp_contribution = self._component_types.get(str(component.get("type") or ""))
        if comp_contribution is not None and comp_contribution.anchor_fields is not None:
            extra = comp_contribution.anchor_fields(anchor, contribution.id)
            if extra:
                return (*base, *extra)
        return tuple(base)

    def _anchor_field(
        self, component: Mapping[str, Any], key: str
    ) -> tuple[AttachmentAnchorContribution, dict[str, Any], ParameterField]:
        contribution, anchor = self.component_anchor(component)
        field = next((f for f in self.anchor_fields(component) if f.key == key), None)
        if contribution is None or anchor is None or field is None:
            raise KeyError(
                f"{component.get('name') or component.get('id')} has no anchor field {key!r}"
            )
        return contribution, anchor, field

    def anchor_field_formula(self, component: Mapping[str, Any], key: str) -> str | None:
        """The formula of the field ``key`` of the anchor ``component`` is placed by,
        as the editors show it, with formula symbols; None when it holds a value.

        @throws KeyError The anchor has no such field, or there is no anchor.
        """
        from setuav_studio.model.expression import get_expression
        from setuav_studio.model.symbol import build_component_symbol_map

        _, anchor, _ = self._anchor_field(component, key)
        formula = get_expression(anchor, key)
        if formula is None or self._project is None:
            return formula
        return build_component_symbol_map(self._project.data).to_display(formula)

    def set_anchor_field(
        self, component: dict[str, Any], key: str, value: Any, *, formula: str | None = None
    ) -> None:
        """Set the field ``key`` of the anchor ``component`` is placed by to ``value``,
        as one undoable edit; ``formula`` is the formula it was evaluated from, as the
        editors show it, and None clears it.

        @throws KeyError The anchor has no such field, or there is no anchor.
        @throws ValueError The value is not one the field takes.
        """
        from setuav_studio.model.expression import set_expression
        from setuav_studio.model.symbol import build_component_symbol_map

        contribution, anchor, field = self._anchor_field(component, key)
        # A formula's value outside the limits is kept and reported, as ``set_field`` does.
        value = field.check(value, limits=formula is None)
        stored = formula
        if formula is not None and self._project is not None:
            stored = build_component_symbol_map(self._project.data).to_storage(formula)

        def change() -> None:
            anchor[key] = value
            set_expression(anchor, key, stored)
            if contribution.on_field_changed is not None:
                contribution.on_field_changed(anchor, key, value)

        self.edit_component(component, f"Change anchor {key}", change)

    def _apply_registered_anchor(
        self,
        component: dict[str, Any],
        by_id: dict[str, dict[str, Any]],
    ) -> None:
        anchor = component.get("anchor")
        if not isinstance(anchor, dict):
            return
        anchor_id = str(anchor.get("type") or "")
        if not anchor_id:
            return
        contrib = self._attachment_anchors.get(anchor_id)
        if contrib is None:
            return
        target_id = str(component.get("attach_to") or "")
        target = by_id.get(target_id) if target_id else None
        if target is None or str(target.get("type") or "") != contrib.target_type:
            return
        if (
            contrib.component_types is not None
            and str(component.get("type") or "") not in contrib.component_types
        ):
            return
        if contrib.available_when is not None and not contrib.available_when(target, by_id):
            return
        base = contrib.resolve(component, target, anchor, by_id)
        if base is None:
            return

        from setuav_studio.utilities.transform import anchor_offset

        offset = anchor_offset(anchor)
        ox, oy, oz = float(offset["x"]), float(offset["y"]), float(offset["z"])
        tf = component.setdefault("transform", {})
        if not isinstance(tf, dict):
            tf = {}
            component["transform"] = tf
        pos = tf.setdefault("position", {})
        if not isinstance(pos, dict):
            pos = {}
            tf["position"] = pos

        nx = round(base[0] + ox, 3)
        ny = round(base[1] + oy, 3)
        nz = round(base[2] + oz, 3)
        if pos.get("x") != nx or pos.get("y") != ny or pos.get("z") != nz:
            pos["x"] = nx
            pos["y"] = ny
            pos["z"] = nz
            pos.pop("_expressions", None)

    def transform_fields(self, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """Where ``component`` sits in the frame of what it is attached to: its position
        in mm and its rotation in degrees. One placed by an anchor is set by its offset
        from the anchor, in mm, and its position follows."""
        _, anchor = self.component_anchor(component)

        def distances(key: str, place: str, **extra: Any) -> list[ParameterField]:
            return [
                ParameterField(
                    key=f"{key}_{axis}",
                    label=_PLACES[f"{key}_{axis}"],
                    unit="mm",
                    quantity="length",
                    min_value=-_MAX_POSITION_MM,
                    max_value=_MAX_POSITION_MM,
                    decimals=3,
                    path=f"{place}.{axis}",
                    in_parameters=False,
                    **extra,
                )
                for axis in ("x", "y", "z")
            ]

        anchored = anchor is not None
        return (
            *(distances("offset", "anchor.offset") if anchored else ()),
            *distances("position", "transform.position", readonly=anchored),
            *(
                ParameterField(
                    key=f"rotation_{axis}",
                    label=_ROTATIONS[axis],
                    unit="°",
                    quantity="angle",
                    min_value=-360.0,
                    max_value=360.0,
                    decimals=3,
                    path=f"transform.rotation.{axis}",
                    in_parameters=False,
                )
                for axis in ("roll", "pitch", "yaw")
            ),
        )

    def place_component(
        self,
        component: dict[str, Any],
        position: Mapping[str, float] | None = None,
        rotation: Mapping[str, float] | None = None,
        offset: Mapping[str, float] | None = None,
    ) -> None:
        """Set ``component``'s position (mm), or its ``offset`` (mm) from the anchor it is
        placed by, and its rotation (degrees) by axis, as one undoable edit; a value
        clears the formula of its axis.

        @throws ValueError An axis is unknown, its value not one its field takes, or
            the component is placed by an anchor and has no position to set, or by none
            and has no offset.
        """
        from setuav_studio.model.expression import set_expression

        name = str(component.get("name") or component.get("id") or "component")
        fields = {field.key: field for field in self.transform_fields(component)}
        if offset and "offset_x" not in fields:
            raise ValueError(f"{name} is placed by no anchor to be offset from: set its position")
        if position and fields["position_x"].readonly:
            raise ValueError(f"{name} is placed by its anchor: set its offset from it")
        checked: list[tuple[ParameterField, float]] = []
        for kind, values in (("position", position), ("offset", offset), ("rotation", rotation)):
            for axis, value in (values or {}).items():
                field = fields.get(f"{kind}_{axis}")
                if field is None:
                    axes = "roll, pitch, yaw" if kind == "rotation" else "x, y, z"
                    raise ValueError(f"Unknown {kind} axis {axis!r}: expected {axes}")
                checked.append((field, field.check(value)))

        def change() -> None:
            for field, value in checked:
                set_expression(field.write(component, value), field.location[-1], None)

        self.edit_component(component, f"Edit transform of {name}", change)
