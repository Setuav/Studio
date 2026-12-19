"""Battery pack editor: chemistry, cell capacity and pack configuration."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from plugins.electrical_propulsion.fields.battery import (
    CHEMISTRY,
    CONFIGURATION,
    PACK_VALUES,
    cell_fields,
    geometry_fields,
)
from setuav_studio.api import ParameterField, StudioAPI
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.table import PropertyTableMixin, rename_from_cell

_OVERRIDE_TOOLTIP = "Check to override the value derived from the chemistry."
_GEOMETRY_OVERRIDE_TOOLTIP = "Check to override the dimension derived from the cells."
_TEXT_KEYS = ("manufacturer", "model")


class BatteryEditor(PropertyTableMixin, QWidget):
    """Property editor for a battery pack of one cell chemistry.

    A cell value or a pack dimension follows the chemistry and the cells; its check box
    sets it by hand, starting from the value it has, and unchecked it follows them again.
    """

    def __init__(
        self,
        api: StudioAPI,
        component: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._api = api
        self._component = component
        self._loading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(6, 6, 6, 8)
        self._content_layout.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(content)
        layout.addWidget(scroll)

        self._create_general_section()
        self._create_configuration_section()
        self._create_cell_section()
        self._create_pack_section()
        self._create_geometry_section()

        self._content_layout.addStretch()
        self._load_battery()
        api.on_project_content_changed(self._on_project_content_changed)
        self.destroyed.connect(
            lambda _obj=None, a=api, fn=self._on_project_content_changed: (
                a.remove_project_content_listener(fn)
            )
        )

    def _on_project_content_changed(self, _project: Any = None) -> None:
        if not self._loading and isValid(self):
            self._load_battery()

    def _create_section(self, title: str, icon_name: str | None = None) -> QVBoxLayout:
        section = QWidget()
        section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        header = SectionTitle(title)

        layout.addWidget(header)
        self._content_layout.addWidget(section)
        return layout

    def _create_general_section(self) -> None:
        layout = self._create_section("General", "information")
        self.general_table = self._property_table(
            [("name", "Name"), ("type", "Type"), (CHEMISTRY.key, CHEMISTRY.label)]
        )
        self.general_table.cellChanged.connect(
            lambda row, column: self._update_text(self.general_table, row, column)
        )
        layout.addWidget(self.general_table)

    def _create_configuration_section(self) -> None:
        layout = self._create_section("Pack Configuration", "battery--full")
        self.config_table = self._property_table([(f.key, f.label) for f in CONFIGURATION])
        self.config_table.cellChanged.connect(
            lambda row, column: self._update_text(self.config_table, row, column)
        )
        layout.addWidget(self.config_table)

    def _create_cell_section(self) -> None:
        layout = self._create_section("Cell Properties", "chip")
        self.cell_table = self._property_table([])
        self.cell_table.itemChanged.connect(self._on_override_toggled)
        layout.addWidget(self.cell_table)

    def _create_pack_section(self) -> None:
        layout = self._create_section("Pack Performance", "lightning")
        self.pack_table = self._property_table([(f.key, f.label) for f in PACK_VALUES])
        layout.addWidget(self.pack_table)

    def _create_geometry_section(self) -> None:
        layout = self._create_section("Geometry", "battery--full")
        self.geometry_table = self._property_table([])
        self.geometry_table.itemChanged.connect(self._on_override_toggled)
        layout.addWidget(self.geometry_table)

    @staticmethod
    def _label_item(table: QTableWidget, key: str) -> QTableWidgetItem:
        for row in range(table.rowCount()):
            item = table.item(row, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == key:
                return item
        raise KeyError(key)

    def _bind(
        self,
        table: QTableWidget,
        fields: Sequence[ParameterField],
        overrides: Sequence[ParameterField] = (),
        tooltip: str = "",
    ) -> None:
        """Show ``fields``; those in ``overrides`` behind a check box that sets them by
        hand, read-only while they follow the chemistry and the cells."""
        keys = [self._property_key(table, row) for row in range(table.rowCount())]
        if keys != [f.key for f in fields]:
            self._configure_property_table(table, [(f.key, f.label) for f in fields])
            for f in overrides:
                item = self._label_item(table, f.key)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setToolTip(tooltip)
        parameters = self._component["parameters"]
        for f in overrides:
            self._label_item(table, f.key).setCheckState(
                Qt.CheckState.Checked
                if parameters.get(f.key) is not None
                else Qt.CheckState.Unchecked
            )
        self.bind_item_fields(table, self._component, fields, self._api)
        for f in overrides:
            cell = self._property_cell(table, f.key)
            if cell is not None:
                cell.setReadOnly(parameters.get(f.key) is None)

    def _load_battery(self) -> None:
        self._loading = True
        try:
            component = self._component
            self._set_property_value(self.general_table, "name", str(component.get("name") or ""))
            self._set_property_value(
                self.general_table, "type", str(component.get("type") or ""), editable=False
            )
            self.bind_item_fields(self.general_table, component, (CHEMISTRY,), self._api)
            self.bind_item_fields(self.config_table, component, CONFIGURATION, self._api)
            try:
                cells = cell_fields(component)
                self._bind(self.cell_table, cells, cells, _OVERRIDE_TOOLTIP)
                self.bind_item_fields(self.pack_table, component, PACK_VALUES, self._api)
                dimensions = geometry_fields(component)
                self._bind(
                    self.geometry_table,
                    dimensions,
                    [f for f in dimensions if f.measure is not None],
                    _GEOMETRY_OVERRIDE_TOOLTIP,
                )
            except ValueError as exc:
                # Keep the configuration editable so the value can be corrected.
                self._api.show_status(f"{component.get('name')}: {exc}", "error", 8000)
        finally:
            self._loading = False

    def _update_text(self, table: QTableWidget, row: int, column: int) -> None:
        """Set an edited name, manufacturer or model."""
        if self._loading or column != 1:
            return
        key = self._property_key(table, row)
        text = self._property_text(table, row).strip()
        if key == "name":
            if not rename_from_cell(self._api, self._component, text):
                self._load_battery()
        elif key in _TEXT_KEYS:
            self._set_field(key, text)

    def _set_field(self, key: str, value: Any) -> None:
        """Set the field ``key``; the status bar says why when it is refused."""
        try:
            self._api.set_field(self._component, key, value)
        except ValueError as error:
            self._api.show_status(str(error), "error", 6000)
            self._load_battery()

    def _on_override_toggled(self, item: QTableWidgetItem) -> None:
        """Set a cell value or a dimension by hand from the value it has, or let it
        follow the chemistry and the cells again."""
        if self._loading or item.column() != 0:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        overridden = item.checkState() == Qt.CheckState.Checked
        if overridden == (self._component["parameters"].get(key) is not None):
            return
        try:
            value = self._api.get_field(self._component, key) if overridden else None
        except ValueError as error:
            self._api.show_status(f"{self._component.get('name')}: {error}", "error", 8000)
            self._load_battery()
            return
        self._set_field(key, value)
