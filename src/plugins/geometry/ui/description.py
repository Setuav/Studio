"""How the interface names a component of the airframe beside its own name."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QCoreApplication

from setuav_studio.api import ParameterField
from setuav_studio.model.mirror import own_plane
from setuav_studio.ui.language import QT_TRANSLATE_NOOP, shown

from ..components import ControlSurface, RootFairing, TipCap

translate = QCoreApplication.translate

PLUGIN_ID = "org.setuav.studio.airframe_design"
# The shape of a control surface's envelope, as Studio's Envelope page names it.
_WEDGE = QT_TRANSLATE_NOOP("org.setuav.studio.airframe_design", "Wedge")
# The field that tells the kind of a part.
_KINDS: dict[str, ParameterField] = {
    ControlSurface.COMPONENT_TYPE: ControlSurface.function,
    RootFairing.COMPONENT_TYPE: RootFairing.fairing_type,
    TipCap.COMPONENT_TYPE: TipCap.shape,
}


def describe(name: str, component: dict[str, Any]) -> str:
    """``name``, that of the component's type, with its kind, or with the plane it mirrors
    across when it sets one."""
    name = shown(name, PLUGIN_ID)
    field = _KINDS.get(str(component["type"]))
    if field is not None:
        labels = {option[0]: option[1] for option in field.options or ()}
        kind = shown(labels.get(field.value(component, {}), ""), PLUGIN_ID)
    elif (plane := own_plane(component)) is not None:
        kind = translate("description", "Mirror {plane}").format(plane=plane)
    else:
        kind = ""
    return f"{name} ({kind})" if kind else name
