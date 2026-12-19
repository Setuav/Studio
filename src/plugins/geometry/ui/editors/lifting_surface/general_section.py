"""General section of the LiftingSurfaceEditor: identity and symmetry."""

from __future__ import annotations

from setuav_studio.ui.widget.table import rename_from_cell

from ....fields.lifting_surface import MIRROR
from .host import LiftingSurfaceEditorHost


class GeneralSectionMixin(LiftingSurfaceEditorHost):
    """The lifting surface's identity and symmetry."""

    def _create_general_section(self) -> None:
        layout = self._create_section("General", "information")
        self.general_table = self._property_table(
            [
                ("name", "Name"),
                ("type", "Type"),
                (MIRROR.key, MIRROR.label),
            ]
        )
        self.general_table.cellChanged.connect(self._update_general)
        layout.addWidget(self.general_table)

    def _load_general(self) -> None:
        self._set_property_value(self.general_table, "name", str(self._component.get("name") or ""))
        self._set_property_value(
            self.general_table, "type", str(self._component.get("type") or ""), editable=False
        )
        self.bind_item_fields(self.general_table, self._component, (MIRROR,), self._api)

    def _update_general(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        key = self._property_key(self.general_table, row)
        if key != "name":
            return
        if not rename_from_cell(
            self._api, self._component, self._property_text(self.general_table, row)
        ):
            self._load_general()
