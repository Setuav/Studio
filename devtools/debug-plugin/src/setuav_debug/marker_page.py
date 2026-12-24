"""The editor of a marker; needs Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QVBoxLayout, QWidget

from setuav_studio.api import StudioEvents
from setuav_studio.ui.widget.section import add_section
from setuav_studio.ui.widget.table import PropertyTableMixin

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI


class MarkerPage(PropertyTableMixin, QWidget):
    """A marker's name and fields, set through ``set_field`` and ``rename_record``."""

    table_max_visible_rows = None

    def __init__(
        self, api: StudioAPI, selection: dict[str, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("debugMarkerPage")
        self._api = api
        self._record_id = str(selection["id"])
        self._loading = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 8)
        layout.setSpacing(10)
        self.general_table = self._property_table([("name", "Name"), ("target", "On")])
        self.general_table.cellChanged.connect(self._on_name_changed)
        add_section(layout, "General").addWidget(self.general_table)
        self.table = self._property_table([])
        add_section(layout, "Marker").addWidget(self.table)
        layout.addStretch()
        self._load()
        # Studio drops the subscriptions when the page goes.
        api.on_project_content_changed(self._load)
        api.subscribe(StudioEvents.UNITS_CHANGED, self._load)

    def _load(self, _payload: Any = None) -> None:
        project = self._api.project
        record = project.get_record(self._record_id) if project is not None else None
        if project is None or record is None or self._loading:
            return
        self._loading = True
        try:
            target = project.get_component(record["target"]) or {}
            name = record.get("name") or "Marker"
            self._set_property_value(self.general_table, "name", name, editable=True)
            self._set_property_value(
                self.general_table, "target", target.get("name", ""), editable=False
            )
            self.bind_item_fields(self.table, record, self._api.record_fields(record), self._api)
        finally:
            self._loading = False

    def _on_name_changed(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        try:
            self._api.rename_record(self._record_id, self._property_text(self.general_table, row))
        except ValueError as error:
            self._api.show_status(str(error), "warning", 3000)
            self._load()
