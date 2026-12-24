"""Records: plugin data about a component or the project, with fields, names and references."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from setuav_studio.api import (
    ComponentTypeContribution,
    ParameterField,
    RecordTypeContribution,
    StudioAPI,
    TableParameterField,
)
from setuav_studio.model import Component
from setuav_studio.plugin import PluginManager
from setuav_studio.project import ProjectDocument

_HINGE = RecordTypeContribution(
    id="org.test.tools:hinge",
    name="Hinge",
    fields=(
        ParameterField(
            key="pin_diameter", label="Pin Diameter", unit="mm", min_value=0.5, default=2.0
        ),
        ParameterField(
            key="partner",
            label="Partner",
            field_type=str,
            component_type="org.test:wing",
            default="",
        ),
    ),
    targets=("org.test:wing",),
)
_TOLERANCES = RecordTypeContribution(
    id="org.test.tools:tolerances",
    name="Tolerances",
    fields=(ParameterField(key="clearance", label="Clearance", unit="mm", default=0.2),),
    project_wide=True,
    single=True,
)


class _Tools:
    id = "org.test.tools"

    def activate(self, api: StudioAPI) -> None:
        api.register_record_type(_HINGE)
        api.register_record_type(_TOLERANCES)


def _studio() -> tuple[StudioAPI, PluginManager]:
    api = StudioAPI()
    for type_id in ("org.test:wing", "org.test:body"):
        api.register_component_type(ComponentTypeContribution(type_id, type_id.split(":")[1]))
    components = [
        {"id": "wing", "name": "Main Wing", "type": "org.test:wing"},
        {"id": "tail", "name": "Tail", "type": "org.test:wing"},
        {"id": "body", "name": "Body", "type": "org.test:body"},
    ]
    api._host.set_project(ProjectDocument(Path("r.suav"), {"components": components}))
    manager = PluginManager(api)
    manager.activate(_Tools())
    return api, manager


def test_a_record_is_added_about_a_component_and_written_through_its_fields() -> None:
    api, _manager = _studio()

    hinge = api.add_record("org.test.tools:hinge", "wing", parameters={"pin_diameter": 3.0})
    api.set_field(hinge, "pin_diameter", 4.0)

    assert hinge == {
        "id": "wing-hinge",
        "type": "org.test.tools:hinge",
        "target": "wing",
        "parameters": {"pin_diameter": 4.0},
    }
    assert api.records(target="wing") == [hinge]
    assert api.add_record("org.test.tools:hinge", "wing")["id"] == "wing-hinge-2"
    with pytest.raises(ValueError, match=r"at least 0\.5"):
        api.set_field(hinge, "pin_diameter", 0.1)
    api.undo()
    api.undo()
    (restored,) = api.records()
    assert api.get_field(restored, "pin_diameter") == 3.0
    assert api.add_record("org.test.tools:hinge", "tail", id="tail-hinge")["id"] == "tail-hinge"


def test_a_record_goes_only_where_its_type_allows() -> None:
    api, _manager = _studio()

    with pytest.raises(ValueError, match="cannot be on a body"):
        api.add_record("org.test.tools:hinge", "body")
    with pytest.raises(ValueError, match="needs a component"):
        api.add_record("org.test.tools:hinge")
    with pytest.raises(ValueError, match="about the project"):
        api.add_record("org.test.tools:tolerances", "wing")
    api.add_record("org.test.tools:tolerances")
    with pytest.raises(ValueError, match="already has a Tolerances"):
        api.add_record("org.test.tools:tolerances")
    with pytest.raises(ValueError, match="Unknown record type"):
        api.add_record("org.test.tools:nothing", "wing")


def test_formulas_name_a_record_by_its_id_and_fill_its_fields() -> None:
    api, _manager = _studio()
    tolerances = api.add_record("org.test.tools:tolerances", parameters={"clearance": 0.3})
    hinge = api.add_record("org.test.tools:hinge", "wing")

    api.set_field(hinge, "pin_diameter", formula="= tolerances.clearance * 10")

    assert api.get_field(hinge, "pin_diameter") == pytest.approx(3.0)
    api.set_field(tolerances, "clearance", 0.25)
    assert api.get_field(hinge, "pin_diameter") == pytest.approx(2.5)


def test_a_record_goes_with_its_component_and_a_broken_reference_is_reported() -> None:
    api, _manager = _studio()
    api.add_record("org.test.tools:hinge", "wing", parameters={"partner": "tail"})
    api.add_record("org.test.tools:hinge", "tail")

    api.delete_components(["tail"], "Delete tail")

    assert [r["target"] for r in api.records()] == ["wing"], "the tail's hinge went with it"
    assert [p.message for p in api.plugin_problems()] == [
        "Partner refers to 'tail', which is no longer in the project"
    ]
    api.undo()
    assert len(api.records()) == 2
    assert api.plugin_problems() == []


def test_records_mark_their_plugin_as_needed_and_stay_without_it() -> None:
    api, manager = _studio()
    hinge = api.add_record("org.test.tools:hinge", "wing")
    assert api.project is not None

    assert manager._plugins_used_by(api.project.data) == {"org.test.tools"}
    manager.deactivate("org.test.tools")

    assert api.records() == [hinge], "the data stays"
    assert api.record_fields(hinge) == ()
    with pytest.raises(KeyError):
        api.set_field(hinge, "pin_diameter", 2.0)


def test_a_record_is_removed_with_undo() -> None:
    api, _manager = _studio()
    record: dict[str, Any] = api.add_record("org.test.tools:hinge", "wing")

    api.remove_record(record["id"])
    assert api.records() == []
    api.undo()
    assert api.records() == [record]
    with pytest.raises(KeyError):
        api.remove_record("nothing")


def test_a_plugins_record_types_are_named_after_it_and_show_it_needed_while_off() -> None:
    api, manager = _studio()
    api.add_record("org.test.tools:hinge", "wing")
    manager.deactivate("org.test.tools")

    class _Stray:
        id = "org.test.stray"

        def activate(self, api: StudioAPI) -> None:
            api.register_record_type(RecordTypeContribution("org.other:thing", "Thing"))

    with pytest.raises(ValueError, match=r"must be named org\.test\.stray:<name>"):
        manager.activate(_Stray())
    from setuav_studio.plugin.manager import _extension_ids

    assert api.project is not None
    assert "org.test.tools" in _extension_ids(api.project.data)


def test_a_new_record_starts_as_its_type_says_and_where_it_allows() -> None:
    """The one way to add a record, for menus, scripts and the command line."""
    api, _manager = _studio()
    api.register_record_type(
        RecordTypeContribution(
            id="org.test.tools:tube",
            name="Carbon Tube",
            fields=(ParameterField(key="length", default=1.0),),
            targets=("org.test:wing",),
            new_parameters=lambda project, target: {
                "length": float(len((project.get_component(target) or {})["name"]))
            },
            cannot_add=lambda _project, target: "Tail is too thin." if target == "tail" else "",
        )
    )
    tube = api.add_record("org.test.tools:tube", "wing")
    assert (tube["id"], tube["parameters"]) == ("wing-tube", {"length": 9.0})
    assert api.add_record("org.test.tools:tube", "wing", parameters={})["parameters"] == {}
    assert api.cannot_add_record("org.test.tools:tube", "wing") == ""
    assert api.cannot_add_record("org.test.tools:tube", "tail") == "Tail is too thin."
    assert "cannot be on a body" in api.cannot_add_record("org.test.tools:tube", "body")
    with pytest.raises(ValueError, match="Tail is too thin"):
        api.add_record("org.test.tools:tube", "tail")


def test_formulas_read_every_value_of_a_record() -> None:
    """Defaults in table rows, what a field measures, and a field kept elsewhere."""
    api, _manager = _studio()
    lugs = TableParameterField(
        key="lugs",
        field_type=list,
        columns=(ParameterField(key="ratio"), ParameterField(key="offset", default=1.5)),
    )
    api.register_record_type(
        RecordTypeContribution(
            id="org.test.tools:joint",
            name="Joint",
            fields=(
                lugs,
                ParameterField(key="reach", measure=lambda _r, parts: float(len(parts))),
                ParameterField(key="screw.length", path="screw.length", default=8.0),
                ParameterField(key="on", field_type=bool, default=True, in_parameters=False),
                ParameterField(key="gap", default=None),
            ),
        )
    )
    joint = api.add_record("org.test.tools:joint", "wing", parameters={"lugs": [{"ratio": 0.2}]})
    joint["on"] = False
    before = deepcopy(joint)
    api.set_parameter("a", formula="wing_joint.lugs[0].offset + wing_joint.lugs[0].ratio")
    api.set_parameter("b", formula="wing_joint.reach + wing_joint.screw.length")
    assert [p["value"] for p in api.parameters()] == [1.7, 11.0]
    assert api.formula_scope()["wing_joint"]["on"] is False
    with pytest.raises(ValueError, match="gap"):
        api.set_parameter("c", formula="wing_joint.gap + 1")
    assert joint == before


def test_set_field_on_a_stale_copy_of_a_record_sets_the_live_record() -> None:
    """Undo replaces project.data['records'], so set_field resolves the live record;
    only the field set changes, not what the copy holds otherwise."""
    api, _manager = _studio()
    r1 = api.add_record("org.test.tools:hinge", "wing", parameters={"pin_diameter": 3.0})
    api.add_record("org.test.tools:hinge", "tail")
    api.undo()
    r1["target"] = "tail"

    api.set_field(r1, "pin_diameter", 9.0)

    (live,) = api.records()
    assert api.get_field(live, "pin_diameter") == 9.0
    assert live["target"] == "wing"

    api.remove_record(live["id"])
    with pytest.raises(KeyError, match="hinge"):
        api.set_field(live, "pin_diameter", 5.0)


def test_record_id_avoids_scope_collisions_and_invalid_identifiers() -> None:
    """K7: record IDs must not collide with normalized component/parameter/reserved names."""
    api = StudioAPI()
    api.register_component_type(ComponentTypeContribution("org.test:wing", "Wing"))
    api._host.set_project(
        ProjectDocument(
            Path("scope.suav"),
            {
                "components": [
                    {
                        "id": "main_wing",
                        "name": "Main Wing",
                        "type": "org.test:wing",
                        "mass": 100.0,
                        "extensions": {
                            "org.other": {"features": [{"id": "skin_1", "parameters": {}}]}
                        },
                    }
                ],
                "parameters": {"span_ref": 1200.0},
                "extensions": {"com.acme.aero": {"k": 1.0}},
            },
        )
    )
    manager = PluginManager(api)
    manager.activate(_Tools())

    r_comp = api.add_record("org.test.tools:hinge", "main_wing", id="main_wing")
    r_param = api.add_record("org.test.tools:hinge", "main_wing", id="span_ref")
    r_feat = api.add_record("org.test.tools:hinge", "main_wing", id="skin_1")
    r_ext = api.add_record("org.test.tools:hinge", "main_wing", id="aero")
    r_res = api.add_record("org.test.tools:hinge", "main_wing", id="total_mass")
    r_pi = api.add_record("org.test.tools:hinge", "main_wing", id="pi")
    r_num = api.add_record("org.test.tools:hinge", "main_wing", id="3d-hinge")
    r_kw = api.add_record("org.test.tools:hinge", "main_wing", id="class")

    assert r_comp["id"] == "main-wing-2"
    assert r_param["id"] == "span-ref-2"
    assert r_feat["id"] == "skin-1-2"
    assert r_ext["id"] == "aero-2"
    assert r_res["id"] == "total-mass-2"
    assert r_pi["id"] == "pi-2"
    assert not r_num["id"][0].isdigit()
    assert r_num["id"].replace("-", "_").isidentifier()
    import keyword

    assert not keyword.iskeyword(r_kw["id"].replace("-", "_"))
    assert api.project is not None
    # The component model must still own "main_wing" in the formula scope.
    assert isinstance(api.project.get_scope(api=api)["main_wing"], Component)


def test_record_field_defaults_appear_in_formula_scope_and_symbol_metadata() -> None:
    """Ö6-1: formulas and Formula Assistant must see declared record defaults before explicit edits."""
    from setuav_studio.model.symbol import get_available_symbols_metadata

    api, _manager = _studio()
    api.add_record("org.test.tools:tolerances")  # default clearance=0.2 not in parameters
    hinge = api.add_record("org.test.tools:hinge", "wing")

    api.set_field(hinge, "pin_diameter", formula="= tolerances.clearance * 10")

    assert api.expression_diagnostics == []
    assert api.get_field(hinge, "pin_diameter") == pytest.approx(2.0)
    assert api.project is not None
    metadata = get_available_symbols_metadata(api.project.data, api=api)
    tol_meta = next(c for c in metadata["components"] if c["id"] == "tolerances")
    assert any(
        p["key"] == "clearance" and p["value"] == pytest.approx(0.2) for p in tol_meta["properties"]
    )


def test_record_type_rejects_empty_or_extra_colon_and_core_record_not_missing() -> None:
    """Ö6-2: <plugin>:<name> requires non-empty name without colons; core records aren't missing."""
    _api, manager = _studio()

    for bad_id in ("org.test.bad:", "org.test.bad:hinge:v2"):

        class _Bad:
            id = "org.test.bad"

            def activate(self, api: StudioAPI, _bad_id: str = bad_id) -> None:
                api.register_record_type(RecordTypeContribution(_bad_id, "Bad"))

        with pytest.raises(ValueError, match=r"must be named org\.test\.bad:<name>"):
            manager.activate(_Bad())

    from setuav_studio.plugin.manager import _extension_ids

    assert _extension_ids({"records": [{"id": "x", "type": "org.test.tools:hinge:v2"}]}) == {
        "org.test.tools"
    }
    assert (
        manager.check_project_requirements(
            {"records": [{"id": "c", "type": "org.setuav.core:meta"}]}
        )
        == []
    )


def test_project_wide_record_metadata_has_none_parent_id() -> None:
    from setuav_studio.model.symbol import get_available_symbols_metadata

    api, _manager = _studio()
    api.add_record("org.test.tools:tolerances", id="tol")
    assert api.project is not None
    metadata = get_available_symbols_metadata(api.project.data, api=api)
    tol_meta = next(entry for entry in metadata["components"] if entry["raw_id"] == "tol")
    assert tol_meta["parent_id"] is None


def test_an_edit_that_fails_leaves_the_project_as_it_was() -> None:
    api, _manager = _studio()

    def apply_within_limit(record: dict[str, Any], value: Any, _components: Any) -> None:
        record["parameters"]["lip"] = value
        if value > record["parameters"]["limit"]:
            raise ValueError("the lip is beyond the limit")

    api.register_record_type(
        RecordTypeContribution(
            id="org.test.tools:lip",
            name="Lip",
            fields=(ParameterField(key="lip", label="Lip", apply=apply_within_limit),),
            project_wide=True,
        )
    )
    lip = api.add_record("org.test.tools:lip", parameters={"lip": 2.0, "limit": 5.0})
    steps = api._undo_stack.count

    with pytest.raises(ValueError, match="beyond the limit"):
        api.set_field(lip, "lip", 7.0)

    assert lip["parameters"] == {"lip": 2.0, "limit": 5.0}
    assert api._undo_stack.count == steps


def test_a_record_its_type_cannot_read_leaves_the_project_editable() -> None:
    api, _manager = _studio()
    api.register_record_type(
        RecordTypeContribution(
            id="org.test.tools:screw",
            name="Screw",
            fields=(ParameterField(key="head", label="Head", path="screw.head", default=5.0),),
            project_wide=True,
        )
    )
    screw = api.add_record("org.test.tools:screw", parameters={"screw": "iso7046_m3"})
    tolerances = api.add_record("org.test.tools:tolerances")

    api.set_field(tolerances, "clearance", 0.3)

    with pytest.raises(ValueError, match="Head cannot be read: screw holds 'iso7046_m3'"):
        api.get_field(screw, "head")
    assert screw["parameters"] == {"screw": "iso7046_m3"}
    (unreadable,) = api.expression_diagnostics
    assert unreadable["component_id"] == screw["id"]
    assert unreadable["message"].startswith("Its values cannot be read: Head cannot be read")


def _gap_record(api: StudioAPI) -> dict[str, Any]:
    """A record whose gap sets its lip, ten times it, and is refused beyond its limit."""

    def apply_gap(record: dict[str, Any], value: Any, _components: Any) -> None:
        record["parameters"]["lip"] = value * 10
        record["parameters"]["gap"] = value
        if value > record["parameters"]["limit"]:
            raise ValueError("the gap is beyond the limit")

    api.register_record_type(
        RecordTypeContribution(
            id="org.test.tools:gap",
            name="Gap",
            fields=(ParameterField(key="gap", label="Gap", apply=apply_gap),),
            project_wide=True,
        )
    )
    assert api.project is not None
    api.project.data["parameters"] = {"g": 3.0}
    record = api.add_record(
        "org.test.tools:gap", parameters={"gap": 1.0, "lip": 10.0, "limit": 5.0}
    )
    api.set_field(record, "gap", formula="= g")
    return record


def test_a_formula_its_field_refuses_leaves_the_record_as_it_was() -> None:
    api, _manager = _studio()
    gap = _gap_record(api)
    assert api.project is not None
    project = api.project

    api.edit_project("Widen", lambda: project.data["parameters"].update(g=7.0))

    assert (gap["parameters"]["gap"], gap["parameters"]["lip"]) == (3.0, 30.0)
    (refused,) = api.expression_diagnostics
    assert (refused["path"], refused["message"]) == (
        "parameters.gap",
        "the gap is beyond the limit",
    )


def test_what_a_formula_changes_with_its_value_is_undone_with_the_edit() -> None:
    api, _manager = _studio()
    gap = _gap_record(api)
    assert api.project is not None
    project = api.project

    api.edit_project("Widen", lambda: project.data["parameters"].update(g=4.0))
    assert gap["parameters"]["lip"] == 40.0

    api.undo()
    assert (gap["parameters"]["gap"], gap["parameters"]["lip"]) == (3.0, 30.0)
    api.redo()
    assert (gap["parameters"]["gap"], gap["parameters"]["lip"]) == (4.0, 40.0)
