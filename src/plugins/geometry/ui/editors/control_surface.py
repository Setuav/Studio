from __future__ import annotations

from typing import Any

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from setuav_studio.api import StudioAPI, StudioEvents
from setuav_studio.ui.style.carbon import TextRole, text_font
from setuav_studio.ui.style.theme import tokens
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.table import PropertyTableMixin, rename_from_cell

from ...fields.control_surface import FUNCTION, sizing_fields

_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"


class ControlSurfaceEditor(PropertyTableMixin, QWidget):
    table_scroll_policy_off = True
    table_max_visible_rows = None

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
        self._create_properties_section()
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

    def _on_project_content_changed(self, _project: object = None) -> None:
        if self._loading:
            return
        self.load_component(self._component)

    def _on_units_changed(self, _payload: object = None) -> None:
        self._load_properties()

    def load_component(self, component: dict[str, Any]) -> None:
        self._loading = True
        try:
            self._component = component
            self._load_general()
            self._load_properties()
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
                ("attach_to", "Lifting Surface"),
                (FUNCTION.key, FUNCTION.label),
            ]
        )
        self.general_table.cellChanged.connect(self._update_general)
        layout.addWidget(self.general_table)

    def _create_properties_section(self) -> None:
        layout = self._create_section("Control Surface", "geometry_add_control_surface")
        self.properties_table = self._property_table(
            [
                ("sizing_mode", "Sizing Driver Mode"),
                ("area", "Area"),
                ("area_ratio", "Area Ratio"),
                ("span_start", "Span Start"),
                ("span_end", "Span End"),
                ("span_length", "Span Length"),
                ("eta_start", "Eta Start"),
                ("eta_end", "Eta End"),
                ("chord_fraction", "Chord Fraction"),
                ("chord", "Control Chord"),
                ("hinge_mode", "Hinge Mode"),
                ("hinge_sweep", "Hinge Sweep"),
                ("deflection", "Deflection Angle"),
                ("symmetry_mode", "Symmetry Mode"),
            ]
        )
        layout.addWidget(self.properties_table)

    def _surface(self) -> dict[str, Any] | None:
        """The lifting surface the control surface is cut from."""
        project = self._api.project
        surface_id = str(self._component.get("attach_to") or "")
        surface = project.get_component(surface_id) if project is not None and surface_id else None
        if surface is None or surface.get("type") != _LIFTING_SURFACE_TYPE:
            return None
        return surface

    def _load_general(self) -> None:
        name = str(self._component.get("name") or self._component.get("id") or "")
        comp_type = str(self._component.get("type") or "org.setuav.core:control-surface")
        surface = self._surface()
        surface_name = str(surface.get("name") or surface["id"]) if surface else "-- None --"

        self._set_property_value(self.general_table, "name", name)
        self._set_property_value(self.general_table, "type", comp_type, editable=False)
        self._set_property_value(self.general_table, "attach_to", surface_name, editable=False)

    def _load_properties(self) -> None:
        if not isValid(self.properties_table):
            return
        was_loading = self._loading
        self._loading = True
        try:
            self.bind_item_fields(self.general_table, self._component, (FUNCTION,), self._api)
            if self._surface() is None:
                self.properties_table.setEnabled(False)
                return
            self.properties_table.setEnabled(True)
            fields = sizing_fields(self._component)
            self.bind_item_fields(self.properties_table, self._component, fields, self._api)
            # The values set are headed; the measured ones are dimmed.
            set_keys = {f.key for f in fields if f.measure is None or f.apply is not None}
            for row in range(self.properties_table.rowCount()):
                label = self.properties_table.item(row, 0)
                if label is None:
                    continue
                is_set = self._property_key(self.properties_table, row) in set_keys
                label.setFont(text_font(TextRole.HEADING if is_set else TextRole.BODY))
                label.setForeground(
                    QApplication.palette().text() if is_set else QColor(tokens()["text_dim"])
                )
        finally:
            self._loading = was_loading

    def _update_general(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        key = self._property_key(self.general_table, row)
        val_str = self._property_text(self.general_table, row).strip()
        if key == "name" and not rename_from_cell(self._api, self._component, val_str):
            was_loading = self._loading
            self._loading = True
            try:
                self._load_general()
            finally:
                self._loading = was_loading
