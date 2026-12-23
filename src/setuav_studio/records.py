"""What plugins keep about a component or the project, by name, for scripts, such as
the features of 3D Print, and Studio's own constraints::

    from setuav_studio.records import Constraint, Spar

    talon.rear_tube = Spar(attach_to=talon.v_tail, chord_ratio=0.65)
    talon.weight_limit = Constraint(talon.mass < Mass.kg(2))

A type is named by the end of its id: ``com.setuav.print3d:root_fillet`` is
``RootFillet``.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from setuav_studio.kinds import Kinds, Record, class_name, kind
from setuav_studio.model.constraint import CONSTRAINT_TYPE

if TYPE_CHECKING:
    from setuav_studio.api import ParameterField, RecordTypeContribution
    from setuav_studio.units.measures import Condition


class ConstraintKind(Record):
    """A rule the design is to keep: ``Constraint(project.mass < Mass.kg(2))``. Studio
    reports it as a problem of its ``severity`` while it does not hold."""

    def __init__(self, rule: Condition, **fields: Any) -> None:
        super().__init__(expression=rule, **fields)


def _all_fields(given: RecordTypeContribution) -> Iterator[ParameterField]:
    """The fields of a record of the type ``given`` at first, and those it gets with
    each of its choices."""
    if not callable(given.fields):
        yield from given.fields
        return
    first = given.fields({"parameters": {}})
    yield from first
    for field in first:
        for option in (field.options or ()) if "." not in field.key else ():
            value = option[0] if isinstance(option, tuple) else option
            yield from given.fields({"parameters": {field.key: value}})


def _found() -> Iterator[type[Record]]:
    from setuav_studio.operations import Session

    for given in Session.headless().api.record_types():
        name = class_name(given.id.rpartition(":")[2])
        rule = given.id == CONSTRAINT_TYPE
        base, about = (ConstraintKind, ConstraintKind.__doc__) if rule else (Record, given.name)
        yield kind(base, name, given.id, about or "", _all_fields(given))


_KINDS = Kinds(__name__, _found)


def __getattr__(name: str) -> type[Record]:
    return _KINDS.get(name)


def __dir__() -> list[str]:
    return _KINDS.names()
