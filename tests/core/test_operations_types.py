"""The type operations: what a project can hold, and the fields of each."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from setuav_studio.api import (
    ComponentTypeContribution,
    ParameterField,
    RecordTypeContribution,
    StudioAPI,
)
from setuav_studio.model.component import Component
from setuav_studio.operations import OperationError, Session
from setuav_studio.plugin import PluginManager


class _Wing(Component):
    COMPONENT_TYPE = "org.test:wing"
    span = ParameterField(
        label="Span",
        unit="mm",
        quantity="length",
        default=1000.0,
        min_value=0.0,
        exclusive_min=True,
    )
    airfoil = ParameterField(
        label="Airfoil", field_type=str, options=("naca", "clark"), default="naca"
    )


class _Tools:
    id = "org.test.tools"

    def activate(self, api: StudioAPI) -> None:
        api.register_record_type(
            RecordTypeContribution(
                "org.test.tools:hinge",
                "Hinge",
                fields=(ParameterField(key="pin", label="Pin", unit="mm", default=2.0),),
                targets=("org.test:wing",),
                single=True,
            )
        )
        api.register_record_type(
            RecordTypeContribution(
                "org.test.tools:bay", "Bay", fields=lambda _r: (), project_wide=True
            )
        )


def _session() -> Session:
    api = StudioAPI()
    api.register_component_type(
        ComponentTypeContribution("org.test:wing", "Wing", model=_Wing, category="Airframe")
    )
    api.register_component_type(
        ComponentTypeContribution(
            "org.test:flap",
            "Flap",
            subpart=True,
            attachable_targets=("org.test:wing",),
            fields=lambda _c: (),
        )
    )
    PluginManager(api).activate(_Tools())
    return Session(api)


def _by_type(items: list[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {item["type"]: item for item in items}


def test_the_types_are_listed_without_their_fields() -> None:
    listed = _session().run("types.list")

    components = _by_type(listed["components"])
    assert components["org.test:wing"] == {
        "type": "org.test:wing",
        "name": "Wing",
        "category": "Airframe",
        "subpart": False,
        "attaches_to": None,
    }
    assert components["org.test:flap"]["attaches_to"] == ["org.test:wing"]
    assert "org.setuav.core:point-mass" in components, "Studio's own"
    assert _by_type(listed["records"])["org.test.tools:hinge"] == {
        "type": "org.test.tools:hinge",
        "name": "Hinge",
        "project_wide": False,
        "single": True,
        "targets": ["org.test:wing"],
    }


def test_a_types_fields_say_how_to_give_them_a_value() -> None:
    session = _session()

    wing = session.run("types.get", type="org.test:wing")
    span, airfoil = wing["fields"]
    assert span == {
        "key": "span",
        "label": "Span",
        "kind": "number",
        "unit": "mm",
        "default": 1000.0,
        "optional": False,
        "readonly": False,
        "formula": True,
        "quantity": "length",
        "min": 0.0,
        "exclusive_min": True,
    }
    assert (airfoil["kind"], airfoil["options"]) == ("text", ["naca", "clark"])
    assert session.run("types.get", type="org.test.tools:hinge")["fields"][0]["unit"] == "mm"


def test_fields_that_follow_each_item_are_left_to_the_item() -> None:
    session = _session()

    assert session.run("types.get", type="org.test:flap")["fields"] is None
    assert session.run("types.get", type="org.test.tools:bay")["fields"] is None
    with pytest.raises(OperationError) as caught:
        session.run("types.get", type="org.test:wingg")
    assert (caught.value.code, caught.value.details["closest"][0]) == ("not_found", "org.test:wing")
