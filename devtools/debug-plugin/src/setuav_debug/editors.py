"""The property editor of the debug primitives; needs Qt."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from setuav_studio.ui.editor.component import BaseComponentEditor

from .components import update_component_in_viewport

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

    from setuav_studio.api import Component, StudioAPI


class DebugComponentEditor(BaseComponentEditor):
    """Edits a debug primitive's parameters and redraws it in the viewport at once."""

    def __init__(
        self,
        api: StudioAPI,
        component: dict[str, Any],
        parameter_fields: Any = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(api, component, parameter_fields=parameter_fields, parent=parent)

    def update_viewport(self) -> None:
        """Update this component's 3D representation directly in the viewport."""
        vp = self._api.ui.viewport
        if vp is not None:
            update_component_in_viewport(vp, self._component, self._api.project)


def editor_factory(api: StudioAPI, model: type[Component]) -> Callable[[dict[str, Any]], QWidget]:
    """The editor factory of the primitives modelled by ``model``."""
    return lambda component: DebugComponentEditor(api, component, model.get_fields())
