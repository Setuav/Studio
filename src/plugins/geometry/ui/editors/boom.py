"""Component property editor for org.setuav.core:boom."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from setuav_studio.api import StudioAPI, StudioEvents
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.spinbox import NoWheelComboBox
from setuav_studio.ui.widget.table import PropertyTableMixin, rename_from_cell

from ...fields.boom import CONSTRUCTION, DIMENSIONS, ROUND_TUBE, cross_section_fields
from ...fields.common import SYMMETRY

_BOOM_TYPE = "org.setuav.core:boom"


class BoomEditor(PropertyTableMixin, QWidget):
    """Component property editor for ``org.setuav.core:boom``."""

    table_combo_cls = NoWheelComboBox
    table_scroll_policy_off = True
    table_max_visible_rows = None
    table_property_text_spinbox = True

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__()
        self._api = api
        self._component = component
        self._loading = False

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(6, 6, 6, 8)
        self._content_layout.setSpacing(10)

        self._create_general_section()
        self._create_geometry_sections()
        self._content_layout.addStretch(1)

        scroll.setWidget(content)
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.addWidget(scroll)

        self._api.subscribe(StudioEvents.UNITS_CHANGED, self._on_units_changed)

        self._api.on_project_content_changed(self._on_project_content_changed)
        self.destroyed.connect(
            lambda _obj=None, a=self._api, fn=self._on_project_content_changed: (
                a.remove_project_content_listener(fn)
            )
        )

        self.load_component(component)

    @property
    def property_tables(self) -> tuple[QTableWidget, ...]:
        """All grouped geometry tables in display order."""
        return (self.geometry_table, self.cross_section_table)

    def _on_project_content_changed(self, _project: object = None) -> None:
        if self._loading:
            return
        self.load_component(self._component)

    def _on_units_changed(self, _payload: object = None) -> None:
        self._load_geometry()

    def load_component(self, component: dict[str, Any]) -> None:
        self._loading = True
        try:
            self._component = component
            self._load_general()
            self._load_geometry()
        finally:
            self._loading = False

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
            [
                ("name", "Name"),
                ("type", "Type"),
                (CONSTRUCTION.key, CONSTRUCTION.label),
            ]
        )
        self.general_table.cellChanged.connect(self._on_general_edited)
        layout.addWidget(self.general_table)

    def _create_geometry_sections(self) -> None:
        dim_layout = self._create_section("Dimensions", "geometry_add_boom")
        self.symmetry_table = self._property_table([("symmetry", "Symmetry")])
        dim_layout.addWidget(self.symmetry_table)
        self.geometry_table = self._property_table([(f.key, f.label) for f in DIMENSIONS])
        dim_layout.addWidget(self.geometry_table)

        xs_layout = self._create_section("Cross-Section", "shapes")
        self.cross_section_table = self._property_table([(f.key, f.label) for f in ROUND_TUBE])
        xs_layout.addWidget(self.cross_section_table)

    def _load_general(self) -> None:
        if not isValid(self.general_table):
            return
        name = str(self._component.get("name") or self._component.get("id") or "")
        ctype = str(self._component.get("type") or _BOOM_TYPE)
        self._set_property_value(self.general_table, "name", name, editable=True)
        self._set_property_value(self.general_table, "type", ctype, editable=False)
        self.bind_item_fields(self.symmetry_table, self._component, (SYMMETRY,), self._api)

    def _load_geometry(self) -> None:
        if not isValid(self.geometry_table) or not isValid(self.cross_section_table):
            return
        was_loading = self._loading
        self._loading = True
        try:
            self.bind_item_fields(self.general_table, self._component, (CONSTRUCTION,), self._api)
            self.bind_item_fields(self.geometry_table, self._component, DIMENSIONS, self._api)
            fields = cross_section_fields(self._component)
            keys = [
                self._property_key(self.cross_section_table, r)
                for r in range(self.cross_section_table.rowCount())
            ]
            if keys != [f.key for f in fields]:
                self._configure_property_table(
                    self.cross_section_table, [(f.key, f.label) for f in fields]
                )
            self.bind_item_fields(self.cross_section_table, self._component, fields, self._api)
        finally:
            self._loading = was_loading

    def _on_general_edited(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        key_item = self.general_table.item(row, 0)
        val_item = self.general_table.item(row, 1)
        if key_item is None or val_item is None:
            return
        if key_item.data(Qt.ItemDataRole.UserRole) != "name":
            return
        if not rename_from_cell(self._api, self._component, val_item.text()):
            self._load_general()
