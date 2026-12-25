"""Properties panel editor of a script."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QVBoxLayout, QWidget

from setuav_studio.project.scripts import is_registered, name_of
from setuav_studio.ui.widget.section import add_section
from setuav_studio.ui.widget.table import PropertyTableMixin

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI


class ScriptPropertyEditor(PropertyTableMixin, QWidget):
    """A script's name and where it is kept; its code is in its panel."""

    def __init__(self, api: StudioAPI, selection: dict[str, Any]) -> None:
        super().__init__()
        self._api = api
        self._script = str(selection["id"])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 8)
        self.general_table = self._property_table(
            [("name", self.tr("Name")), ("kept_in", self.tr("Kept In"))]
        )
        add_section(layout, self.tr("General")).addWidget(self.general_table)
        layout.addStretch()
        own = self._script in api.scripts()
        self._set_property_value(self.general_table, "name", name_of(self._script), editable=own)
        if not is_registered(self._script):
            kept_in = self.tr("The project")
        elif api.has_script(self._script):
            kept_in = str(api.script_file(self._script))
        else:
            kept_in = self.tr("Not registered here")
        self._set_property_value(self.general_table, "kept_in", kept_in, editable=False)
        self.general_table.cellChanged.connect(self._on_cell_changed)

    def _on_cell_changed(self, row: int, column: int) -> None:
        item = self.general_table.item(row, column)
        name = "" if item is None else item.text().strip()
        if self._property_key(self.general_table, row) != "name" or name == name_of(self._script):
            return
        try:
            script = self._api.rename_script(self._script, name)
        except ValueError as error:
            self._api.show_status(str(error), "warning", 3000)
            self._set_property_value(
                self.general_table, "name", name_of(self._script), editable=True
            )
            return
        self._api.set_selection({"kind": "script", "id": script, "name": name_of(script)})


__all__ = ["ScriptPropertyEditor"]
