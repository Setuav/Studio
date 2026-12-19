"""Component property editor for org.setuav.core:tip-cap."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtWidgets import (
    QFrame,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from setuav_studio.api import ParameterField, StudioAPI, StudioEvents
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.spinbox import NoWheelComboBox
from setuav_studio.ui.widget.table import PropertyTableMixin, rename_from_cell

from ...fields.common import geometry_of
from ...fields.tip_cap import (
    CAP,
    ORIENTATION,
    RAKED,
    SCALING,
    SHAPE,
    WINGLET,
    leading_edge,
    trailing_edge,
)

_TIP_CAP_TYPE = "org.setuav.core:tip-cap"
_WINGLET_SECTIONS = ("Geometry", "Leading Edge", "Trailing Edge", "Orientation", "Scaling")


class TipCapEditor(PropertyTableMixin, QWidget):
    """Property editor for a lifting-surface Tip Cap subpart.

    General holds the cap's identity and its shape; the sections below show the
    parameters of the chosen shape.
    """

    table_combo_cls = NoWheelComboBox
    table_scroll_policy_off = True
    table_max_visible_rows = None
    table_property_text_spinbox = True

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__()
        self._api = api
        self._component = component
        self._loading = False
        self._sections: dict[str, QWidget] = {}

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(6, 6, 6, 8)
        self._content_layout.setSpacing(10)

        self._create_general_section()
        self._create_properties_sections()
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
        """The parameter tables of the tip cap's shape, in display order."""
        if geometry_of(self._component).get("type") != "winglet":
            return (self.cap_table,)
        return (
            self.geometry_table,
            self.le_table,
            self.te_table,
            self.cant_toe_table,
            self.chord_table,
        )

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
        self._sections[title] = section
        return layout

    def _create_general_section(self) -> None:
        layout = self._create_section("General", "information")
        self.general_table = self._property_table(
            [
                ("name", "Name"),
                ("type", "Type"),
                ("attach_to", "Lifting Surface"),
                (SHAPE.key, SHAPE.label),
            ]
        )
        self.general_table.cellChanged.connect(self._update_general)
        layout.addWidget(self.general_table)

    def _create_properties_sections(self) -> None:
        cap_layout = self._create_section("Cap")
        self.cap_table = self._property_table([(f.key, f.label) for f in RAKED])
        cap_layout.addWidget(self.cap_table)

        geom_layout = self._create_section("Geometry", "geometry_add_winglet")
        self.geometry_table = self._property_table([(f.key, f.label) for f in WINGLET])
        geom_layout.addWidget(self.geometry_table)

        le_layout = self._create_section("Leading Edge", "math-curve")
        self.le_table = self._property_table([])
        le_layout.addWidget(self.le_table)

        te_layout = self._create_section("Trailing Edge", "math-curve")
        self.te_table = self._property_table([])
        te_layout.addWidget(self.te_table)

        cant_layout = self._create_section("Orientation", "compass")
        self.cant_toe_table = self._property_table([(f.key, f.label) for f in ORIENTATION])
        cant_layout.addWidget(self.cant_toe_table)

        chord_layout = self._create_section("Scaling", "arrows--horizontal")
        self.chord_table = self._property_table([(f.key, f.label) for f in SCALING])
        chord_layout.addWidget(self.chord_table)

    def _load_general(self) -> None:
        if not isValid(self.general_table):
            return
        name = str(self._component.get("name") or self._component.get("id") or "")
        comp_type = str(self._component.get("type") or _TIP_CAP_TYPE)
        project = self._api.project
        wing_id = str(self._component.get("attach_to") or "")
        wing = project.get_component(wing_id) if project is not None and wing_id else None
        wing_name = str(wing.get("name") or wing_id) if wing is not None else "-- None --"

        self._set_property_value(self.general_table, "name", name)
        self._set_property_value(self.general_table, "type", comp_type, editable=False)
        self._set_property_value(self.general_table, "attach_to", wing_name, editable=False)
        self.bind_item_fields(self.general_table, self._component, (SHAPE,), self._api)

    def _bind(self, table: QTableWidget, fields: Sequence[ParameterField]) -> None:
        keys = [self._property_key(table, row) for row in range(table.rowCount())]
        if keys != [f.key for f in fields]:
            self._configure_property_table(table, [(f.key, f.label) for f in fields])
        self.bind_item_fields(table, self._component, fields, self._api)

    def _load_properties(self) -> None:
        if not isValid(self.geometry_table):
            return
        shape = geometry_of(self._component).get("type")
        is_winglet = shape == "winglet"
        self._sections["Cap"].setVisible(not is_winglet)
        for title in _WINGLET_SECTIONS:
            self._sections[title].setVisible(is_winglet)
        was_loading = self._loading
        self._loading = True
        try:
            if not is_winglet:
                self._bind(self.cap_table, RAKED if shape == "raked" else CAP)
                return
            self._bind(self.geometry_table, WINGLET)
            self._bind(self.le_table, leading_edge(self._component))
            self._bind(self.te_table, trailing_edge(self._component))
            self._bind(self.cant_toe_table, ORIENTATION)
            self._bind(self.chord_table, SCALING)
        finally:
            self._loading = was_loading

    def _update_general(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        if self._property_key(self.general_table, row) != "name":
            return
        item = self.general_table.item(row, 1)
        if item is None:
            return
        if not rename_from_cell(self._api, self._component, item.text()):
            self._load_general()
