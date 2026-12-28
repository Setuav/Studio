"""Component property editor for org.setuav.core:tip-cap."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QFrame,
    QScrollArea,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from setuav_studio.api import StudioAPI, StudioEvents
from setuav_studio.ui.language import QT_TRANSLATE_NOOP
from setuav_studio.ui.widget.section import add_section, section_of
from setuav_studio.ui.widget.spinbox import NoWheelComboBox
from setuav_studio.ui.widget.table import PropertyTableMixin, rename_from_cell

from ...components import TipCap

_CAP_SECTION = QT_TRANSLATE_NOOP(
    "TipCapEditor", "Cap"
)  # of the shapes that are no winglet, with all their fields
# The sections of a winglet, with the fields each shows.
_WINGLET_SECTIONS = {
    QT_TRANSLATE_NOOP("TipCapEditor", "Geometry"): (
        "match_wing_tangent",
        "winglet_height",
        "projected_height",
        "projected_span",
        "blend_radius",
    ),
    QT_TRANSLATE_NOOP("TipCapEditor", "Leading Edge"): (
        "le_sweep_root",
        "le_sweep_tip",
        "le_curvature",
    ),
    QT_TRANSLATE_NOOP("TipCapEditor", "Trailing Edge"): (
        "te_sweep_root",
        "te_sweep_tip",
        "te_curvature",
    ),
    QT_TRANSLATE_NOOP("TipCapEditor", "Orientation"): (
        "cant_root",
        "cant_tip",
        "toe_root",
        "toe_tip",
    ),
    QT_TRANSLATE_NOOP("TipCapEditor", "Scaling"): (
        "root_chord_scale",
        "tip_chord_scale",
        "tip_thickness_scale",
    ),
}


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
        # The sections by title, and the table in each.
        self._sections: dict[str, QWidget] = {}
        self._tables: dict[str, QTableWidget] = {}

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
        return tuple(self._tables[title] for title in self._shown_sections())

    def _shown_sections(self) -> tuple[str, ...]:
        """The titles of the sections the cap's shape has."""
        winglet = self._api.get_field(self._component, "shape") == "winglet"
        return tuple(_WINGLET_SECTIONS) if winglet else (_CAP_SECTION,)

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

    def _create_general_section(self) -> None:
        layout = add_section(self._content_layout, self.tr("General"))
        self.general_table = self._property_table(
            [
                ("name", self.tr("Name")),
                ("type", self.tr("Type")),
                ("attach_to", self.tr("Lifting Surface")),
                (TipCap.shape.key, TipCap.shape.label),
            ]
        )
        self.general_table.cellChanged.connect(self._update_general)
        layout.addWidget(self.general_table)

    def _create_properties_sections(self) -> None:
        for title in (_CAP_SECTION, *_WINGLET_SECTIONS):
            layout = add_section(self._content_layout, self.tr(title))
            self._sections[title] = section_of(layout)
            self._tables[title] = self._property_table([])
            layout.addWidget(self._tables[title])

    def _load_general(self) -> None:
        if not isValid(self.general_table):
            return
        name = str(self._component.get("name") or self._component.get("id") or "")
        comp_type = str(self._component.get("type") or TipCap.COMPONENT_TYPE)
        project = self._api.project
        wing_id = str(self._component.get("attach_to") or "")
        wing = project.get_component(wing_id) if project is not None and wing_id else None
        wing_name = str(wing.get("name") or wing_id) if wing is not None else self.tr("-- None --")

        self._set_property_value(self.general_table, "name", name)
        self._set_property_value(self.general_table, "type", comp_type, editable=False)
        self._set_property_value(self.general_table, "attach_to", wing_name, editable=False)
        self.bind_item_fields(self.general_table, self._component, (TipCap.shape,), self._api)

    def _load_properties(self) -> None:
        if not all(isValid(table) for table in self._tables.values()):
            return
        fields = {f.key: f for f in self._api.component_fields(self._component)}
        del fields[TipCap.shape.key]
        shown = self._shown_sections()
        was_loading = self._loading
        self._loading = True
        try:
            for title, section in self._sections.items():
                section.setVisible(title in shown)
            for title in shown:
                keys = _WINGLET_SECTIONS.get(title, tuple(fields))
                group = [fields[key] for key in keys if key in fields]
                self.show_item_fields(self._tables[title], self._component, group, self._api)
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
