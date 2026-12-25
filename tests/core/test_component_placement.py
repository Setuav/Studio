"""Where a component goes: what it attaches to, its anchor and its position."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from setuav_studio.api import (
    AttachmentAnchorContribution,
    ComponentTypeContribution,
    ParameterField,
    StudioAPI,
)
from setuav_studio.project import ProjectDocument


def _api() -> tuple[StudioAPI, ProjectDocument]:
    api = StudioAPI()
    api.register_component_type(ComponentTypeContribution("org.test:body", "Body"))
    api.register_component_type(
        ComponentTypeContribution("org.test:wing", "Wing", attachable_targets=("org.test:body",))
    )
    api.register_component_type(ComponentTypeContribution("org.test:flap", "Flap", subpart=True))
    api.register_component_type(
        ComponentTypeContribution("org.test:mass", "Mass", can_be_attach_target=False)
    )
    changed: list[tuple[str, Any]] = []
    api.register_attachment_anchor(
        AttachmentAnchorContribution(
            id="org.test:station",
            name="Station",
            target_type="org.test:body",
            fields=(
                ParameterField(
                    key="fraction", label="Fraction", default=0.5, min_value=0.0, max_value=1.0
                ),
                ParameterField(key="reach", label="Reach", quantity="length", unit="mm"),
            ),
            create_default=lambda: {"type": "org.test:station", "fraction": 0.5},
            resolve=lambda *_args: None,  # type: ignore[arg-type,return-value]
            on_field_changed=lambda _anchor, key, value: changed.append((key, value)),
        )
    )
    api.changed = changed  # type: ignore[attr-defined]
    project = ProjectDocument(
        Path("plane.suav"),
        {
            "components": [
                {"id": "body", "name": "Body", "type": "org.test:body"},
                {"id": "wing", "name": "Wing", "type": "org.test:wing", "attach_to": "body"},
                {"id": "flap", "name": "Flap", "type": "org.test:flap", "attach_to": "wing"},
                {"id": "mass", "name": "Mass", "type": "org.test:mass"},
                {"id": "pod", "name": "Pod", "type": "org.test:body"},
            ]
        },
    )
    api._host.set_project(project)
    return api, project


def _get(project: ProjectDocument, component_id: str) -> dict[str, Any]:
    component = project.get_component(component_id)
    assert component is not None
    return component


def test_a_component_attaches_only_where_the_types_allow() -> None:
    api, project = _api()
    body, wing, flap, pod = (_get(project, i) for i in ("body", "wing", "flap", "pod"))

    assert api.attach_targets(wing) == ("body", "pod")
    assert api.attach_targets(pod) == ("body", "wing"), "not a mass or a subpart"
    assert api.attach_targets(body) == ("pod",), "not the wing on it"
    assert api.attach_targets(flap) == ()
    with pytest.raises(ValueError, match="stays on the component it is part of"):
        api.attach_component(flap, "body", preserve_world_transform=True)
    with pytest.raises(ValueError, match="Nothing attaches to a Mass"):
        api.attach_component(pod, "mass", preserve_world_transform=True)
    with pytest.raises(ValueError, match="Nothing attaches to a Flap"):
        api.attach_component(wing, "flap", preserve_world_transform=True)
    with pytest.raises(ValueError, match="cycle"):
        api.attach_component(body, "wing", preserve_world_transform=True)
    api.attach_component(wing, "pod", preserve_world_transform=True)
    assert wing["attach_to"] == "pod"


def test_an_anchor_places_a_component_on_its_target() -> None:
    api, project = _api()
    wing = _get(project, "wing")

    assert [a.id for a in api.component_anchors(wing)] == ["org.test:station"]
    assert api.component_anchor(wing) == (None, None)
    api.set_component_anchor(wing, "org.test:station")
    assert wing["anchor"] == {"type": "org.test:station", "fraction": 0.5}
    assert [f.key for f in api.anchor_fields(wing)] == ["fraction", "reach"]

    api.set_anchor_field(wing, "fraction", 0.25)
    assert (wing["anchor"]["fraction"], api.changed) == (0.25, [("fraction", 0.25)])  # type: ignore[attr-defined]
    with pytest.raises(ValueError):
        api.set_anchor_field(wing, "fraction", 2.0)
    with pytest.raises(KeyError):
        api.set_anchor_field(wing, "eta", 0.1)
    with pytest.raises(ValueError, match="cannot take the anchor"):
        api.set_component_anchor(wing, "org.test:other")
    api.set_component_anchor(wing, None)
    assert "anchor" not in wing


def test_an_anchor_field_formula_is_written_as_the_editors_show_it() -> None:
    api, project = _api()
    wing = _get(project, "wing")
    pod = _get(project, "pod")
    pod.update({"name": "Nacelle", "mass": 300.0})
    api.set_component_anchor(wing, "org.test:station")

    api.set_anchor_field(wing, "fraction", 0.3, formula="=nacelle.mass / 1000")

    assert wing["anchor"]["_expressions"] == {"fraction": "=pod.mass / 1000"}
    assert api.anchor_field_formula(wing, "fraction") == "=nacelle.mass / 1000"
    api.set_anchor_field(wing, "fraction", 0.25)
    assert api.anchor_field_formula(wing, "fraction") is None


def test_an_anchor_field_formula_outside_its_limits_or_of_another_quantity_is_reported() -> None:
    api, project = _api()
    wing = _get(project, "wing")
    _get(project, "pod")["mass"] = 300.0
    api.set_component_anchor(wing, "org.test:station")

    def warnings() -> list[tuple[str, str | None]]:
        return [(d["message"], d.get("severity")) for d in api.expression_diagnostics]

    api.set_anchor_field(wing, "fraction", 1.5, formula="=1.5")
    assert wing["anchor"]["fraction"] == 1.5
    assert warnings() == [("Fraction is at most 1, not 1.5", "warning")]
    (diagnostic,) = api.expression_diagnostics
    assert (diagnostic["component_id"], diagnostic["path"]) == ("wing", "anchor.fraction")

    api.set_anchor_field(wing, "fraction", 0.5)
    api.set_anchor_field(wing, "reach", 30.0, formula="=pod.mass / 10")
    assert wing["anchor"]["reach"] == 30.0
    assert warnings() == [("The formula gives g, but the value here is in mm.", "warning")]


def test_a_component_is_placed_by_its_position_or_its_anchors_offset() -> None:
    api, project = _api()
    pod, wing = _get(project, "pod"), _get(project, "wing")

    api.place_component(pod, position={"x": 100, "z": -5.5}, rotation={"yaw": 90})
    assert pod["transform"] == {"position": {"x": 100.0, "z": -5.5}, "rotation": {"yaw": 90.0}}
    api.set_component_anchor(wing, "org.test:station")
    with pytest.raises(ValueError, match="placed by no anchor"):
        api.place_component(pod, offset={"x": 1.0})
    with pytest.raises(ValueError, match="placed by its anchor"):
        api.place_component(wing, position={"y": 20.0})
    api.place_component(wing, offset={"y": 20.0})
    assert wing["anchor"]["offset"] == {"y": 20.0}
    with pytest.raises(ValueError, match="Unknown position axis"):
        api.place_component(pod, position={"w": 1.0})
    with pytest.raises(ValueError, match="Position X is at most 100000"):
        api.place_component(pod, position={"x": 1e9})
    with pytest.raises(ValueError, match="takes a number"):
        api.place_component(pod, rotation={"roll": "90"})  # type: ignore[dict-item]
    api.undo()
    assert wing["anchor"].get("offset", {}).get("y", 0.0) == 0.0, "one undo step"


def test_where_a_component_sits_is_set_through_its_fields() -> None:
    api, project = _api()
    wing = _get(project, "wing")

    api.set_field(wing, "position_x", 120.0)
    api.set_field(wing, "rotation_pitch", formula="= 1 + 2")
    assert wing["transform"]["position"]["x"] == 120.0
    assert (api.get_field(wing, "rotation_pitch"), api.field_formula(wing, "rotation_pitch")) == (
        3.0,
        "= 1 + 2",
    )
    with pytest.raises(ValueError, match="at most 360"):
        api.set_field(wing, "rotation_yaw", 400.0)
    with pytest.raises(ValueError, match="Position Y is at most 100000 mm, not 1e\\+09 mm"):
        api.set_field(wing, "position_y", 1e9)
    with pytest.raises(ValueError, match="Position Y is at least -100000 mm"):
        api.set_field(wing, "position_y", -1e9)
    api.undo()
    assert api.get_field(wing, "rotation_pitch") == 0.0
    assert "position_x" in [f.key for f in api.fields(wing)]


def test_a_component_placed_at_an_anchor_sets_its_offset_from_it() -> None:
    api, project = _api()
    wing = _get(project, "wing")
    api.set_component_anchor(wing, "org.test:station")

    api.set_field(wing, "offset_x", 15.0)

    assert wing["anchor"]["offset"]["x"] == 15.0
    assert api.get_field(wing, "offset_x") == 15.0
    with pytest.raises(ValueError, match="read-only"):
        api.set_field(wing, "position_x", 15.0)
    api.set_component_anchor(wing, None)
    assert "offset_x" not in [f.key for f in api.fields(wing)]


def test_a_component_s_mass_properties_are_fields() -> None:
    api, project = _api()
    wing = _get(project, "wing")
    wing["envelope"] = {"offset_mm": {"x": 40.0, "y": 0.0, "z": 0.0}}

    assert api.get_field(wing, "cg_x") == 40.0, "from the envelope until declared"
    api.set_field(wing, "mass", 250.0)
    api.set_field(wing, "cg_x", 55.0)
    api.set_field(wing, "inertia_ixx", formula="= 0.5 / 1000")
    assert (wing["mass"], wing["local_cg_mm"], api.get_field(wing, "inertia_ixx")) == (
        250.0,
        {"x": 55.0},
        0.0005,
    )
    with pytest.raises(ValueError, match="at least 0"):
        api.set_field(wing, "mass", -1.0)
    with pytest.raises(ValueError, match="at least 0"):
        api.set_field(wing, "inertia_iyy", -1.0)


def test_a_mass_that_follows_from_the_parameters_is_not_set() -> None:
    api, project = _api()
    api.register_component_type(
        ComponentTypeContribution("org.test:battery", "Battery", derived_mass=True)
    )
    battery = {"id": "battery", "name": "Battery", "type": "org.test:battery", "mass": 300.0}
    project.data["components"].append(battery)

    with pytest.raises(ValueError, match="not set directly"):
        api.set_field(battery, "mass", 10.0)


def test_an_envelope_given_by_hand_is_set_through_its_fields() -> None:
    api, project = _api()
    wing = _get(project, "wing")

    api.set_field(wing, "envelope_size_x", 100.0)
    api.set_field(wing, "envelope_size_y", 20.0)
    api.set_field(wing, "envelope_size_z", 10.0)
    assert wing["envelope"]["volume_mm3"] == 20000.0, "its volume follows"
    api.set_field(wing, "envelope_shape", "cylinder")
    api.set_field(wing, "envelope_axis", "y")
    assert (api.get_field(wing, "envelope_shape"), wing["envelope"]["axis"]) == ("cylinder", "y")
    with pytest.raises(ValueError, match="does not take a formula"):
        api.set_field(wing, "envelope_size_x", formula="= 2 * 3")
    with pytest.raises(ValueError, match="at least 0"):
        api.set_field(wing, "envelope_size_x", -1.0)


def test_an_envelope_from_the_geometry_is_read_only() -> None:
    api, project = _api()
    wing = _get(project, "wing")
    wing["envelope"] = {"shape": "loft", "size_mm": {"x": 1.0}, "sections": [{"shape": "box"}]}

    assert api.get_field(wing, "envelope_size_x") == 1.0
    with pytest.raises(ValueError, match="not set directly"):
        api.set_field(wing, "envelope_size_x", 5.0)
