"""General metadata section for the Fuselage Editor."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication

from setuav_studio.ui.widget.section import add_section
from setuav_studio.ui.widget.table import rename_from_cell

from .host import FuselageEditorHost

translate = QCoreApplication.translate


class GeneralSectionMixin(FuselageEditorHost):
    """Manages the General metadata table (name, type) for FuselageEditor."""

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

    def _update_general(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return

        if self._property_key(self.general_table, row) != "name":
            return
        if not rename_from_cell(
            self._api, self._component, self._property_text(self.general_table, row)
        ):
            self._load_component(preserve_selection=True)
