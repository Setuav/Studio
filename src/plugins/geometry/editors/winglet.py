"""Component property editor for org.setuav.core:winglet."""

from __future__ import annotations

import weakref
from collections.abc import Callable
from dataclasses import asdict
from typing import Any, NamedTuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from setuav_studio.api import StudioAPI, StudioEvents
from setuav_studio.model.expression import set_expression
from setuav_studio.ui.style.icons import set_label_icon
from setuav_studio.ui.widget.spinbox import NoWheelComboBox, evaluate_table_cell_input
from setuav_studio.ui.widget.table import PropertyTableMixin

from ..engine.lifting_surface_tips import (
    WingletParameters,
    compute_winglet_projected_dimensions,
    new_winglet_geometry,
    winglet_parameters,
)

_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"
_WINGLET_TYPE = "org.setuav.core:winglet"


class _WingletField(NamedTuple):
    key: str
    label: str
    min_val: float
    max_val: float
    step: float
    decimals: int
    suffix: str


_WINGLET_FIELDS = (
    _WingletField("winglet_height", "Arc Span", 0.0, 5000.0, 10.0, 1, "mm"),
    _WingletField("cant_root", "Cant Root", -90.0, 90.0, 5.0, 1, "°"),
    _WingletField("cant_tip", "Cant Tip", -90.0, 90.0, 5.0, 1, "°"),
    _WingletField("blend_radius", "Blend Radius", 0.0, 1000.0, 5.0, 1, "mm"),
    _WingletField("le_sweep_root", "LE Sweep Root", -85.0, 85.0, 5.0, 1, "°"),
    _WingletField("le_sweep_tip", "LE Sweep Tip", -85.0, 85.0, 5.0, 1, "°"),
    _WingletField("le_curvature", "LE Curvature", -500.0, 500.0, 5.0, 1, "mm"),
    _WingletField("te_sweep_root", "TE Sweep Root", -85.0, 85.0, 5.0, 1, "°"),
    _WingletField("te_sweep_tip", "TE Sweep Tip", -85.0, 85.0, 5.0, 1, "°"),
    _WingletField("te_curvature", "TE Curvature", -500.0, 500.0, 5.0, 1, "mm"),
    _WingletField("toe_root", "Toe Root", -45.0, 45.0, 0.5, 1, "°"),
    _WingletField("toe_tip", "Toe Tip", -45.0, 45.0, 0.5, 1, "°"),
    _WingletField("root_chord_scale", "Root Chord Scale", 0.01, 5.0, 0.05, 2, "x"),
    _WingletField("tip_chord_scale", "Tip Chord Scale", 0.01, 5.0, 0.05, 2, "x"),
    _WingletField("tip_thickness_scale", "Tip Thickness Scale", 0.01, 5.0, 0.05, 2, "x"),
)

_TANGENT_ROOT_SWEEPS = frozenset({"le_sweep_root", "te_sweep_root"})
_WINGLET_FIELD_MAP = {field.key: field for field in _WINGLET_FIELDS}


class WingletEditor(PropertyTableMixin, QWidget):
    """Property editor for a lifting-surface Winglet subpart."""

    table_combo_cls = NoWheelComboBox
    table_scroll_policy_off = True
    table_max_visible_rows = None
    table_property_text_spinbox = True

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__()
        self._api = api
        self._component = component
        self._loading = False
        self._suppress_content_reload = False
        self.metric_height_val: QLabel | None = None
        self.metric_span_val: QLabel | None = None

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

        self_ref = weakref.ref(self)

        def _on_content_changed(_project: Any = None) -> None:
            editor = self_ref()
            if editor is not None:
                editor._on_project_content_changed()

        self._api.on_project_content_changed(_on_content_changed)
        self.destroyed.connect(
            lambda _obj=None, a=self._api, fn=_on_content_changed: (
                a.remove_project_content_listener(fn)
            )
        )

        self.load_component(component)

    def _on_project_content_changed(self) -> None:
        if self._loading or self._suppress_content_reload:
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

        header = QWidget()
        header.setProperty("sectionHeader", True)
        header.setFixedHeight(20)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(5)

        if icon_name:
            icon_label = QLabel()
            set_label_icon(icon_label, icon_name)
            icon_label.setFixedSize(14, 14)
            header_layout.addWidget(icon_label)

        title_label = QLabel(title)
        header_layout.addWidget(title_label)
        header_layout.addStretch()

        layout.addWidget(header)
        self._content_layout.addWidget(section)
        return layout

    def _create_general_section(self) -> None:
        layout = self._create_section("General", "fa6s.circle-info")
        self.general_table = self._property_table(
            [
                ("name", "Name"),
                ("type", "Type"),
                ("attach_to", "Lifting Surface"),
            ]
        )
        self.general_table.cellChanged.connect(self._update_general)
        layout.addWidget(self.general_table)

    def _create_properties_section(self) -> None:
        layout = self._create_section("Winglet", "geometry_add_winglet")
        self.properties_table = self._property_table([("match_wing_tangent", "Match Tangent")])
        layout.addWidget(self.properties_table)

    def _geometry(self) -> dict[str, Any]:
        params = self._component.setdefault("parameters", {})
        geom = params.get("geometry")
        if not isinstance(geom, dict):
            geom = new_winglet_geometry()
            params["geometry"] = geom
        return geom

    def _edit_component(self, description: str, change_fn: Callable[[], None]) -> None:
        self._suppress_content_reload = True
        try:
            self._api.edit_component(self._component, description, change_fn)
        finally:
            self._suppress_content_reload = False

    def _load_general(self) -> None:
        name = str(self._component.get("name") or self._component.get("id") or "")
        comp_type = str(self._component.get("type") or _WINGLET_TYPE)
        surface_id = str(self._component.get("attach_to") or "")

        self._set_property_value(self.general_table, "name", name)
        self._set_property_value(self.general_table, "type", comp_type, editable=False)

        project = self._api.project
        options: list[tuple[str, str]] = [("", "-- None --")]
        self_id = str(self._component.get("id") or "")
        occupied: set[str] = set()
        if project and isinstance(project.data.get("components"), list):
            for c in project.data["components"]:
                if (
                    isinstance(c, dict)
                    and c.get("type") == _WINGLET_TYPE
                    and str(c.get("id") or "") != self_id
                    and c.get("attach_to")
                ):
                    occupied.add(str(c["attach_to"]))
            for c in project.data["components"]:
                if isinstance(c, dict) and c.get("type") == _LIFTING_SURFACE_TYPE:
                    cid = str(c["id"])
                    if cid in occupied and cid != surface_id:
                        continue
                    cname = str(c.get("name") or cid)
                    options.append((cid, cname))

        self._set_property_combo(
            self.general_table,
            "attach_to",
            surface_id,
            options,
            self._update_surface,
        )

    def _load_properties(self) -> None:
        self.metric_height_val = None
        self.metric_span_val = None

        geom = self._geometry()
        winglet = winglet_parameters(geom)
        values = asdict(winglet)
        spin_fields = tuple(
            field
            for field in _WINGLET_FIELDS
            if not (winglet.match_wing_tangent and field.key in _TANGENT_ROOT_SWEEPS)
        )

        definitions: list[tuple[str, str]] = [("match_wing_tangent", "Match Tangent")]
        for field in spin_fields:
            definitions.append((field.key, field.label))
            if field.key == "winglet_height":
                definitions.append(("winglet_projected_metrics", ""))

        was_loading = self._loading
        self._loading = True
        try:
            self.properties_table.setRowCount(len(definitions))
            for row, (key, label) in enumerate(definitions):
                item = QTableWidgetItem(label)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setData(Qt.ItemDataRole.UserRole, key)
                self.properties_table.setItem(row, 0, item)

            self._set_property_combo(
                self.properties_table,
                "match_wing_tangent",
                "true" if winglet.match_wing_tangent else "false",
                [
                    ("true", "Yes (Continuous Tangent)"),
                    ("false", "No (Manual Angle)"),
                ],
                self._on_match_wing_tangent_changed,
            )

            for field in spin_fields:
                self._set_property_spinbox(
                    self.properties_table,
                    field.key,
                    values[field.key],
                    min_val=field.min_val,
                    max_val=field.max_val,
                    step=field.step,
                    decimals=field.decimals,
                    suffix=field.suffix,
                    target_data=geom,
                    raw_callback=True,
                    api=self._api,
                    on_changed=lambda text, k=field.key: self._on_spinbox_changed(k, text),
                )

            self._create_winglet_metrics_row()
            self._update_projected_display(winglet)
            self._fit_table_height(self.properties_table, len(definitions))
        finally:
            self._loading = was_loading

    def _create_winglet_metrics_row(self) -> None:
        metrics_row = -1
        for r in range(self.properties_table.rowCount()):
            if self._property_key(self.properties_table, r) == "winglet_projected_metrics":
                metrics_row = r
                break
        if metrics_row < 0:
            return

        height_widget = QFrame()
        h_layout = QHBoxLayout(height_widget)
        h_layout.setContentsMargins(6, 0, 6, 0)
        h_layout.setSpacing(6)
        h_layout.addWidget(QLabel("Height:"))
        self.metric_height_val = QLabel("")
        h_layout.addWidget(self.metric_height_val)
        h_layout.addStretch()

        span_widget = QFrame()
        s_layout = QHBoxLayout(span_widget)
        s_layout.setContentsMargins(6, 0, 6, 0)
        s_layout.setSpacing(6)
        s_layout.addWidget(QLabel("Span:"))
        self.metric_span_val = QLabel("")
        s_layout.addWidget(self.metric_span_val)
        s_layout.addStretch()

        val_item = QTableWidgetItem("")
        val_item.setFlags(val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.properties_table.setItem(metrics_row, 1, val_item)
        self.properties_table.setCellWidget(metrics_row, 0, height_widget)
        self.properties_table.setCellWidget(metrics_row, 1, span_widget)

    def _update_projected_display(self, winglet: WingletParameters) -> None:
        height_label = self.metric_height_val
        span_label = self.metric_span_val
        if (
            height_label is None
            or span_label is None
            or not isValid(height_label)
            or not isValid(span_label)
        ):
            return
        from setuav_studio.units import get_unit_manager

        um = get_unit_manager()
        h_proj, s_proj = compute_winglet_projected_dimensions(winglet)
        height_label.setText(um.format_value(h_proj, "length", 1))
        span_label.setText(um.format_value(s_proj, "length", 1))

    def _update_general(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        key = self._property_key(self.general_table, row)
        if key != "name":
            return
        item = self.general_table.item(row, 1)
        if item is None:
            return
        new_name = item.text().strip()
        if not new_name or new_name == str(self._component.get("name") or ""):
            return

        def change() -> None:
            self._component["name"] = new_name

        self._edit_component("Rename winglet", change)

    def _update_surface(self, surface_id: str) -> None:
        if self._loading:
            return
        current = str(self._component.get("attach_to") or "")
        if surface_id == current:
            return

        def change() -> None:
            if surface_id:
                self._component["attach_to"] = surface_id
            else:
                self._component.pop("attach_to", None)

        self._edit_component("Attach winglet to lifting surface", change)

    def _on_match_wing_tangent_changed(self, val_str: str) -> None:
        if self._loading:
            return
        geom = self._geometry()
        val_bool = val_str.lower() == "true"

        def change() -> None:
            geom["match_wing_tangent"] = val_bool

        self._edit_component("Toggle winglet match wing tangent", change)
        self._load_properties()

    def _on_spinbox_changed(self, key: str, text: object) -> None:
        if self._loading:
            return
        field = _WINGLET_FIELD_MAP[key]
        parsed = evaluate_table_cell_input(
            text,
            self._api,
            cell=self._property_cell(self.properties_table, key),
            label=field.label,
            min_val=field.min_val,
            max_val=field.max_val,
        )
        if parsed is None:
            return
        value, expression = parsed
        geom = self._geometry()

        def change() -> None:
            geom[key] = value
            set_expression(geom, key, expression)

        self._edit_component(f"Change winglet {field.label}", change)
        self._update_projected_display(winglet_parameters(geom))
