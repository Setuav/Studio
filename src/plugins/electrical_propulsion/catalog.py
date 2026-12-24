"""Searching the PyThrust motor and propeller catalogs, and what a pick from them sets."""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, Any

from .database import get_motor_database, get_propeller_database

if TYPE_CHECKING:
    from pythrust.motors.database import MotorEntry
    from pythrust.propellers.database import PropellerEntry

# The most motors a search gives; the catalog has thousands.
MOTOR_SEARCH_LIMIT = 500


@functools.cache
def _motor_index() -> tuple[tuple[MotorEntry, str, str], ...]:
    """Every motor with its manufacturer and its searchable text, in lowercase."""
    db = get_motor_database()
    motors = (db.get(motor_id) for motor_id in db.list_motors())
    return tuple(
        (m, (m.manufacturer or "").lower(), f"{m.manufacturer or ''} {m.name or ''} {m.id}".lower())
        for m in motors
        if m is not None
    )


@functools.cache
def _propeller_index() -> tuple[tuple[PropellerEntry, str], ...]:
    """Every propeller with its searchable text, in lowercase."""
    db = get_propeller_database()
    propellers = (db.get(propeller_id) for propeller_id in db.list_propellers())
    return tuple(
        (p, f"{p.metadata.manufacturer or ''} {p.metadata.model or ''} {p.metadata.id}".lower())
        for p in propellers
        if p is not None
    )


def motor_titles() -> dict[str, str]:
    """The manufacturer and name of every motor, by its id."""
    return {m.id: f"{m.manufacturer or ''} {m.name or ''}".strip() for m, _, _ in _motor_index()}


def propeller_titles() -> dict[str, str]:
    """The manufacturer and model of every propeller, by its id."""
    return {
        p.metadata.id: f"{p.metadata.manufacturer or ''} {p.metadata.model or ''}".strip()
        for p, _ in _propeller_index()
    }


def motor_count() -> int:
    return len(_motor_index())


def motor_manufacturers() -> list[str]:
    """The catalog's motor manufacturers, sorted."""
    return sorted({m.manufacturer for m, _, _ in _motor_index() if m.manufacturer})


def search_motors(
    query: str = "", manufacturer: str = "", limit: int = MOTOR_SEARCH_LIMIT
) -> list[MotorEntry]:
    """The first ``limit`` motors of ``manufacturer`` (any when empty) whose manufacturer,
    name or id hold every word of ``query``, case ignored."""
    words = query.lower().split()
    maker = manufacturer.lower()
    found: list[MotorEntry] = []
    for motor, motor_maker, text in _motor_index():
        if (not maker or motor_maker == maker) and all(word in text for word in words):
            found.append(motor)
            if len(found) >= limit:
                break
    return found


def search_propellers(query: str = "") -> list[PropellerEntry]:
    """The propellers whose manufacturer, model or id hold every word of ``query``, case
    ignored."""
    words = query.lower().split()
    return [p for p, text in _propeller_index() if all(word in text for word in words)]


def motor_parameters(motor: MotorEntry) -> dict[str, Any]:
    """The propulsor parameters a pick of ``motor`` sets."""
    return {
        "motor_manufacturer": motor.manufacturer or None,
        "motor_model": motor.name,
        "motor_kv": float(motor.kv),
        "motor_resistance": float(motor.resistance),
        "motor_no_load_current": float(motor.io),
        "motor_max_current": float(motor.max_current),
        "motor_mass": float(motor.weight_g),
    }


def propeller_parameters(propeller: PropellerEntry) -> dict[str, Any]:
    """The propulsor parameters a pick of ``propeller`` sets; the catalog has no mass."""
    return {
        "propeller_catalog_id": propeller.metadata.id,
        "propeller_diameter": round(propeller.diameter_m * 1000.0, 1),
        "propeller_pitch": round(propeller.pitch_m * 1000.0, 1),
        "propeller_blade_count": int(propeller.metadata.blade_count),
    }
