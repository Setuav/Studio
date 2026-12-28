"""General section of the LiftingSurfaceEditor: its identity."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication

from setuav_studio.ui.widget.section import add_section
from setuav_studio.ui.widget.table import rename_from_cell

from .host import LiftingSurfaceEditorHost

translate = QCoreApplication.translate


class GeneralSectionMixin(LiftingSurfaceEditorHost):
    """The lifting surface's identity."""

    def _create_general_section(self) -> None:
        layout = add_section(self._content_layout, translate("GeneralSectionMixin", "General"))
        self.general_table = self._property_table(
            [
                ("name", translate("GeneralSectionMixin", "Name")),
                ("type", translate("GeneralSectionMixin", "Type")),
            ]
        )
        self.general_table.cellChanged.connect(self._update_general)
        layout.addWidget(self.general_table)

    def _load_general(self) -> None:
        self._set_property_value(self.general_table, "name", str(self._component.get("name") or ""))
        self._set_property_value(
            self.general_table, "type", str(self._component.get("type") or ""), editable=False
        )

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
