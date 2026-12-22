"""Shapes kept from one edit to the next."""

from __future__ import annotations

from typing import Any

import pytest

from setuav_studio.scene.kept import RecentResults, kept_shape


def _wing(**values: Any) -> dict[str, Any]:
    return {"id": "wing", "name": "Wing", "parameters": {"span": 1000.0, "chord": 200.0}, **values}


def test_a_shape_is_built_again_only_for_new_input() -> None:
    built: list[dict[str, Any]] = []

    @kept_shape("id", "parameters")
    def build(component: dict[str, Any], mirror: str | None = None) -> tuple[float, str | None]:
        built.append(component)
        return component["parameters"]["span"], mirror

    first = build(_wing(mass=100.0))
    assert build(_wing(mass=250.0, name="Main Wing")) is first
    # The same call written another way, with the values in another order.
    reordered = {"parameters": {"chord": 200.0, "span": 1000.0}, "id": "wing"}
    assert build(component=reordered, mirror=None) is first
    assert len(built) == 1
    # The builder sees only what its input is compared by.
    assert set(built[0]) == {"id", "parameters"}

    assert build(_wing(), "XZ") == (1000.0, "XZ")
    assert build(_wing(parameters={"span": 1200.0, "chord": 200.0})) == (1200.0, None)
    assert len(built) == 3


def test_a_change_made_in_place_is_seen() -> None:
    @kept_shape("id", "parameters")
    def build(component: dict[str, Any]) -> tuple[float, ...]:
        return (component["parameters"]["span"],)

    wing = _wing()
    assert build(wing) == (1000.0,)
    wing["parameters"]["span"] = 1500.0
    assert build(wing) == (1500.0,)


def test_an_error_is_raised_each_time() -> None:
    @kept_shape("id", "parameters")
    def build(component: dict[str, Any]) -> tuple[float, ...]:
        raise ValueError(f"{component['id']} has no span")

    for _ in range(2):
        with pytest.raises(ValueError, match="wing has no span"):
            build(_wing())


def test_only_recent_results_are_kept() -> None:
    results = RecentResults[object]()
    in_use = results.get("in use", object)
    once = results.get("once", object)
    for step in range(300):
        results.get(step, object)
        assert results.get("in use", object) is in_use
    assert results.get("once", object) is not once
    assert len(results._results) <= 100
