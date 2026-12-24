"""The component types of Studio and its plugins, by name, for scripts::

    from setuav_studio.components import LiftingSurface

    talon.fin = LiftingSurface(span=Length.mm(300), attach_to=talon.fuselage)

A type is named by the end of its id: ``org.setuav.core:tip-cap`` is ``TipCap``.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from setuav_studio.kinds import Component, Kinds, class_name, kind

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI


def _found(api: StudioAPI) -> Iterator[type[Component]]:
    from setuav_studio.api import ParameterField

    for given in api.component_types():
        if given.create is None:
            continue
        model = given.model
        # Its fields at first, and those it gets with other choices.
        parameters = model.default_parameters() if model is not None else {}
        fields = [*api.fields({"id": "new", "type": given.id, "parameters": parameters})]
        if model is not None:
            named = (getattr(model, name, None) for name in dir(model))
            fields += [field for field in named if isinstance(field, ParameterField)]
        about = getattr(model, "__doc__", None) or given.name
        yield kind(Component, class_name(given.id.rpartition(":")[2]), given.id, about, fields)


KINDS = Kinds(__name__, _found)


def __getattr__(name: str) -> Any:  # Its fields are known only as Studio runs.
    return KINDS.get(name)


def __dir__() -> list[str]:
    return KINDS.names()
