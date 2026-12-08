from __future__ import annotations

import weakref
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api import StudioAPI, StudioEvents
from setuav_studio.model.expression import get_expression, set_expression
from setuav_studio.ui.style.icons import set_label_icon
from setuav_studio.ui.style.theme import tokens
from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input
from setuav_studio.ui.widget.table import PropertyTableMixin

from ..engine.control_surface_geometry import (
    effective_hinge_sweep,
    surface_span_info,
)
from ..engine.control_surface_geometry import (
    hinge_mode as read_hinge_mode,
)
from ..engine.control_surface_geometry import sizing_mode as read_sizing_mode

CONTROL_SURFACE_TYPES = [
    ("aileron", "Aileron"),
    ("flap", "Flap"),
    ("elevator", "Elevator"),
    ("rudder", "Rudder"),
    ("elevon", "Elevon"),
    ("ruddervator", "Ruddervator"),
]

SIZING_DRIVER_MODES = [
    ("ratio", "Ratio"),
    ("dimension", "Dimension"),
    ("area_chord", "Area + Chord"),
    ("area_span", "Area + Span"),
]

HINGE_MODES = [
    ("constant_ratio", "Constant %c"),
    ("constant_chord", "Constant Chord"),
    ("fixed_sweep", "Fixed Sweep"),
]

SYMMETRY_MODES = [
    ("auto", "Auto"),
    ("antisymmetric", "Antisymmetric"),
    ("symmetric", "Symmetric"),
    ("none", "None"),
]


class ControlSurfaceEditor(PropertyTableMixin, QWidget):
    table_scroll_policy_off = True
    table_max_visible_rows = None

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__()
        self._api = api
        self._component = component
        self._loading = False
        self._suppress_content_reload = False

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
        if self._loading or self._suppress_content_reload or self._component is None:
            return
        self.load_component(self._component)

    def _on_units_changed(self, _payload: object = None) -> None:
        if self._component is not None:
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
        layout = self._create_section("Control Surface", "geometry_add_control_surface")
        self.properties_table = self._property_table(
            [
                ("type", "Type"),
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

    def _surface_profiles(self) -> list[dict[str, Any]] | None:
        """The profile stations of the lifting surface the control surface is cut from."""
        project = self._api.project
        attach_to = self._component.get("attach_to")
        if project is None or not isinstance(attach_to, str) or not attach_to:
            return None
        surface = project.get_component(attach_to)
        if surface is None or surface.get("type") != "org.setuav.core:lifting-surface":
            return None
        profiles = surface.get("parameters", {}).get("geometry", {}).get("profiles")
        return profiles if isinstance(profiles, list) and len(profiles) >= 2 else None

    def _load_general(self) -> None:
        name = str(self._component.get("name") or self._component.get("id") or "")
        comp_type = str(self._component.get("type") or "org.setuav.core:control-surface")
        surface_id = str(self._component.get("attach_to") or "")

        self._set_property_value(self.general_table, "name", name)
        self._set_property_value(self.general_table, "type", comp_type, editable=False)

        project = self._api.project
        options: list[tuple[str, str]] = [("", "-- None --")]
        if project and isinstance(project.data.get("components"), list):
            for c in project.data["components"]:
                if isinstance(c, dict) and c.get("type") == "org.setuav.core:lifting-surface":
                    cid = str(c["id"])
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
        from ..engine.control_surface_geometry import compute_control_surface_metrics

        was_loading = self._loading
        self._loading = True
        try:
            profiles = self._surface_profiles()
            if profiles is None:
                self.properties_table.setEnabled(False)
                return
            self.properties_table.setEnabled(True)
            geom = self._geometry()
            metrics = compute_control_surface_metrics(geom, profiles)

            cs_type = str(geom.get("type") or "aileron").lower()
            sizing_mode = read_sizing_mode(geom)
            h_mode = read_hinge_mode(geom)

            deflection = float(geom.get("deflection", 0.0))
            sym_mode = str(geom.get("symmetry_mode", "auto")).lower()

            driver_keys = self._get_driver_keys_for_mode(sizing_mode)
            if h_mode == "fixed_sweep":
                driver_keys = driver_keys | {"hinge_sweep"}

            self._set_property_combo(
                self.properties_table,
                "type",
                cs_type,
                CONTROL_SURFACE_TYPES,
                lambda val: self._on_prop_combo_changed("type", val),
            )
            self._set_property_combo(
                self.properties_table,
                "sizing_mode",
                sizing_mode,
                SIZING_DRIVER_MODES,
                lambda val: self._on_prop_combo_changed("sizing_mode", val),
            )

            self._setup_param(
                "area",
                "Area",
                metrics["area_dm2"],
                get_expression(geom, "area"),
                "dm²",
                3,
                driver_keys,
            )
            self._setup_param(
                "area_ratio", "Area Ratio", metrics["area_ratio"], None, "%", 1, driver_keys
            )
            self._setup_param(
                "span_start",
                "Span start",
                metrics["span_start"],
                get_expression(geom, "span_start"),
                "mm",
                2,
                driver_keys,
            )
            self._setup_param(
                "span_end",
                "Span end",
                metrics["span_end"],
                get_expression(geom, "span_end"),
                "mm",
                2,
                driver_keys,
            )
            self._setup_param(
                "span_length",
                "Span length",
                metrics["span_length"],
                get_expression(geom, "span_length"),
                "mm",
                2,
                driver_keys,
            )
            self._setup_param(
                "eta_start",
                "Span start fraction",
                metrics["eta_start"],
                get_expression(geom, "eta_start"),
                "",
                3,
                driver_keys,
            )
            self._setup_param(
                "eta_end",
                "Span end fraction",
                metrics["eta_end"],
                get_expression(geom, "eta_end"),
                "",
                3,
                driver_keys,
            )
            self._setup_param(
                "chord_fraction",
                "Chord fraction",
                metrics["chord_fraction"],
                get_expression(geom, "chord_fraction"),
                "c",
                3,
                driver_keys,
            )
            self._setup_param(
                "chord",
                "Control chord",
                metrics["chord"],
                get_expression(geom, "chord"),
                "mm",
                2,
                driver_keys,
            )

            self._set_property_combo(
                self.properties_table,
                "hinge_mode",
                h_mode,
                HINGE_MODES,
                lambda val: self._on_prop_combo_changed("hinge_mode", val),
            )

            self._setup_param(
                "hinge_sweep",
                "Hinge sweep angle",
                metrics["hinge_sweep"],
                get_expression(geom, "hinge_sweep"),
                "°",
                2,
                driver_keys,
            )

            self._set_property_expression(
                self.properties_table,
                "deflection",
                get_expression(geom, "deflection") or deflection,
                unit="°",
                decimals=2,
                quantity="angle",
                target_data=geom,
                raw_callback=True,
                on_changed=lambda val: self._on_prop_spinbox_changed("deflection", val),
                api=self._api,
                label="Deflection angle",
            )

            self._set_property_combo(
                self.properties_table,
                "symmetry_mode",
                sym_mode,
                SYMMETRY_MODES,
                lambda val: self._on_prop_combo_changed("symmetry_mode", val),
            )
        finally:
            self._loading = was_loading

    def _on_prop_spinbox_changed(self, key: str, value: Any) -> None:
        if self._loading or value is None:
            return
        profiles = self._surface_profiles()
        if profiles is None:
            return
        geom = self._geometry()

        cell = self._property_cell(self.properties_table, key)
        parsed = evaluate_table_cell_input(value, self._api, cell=cell, label=key)
        if parsed is None:
            return
        num_val, expr_to_store = parsed

        def change() -> None:
            set_expression(geom, key, expr_to_store)
            self._apply_spinbox_change(geom, key, num_val, profiles)

        self._edit_component(f"Edit control surface {key}", change)
        self._load_properties()

    def _apply_spinbox_change(
        self,
        geometry: dict[str, Any],
        key: str,
        value: float,
        profiles: list[dict[str, Any]],
    ) -> None:
        semi_span, root_chord, *_ = surface_span_info(profiles)
        from ..engine.control_surface_geometry import solve_control_surface_from_area

        if key == "area":
            driver_mode = read_sizing_mode(geometry)
            geometry["area"] = float(value)
            solve_control_surface_from_area(geometry, float(value), profiles, driver_mode)
        elif key in {"span_start", "span_end"}:
            geometry[key] = float(value)
            paired = key.replace("span", "eta")
            geometry[paired] = round(float(value) / semi_span, 4)
            set_expression(geometry, paired, None)
        elif key == "span_length":
            start = float(geometry.get("span_start", 0.0))
            end = min(start + float(value), semi_span)
            geometry["span_end"] = round(end, 1)
            geometry["eta_end"] = round(end / semi_span, 4)
            set_expression(geometry, "span_end", None)
            set_expression(geometry, "eta_end", None)
        elif key in {"eta_start", "eta_end"}:
            geometry[key] = float(value)
            paired = key.replace("eta", "span")
            geometry[paired] = round(float(value) * semi_span, 1)
            set_expression(geometry, paired, None)
        elif key == "chord_fraction":
            geometry[key] = float(value)
            geometry["chord"] = round(float(value) * root_chord, 1)
            set_expression(geometry, "chord", None)
        elif key == "chord":
            clamped = max(float(value), 1.0)
            geometry[key] = clamped
            geometry["chord_fraction"] = round(clamped / root_chord, 3)
            set_expression(geometry, "chord_fraction", None)
        elif key in {"hinge_sweep", "deflection"}:
            geometry[key] = float(value)

    @staticmethod
    def _get_driver_keys_for_mode(sizing_mode: str) -> set[str]:
        if sizing_mode == "dimension":
            return {"span_start", "span_end", "chord"}
        if sizing_mode == "area_chord":
            return {"area", "span_start", "chord_fraction"}
        if sizing_mode == "area_span":
            return {"area", "span_start", "span_end"}
        return {"eta_start", "eta_end", "chord_fraction"}

    def _setup_param(
        self,
        key: str,
        label_text: str,
        current_val: float,
        raw_expr: str | None,
        unit: str,
        dec: int,
        driver_keys: set[str],
    ) -> None:
        is_driver = key in driver_keys
        target_row = -1
        for r in range(self.properties_table.rowCount()):
            if self._property_key(self.properties_table, r) == key:
                target_row = r
                break
        if target_row < 0:
            return

        label_item = self.properties_table.item(target_row, 0)
        if label_item:
            font = label_item.font()
            font.setBold(is_driver)
            label_item.setFont(font)
            if is_driver:
                label_item.setForeground(QApplication.palette().text())
            else:
                label_item.setForeground(QColor(tokens()["text_dim"]))

        _unit_quantity = {"mm": "length", "°": "angle", "dm²": "area"}
        quantity = _unit_quantity.get(unit)
        if is_driver:
            val_to_pass = raw_expr if raw_expr else current_val
            self._set_property_expression(
                self.properties_table,
                key,
                val_to_pass,
                quantity=quantity,
                unit=unit,
                decimals=dec,
                target_data=self._geometry(),
                raw_callback=True,
                on_changed=lambda val, k=key: self._on_prop_spinbox_changed(k, val),
                api=self._api,
                label=label_text,
            )
        else:
            from setuav_studio.units import get_unit_manager

            self.properties_table.removeCellWidget(target_row, 1)
            val_str = get_unit_manager().format_value(current_val, unit, dec)
            val_item = self.properties_table.item(target_row, 1)
            if not val_item:
                val_item = QTableWidgetItem(val_str)
                self.properties_table.setItem(target_row, 1, val_item)
            else:
                val_item.setText(val_str)
            val_item.setForeground(QColor(tokens()["text_dim"]))
            val_item.setFlags(val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            val_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def _on_prop_combo_changed(self, key: str, value: str) -> None:
        if self._loading:
            return
        geom = self._geometry()
        profiles = self._surface_profiles() if key == "hinge_mode" else None

        def change() -> None:
            if key == "sizing_mode":
                active_drivers = self._get_driver_keys_for_mode(value)
                for stale_key in (
                    "area",
                    "span_start",
                    "span_end",
                    "span_length",
                    "eta_start",
                    "eta_end",
                    "chord_fraction",
                    "chord",
                ):
                    if stale_key not in active_drivers:
                        set_expression(geom, stale_key, None)
            elif key == "hinge_mode":
                if value != "fixed_sweep":
                    set_expression(geom, "hinge_sweep", None)
                elif (
                    read_hinge_mode(geom) != "fixed_sweep"
                    and get_expression(geom, "hinge_sweep") is None
                    and profiles is not None
                ):
                    geom["hinge_sweep"] = round(effective_hinge_sweep(geom, profiles), 2)
            geom[key] = value

        self._edit_component(f"Edit control surface {key}", change)
        self._load_properties()

    def _geometry(self) -> dict[str, Any]:
        params = self._component.get("parameters")
        if not isinstance(params, dict):
            params = {}
            self._component["parameters"] = params
        geom = params.get("geometry")
        if not isinstance(geom, dict):
            geom = {}
            params["geometry"] = geom
        return geom

    def _update_general(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        key = self._property_key(self.general_table, row)
        val_str = self._property_text(self.general_table, row).strip()
        if key == "name":
            if not val_str:
                was_loading = self._loading
                self._loading = True
                try:
                    self._load_general()
                finally:
                    self._loading = was_loading
                return
            if val_str == str(self._component.get("name") or ""):
                return

            def change() -> None:
                self._component["name"] = val_str

            self._edit_component("Rename control surface", change)

    def _update_surface(self, surface_id: str | None) -> None:
        if self._loading:
            return

        def change() -> None:
            # A control surface's frame is its lifting surface, so it keeps its own
            # (identity) transform when it moves to another one.
            if surface_id:
                self._component["attach_to"] = surface_id
            else:
                self._component.pop("attach_to", None)

        self._edit_component("Change control surface lifting surface", change)
        self._load_properties()

    def _edit_component(self, action_name: str, mutation: Callable[[], None]) -> None:
        self._suppress_content_reload = True
        try:
            self._api.edit_component(self._component, action_name, mutation)
        finally:
            self._suppress_content_reload = False
