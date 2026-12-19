"""Component property editor for org.setuav.core:root-fairing."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtWidgets import (
    QFrame,
    QLabel,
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

from ...engine.lifting_surface_root_fairing import resolve_parent_body
from ...fields.common import geometry_of
from ...fields.root_fairing import (
    BLEND_SPAN,
    DIRECTION,
    LEADING_EDGE,
    SHAPE,
    THICKNESS_SCALE,
    TRAILING_EDGE,
)

_ROOT_FAIRING_TYPE = "org.setuav.core:root-fairing"


class RootFairingEditor(PropertyTableMixin, QWidget):
    """Property editor for a lifting-surface Root Transition / Fairing subpart."""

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
        """All grouped parameter tables in display order."""
        return (
            self.properties_table,
            self.le_table,
            self.te_table,
            self.root_table,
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

    def _create_section(
        self, title: str, icon_name: str | None = None
    ) -> tuple[QWidget, QVBoxLayout]:
        section = QWidget()
        section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        header = SectionTitle(title)

        layout.addWidget(header)
        self._content_layout.addWidget(section)
        return section, layout

    def _create_general_section(self) -> None:
        _sec, layout = self._create_section("General", "information")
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
        self.notice_label = QLabel("")
        self.notice_label.setWordWrap(True)
        self.notice_label.setVisible(False)
        layout.addWidget(self.notice_label)

    def _create_properties_sections(self) -> None:
        # The fields of the chosen shape: a straight extension's direction or a
        # blend's span; a continuous extension has none.
        self._transition_section, layout = self._create_section(
            "Root Extension", "geometry_add_root_fairing"
        )
        self.properties_table = self._property_table([])
        layout.addWidget(self.properties_table)

        self._le_section, le_layout = self._create_section("Leading Edge", "math-curve")
        self.le_table = self._property_table([(f.key, f.label) for f in LEADING_EDGE])
        le_layout.addWidget(self.le_table)

        self._te_section, te_layout = self._create_section("Trailing Edge", "math-curve")
        self.te_table = self._property_table([(f.key, f.label) for f in TRAILING_EDGE])
        te_layout.addWidget(self.te_table)

        self._root_section, root_layout = self._create_section("Root Profile", "arrows--horizontal")
        self.root_table = self._property_table([(THICKNESS_SCALE.key, THICKNESS_SCALE.label)])
        root_layout.addWidget(self.root_table)

    def _has_body(self) -> bool | None:
        """Whether the lifting surface the extension is part of sits on a body; None
        when it is on no lifting surface."""
        project = self._api.project
        surface_id = str(self._component.get("attach_to") or "")
        surface = project.get_component(surface_id) if project is not None and surface_id else None
        if project is None or surface is None:
            return None
        return resolve_parent_body(surface, project.data.get("components")) is not None

    def _load_general(self) -> None:
        if not isValid(self.general_table):
            return
        name = str(self._component.get("name") or self._component.get("id") or "")
        comp_type = str(self._component.get("type") or _ROOT_FAIRING_TYPE)
        project = self._api.project
        wing_id = str(self._component.get("attach_to") or "")
        wing = project.get_component(wing_id) if project is not None and wing_id else None
        wing_name = str(wing.get("name") or wing_id) if wing is not None else "-- None --"

        self._set_property_value(self.general_table, "name", name)
        self._set_property_value(self.general_table, "type", comp_type, editable=False)
        self._set_property_value(self.general_table, "attach_to", wing_name, editable=False)

    def _bind(self, table: QTableWidget, fields: Sequence[ParameterField]) -> None:
        keys = [self._property_key(table, row) for row in range(table.rowCount())]
        if keys != [f.key for f in fields]:
            self._configure_property_table(table, [(f.key, f.label) for f in fields])
        self.bind_item_fields(table, self._component, fields, self._api)

    def _load_properties(self) -> None:
        if not isValid(self.properties_table):
            return
        shape = geometry_of(self._component).get("type")
        transition_fields = {"straight": (DIRECTION,), "fairing": (BLEND_SPAN,)}.get(str(shape), ())
        is_fairing = shape == "fairing"
        self._transition_section.setVisible(bool(transition_fields))
        self._le_section.setVisible(is_fairing)
        self._te_section.setVisible(is_fairing)
        self._root_section.setVisible(is_fairing)

        notice = ""
        if self._has_body() is False:
            notice = "Attach the lifting surface to a fuselage to enable root transitions."
        self.notice_label.setText(notice)
        self.notice_label.setVisible(bool(notice))

        was_loading = self._loading
        self._loading = True
        try:
            self.bind_item_fields(self.general_table, self._component, (SHAPE,), self._api)
            self._bind(self.properties_table, transition_fields)
            if is_fairing:
                self._bind(self.le_table, LEADING_EDGE)
                self._bind(self.te_table, TRAILING_EDGE)
                self._bind(self.root_table, (THICKNESS_SCALE,))
        finally:
            self._loading = was_loading

    def _update_general(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        key = self._property_key(self.general_table, row)
        if key != "name":
            return
        item = self.general_table.item(row, 1)
        if item is None:
            return
        if not rename_from_cell(self._api, self._component, item.text()):
            self._load_general()
