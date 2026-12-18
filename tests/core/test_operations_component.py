"""The component operations, on the geometry plugin's airframe."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from plugins.geometry import AirframeDesignPlugin
from setuav_studio.api import StudioAPI
from setuav_studio.operations import OperationError, Session
from setuav_studio.project import create_project
from setuav_studio.testing import activate


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    api = StudioAPI()
    plugin = AirframeDesignPlugin()
    manager = activate(plugin, api)
    api._host.set_project(create_project(tmp_path / "plane.suav"))
    yield Session(api)
    manager.deactivate(plugin.id)


def _code(error: pytest.ExceptionInfo[OperationError]) -> str:
    return error.value.code


def test_components_are_added_as_the_toolbar_adds_them(session: Session) -> None:
    body = session.run("component.add", type="org.setuav.core:fuselage")
    wing = session.run("component.add", type="org.setuav.core:lifting-surface", name="Main Wing")
    flap = session.run(
        "component.add", type="org.setuav.core:control-surface", attach_to="main_wing"
    )

    assert (body["name"], body["attach_to"]) == ("fuselage", None)
    assert (wing["name"], wing["label"], wing["attach_to"]) == (
        "main_wing",
        "Main Wing",
        "fuselage",
    )
    assert (flap["id"], flap["subpart"], flap["attach_to"]) == (
        "main-wing-control-surface",
        True,
        "main_wing",
    )
    assert [c["name"] for c in session.run("component.list")] == [
        "fuselage",
        "main_wing",
        flap["name"],
    ]
    assert len(session.run("component.list", type="org.setuav.core:fuselage")) == 1
    with pytest.raises(OperationError) as caught:
        session.run("component.add", type="org.setuav.core:tip-cap")
    assert _code(caught) == "invalid_value"
    with pytest.raises(OperationError) as caught:
        session.run("component.add", type="org.setuav.core:control-surface", attach_to="fuselage")
    assert "part of a lifting surface" in caught.value.message
    project = session.project
    assert project is not None
    session.api.undo()
    assert len(project.data["components"]) == 2, "each add is one undo step"


def test_a_component_is_described_and_removed_with_its_parts(session: Session) -> None:
    session.run("component.add", type="org.setuav.core:fuselage")
    session.run("component.add", type="org.setuav.core:lifting-surface")
    flap = session.run(
        "component.add", type="org.setuav.core:control-surface", attach_to="lifting_surface"
    )

    wing = session.run("component.get", component="lifting_surface")
    assert wing["attached"] == [flap["name"]]
    assert (wing["mass"], wing["mass_derived"], wing["anchor"]) == (250.0, False, None)
    assert set(wing["position"]) == {"x", "y", "z"} and set(wing["rotation"]) == {
        "roll",
        "pitch",
        "yaw",
    }
    assert wing["anchors"], "the fuselage offers anchors"

    removed = session.run("component.remove", component="lifting_surface")
    assert removed == {"removed": sorted(["lifting_surface", flap["name"]])}
    assert [c["name"] for c in session.run("component.list")] == ["fuselage"]
    with pytest.raises(OperationError) as caught:
        session.run("component.get", component="lifting_surfac")
    assert caught.value.details["closest"] == []


def test_a_component_is_attached_placed_and_updated(session: Session) -> None:
    session.run("component.add", type="org.setuav.core:fuselage")
    session.run("component.add", type="org.setuav.core:boom")
    session.run("component.attach", component="boom")
    assert session.run("component.get", component="boom")["attach_to"] is None

    placed = session.run(
        "component.place", component="boom", position={"x": 120}, rotation={"yaw": 10}
    )
    assert (placed["position"]["x"], placed["rotation"]["yaw"]) == (120.0, 10.0)

    session.run("component.attach", component="boom", to="fuselage")
    anchor = session.run("component.get", component="boom")["anchors"][0]
    anchored = session.run("component.place", component="boom", anchor=anchor, position={"z": 7})
    assert anchored["anchor"]["type"] == anchor
    project = session.project
    assert project is not None
    boom = project.get_component("boom")
    assert boom is not None and boom["anchor"]["offset"]["z"] == 7.0

    updated = session.run(
        "component.update", component="boom", name="Tail Boom", mass=95.5, color="#ff0000"
    )
    assert (updated["label"], updated["name"], updated["mass"], updated["color"]) == (
        "Tail Boom",
        "tail_boom",
        95.5,
        "#FF0000",
    )
    with pytest.raises(OperationError) as caught:
        session.run("component.update", component="tail_boom", name="Fuselage")
    assert _code(caught) == "conflict"
    with pytest.raises(OperationError) as caught:
        session.run("component.attach", component="fuselage", to="tail_boom")
    assert _code(caught) == "invalid_value"
    with pytest.raises(OperationError) as caught:
        session.run("component.place", component="tail_boom", position={"x": "1"})
    assert _code(caught) == "invalid_value"
    session.api.undo()
    restored = session.run("component.get", component="boom")
    assert (restored["label"], restored["mass"], restored["color"]) == ("Boom", 80.0, None), (
        "one step"
    )
