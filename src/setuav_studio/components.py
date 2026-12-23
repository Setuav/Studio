"""The component types of Studio and its plugins, by name, for scripts::

    from setuav_studio.components import LiftingSurface

    talon.fin = LiftingSurface(span=300, root_chord=150, attach_to=talon.fuselage)

A type is named by the end of its id: ``org.setuav.core:tip-cap`` is ``TipCap``.
"""

from __future__ import annotations

import functools
import re
from typing import Any, ClassVar


class NewComponent:
    """A component to add to a project, by setting a name the project has not to it.

    It is made as Studio's toolbar makes one of its type, attached to ``attach_to`` or
    where its type puts it, and gets the values ``fields``.
    """

    type_id: ClassVar[str]

    def __init__(self, *, attach_to: Any = None, **fields: Any) -> None:
        self.attach_to = attach_to
        self.fields = fields

    def __repr__(self) -> str:
        fields = ", ".join(f"{key}={value!r}" for key, value in self.fields.items())
        return f"{type(self).__name__}({fields})"


def class_name(words: str) -> str:
    """``tip-cap`` and ``level_flight`` as a class is named: ``TipCap``, ``LevelFlight``."""
    return "".join(word[:1].upper() + word[1:] for word in re.split(r"[\W_]+", words))


@functools.cache
def _types() -> dict[str, list[type[NewComponent]]]:
    """The types that can be added, by name; one name can be of two plugins' types."""
    from setuav_studio.operations import Session

    types: dict[str, list[type[NewComponent]]] = {}
    for given in Session.headless().api.component_types():
        if given.create is None:
            continue
        name = class_name(given.id.rpartition(":")[2])
        about = {"type_id": given.id, "__module__": __name__}
        about["__doc__"] = getattr(given.model, "__doc__", None) or given.name
        types.setdefault(name, []).append(type(name, (NewComponent,), about))
    return types


def __getattr__(name: str) -> type[NewComponent]:
    if name.startswith("_"):
        raise AttributeError(name)
    found = _types().get(name, [])
    if len(found) != 1:
        ids = " and ".join(component.type_id for component in found)
        reason = f"is the name of {ids}" if found else f"is not one of {', '.join(__dir__())}"
        raise AttributeError(f"{name!r} {reason}")
    return found[0]


def __dir__() -> list[str]:
    return sorted(_types())
