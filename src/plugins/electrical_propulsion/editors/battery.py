"""Battery pack editor: chemistry, cell capacity and pack configuration."""

from __future__ import annotations

import weakref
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

from plugins.electrical_propulsion.chemistry import CHEMISTRIES
from plugins.electrical_propulsion.models.battery import (
    BATTERY_CYLINDRICAL_OVERRIDES,
    BATTERY_OVERRIDES,
    BATTERY_POUCH_OVERRIDES,
    CELL_SIZE_AUTO,
    CELL_SIZE_OPTIONS,
    PACK_FORMAT_AUTO,
    PACK_FORMAT_CYLINDRICAL,
    PACK_FORMAT_OPTIONS,
    PACK_FORMAT_POUCH,
    BatteryGeometry,
    BatteryModel,
    BatteryPack,
    battery_geometry,
    battery_pack,
)
from setuav_studio.api import StudioAPI
from setuav_studio.model.expression import set_expression
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.table import PropertyTableMixin

# Cell properties derived from the chemistry unless overridden:
# (key, label, unit, quantity, decimals, step).
_CELL_PROPERTIES = (
    ("charge_voltage", "Charge Voltage", "V", "voltage", 2, 0.05),
    ("cell_resistance", "Cell Resistance (50% DoD)", "Ω", "resistance", 4, 0.0005),
    ("c_rate", "Continuous C-Rate", "C", None, 1, 1.0),
    ("pack_mass", "Pack Mass", "g", "mass", 1, 10.0),
)
# Read-only pack values: (key, label, unit, quantity, decimals).
_PACK_VALUES = (
    ("capacity", "Pack Capacity", "mAh", "capacity", 0),
    ("nominal_voltage", "Nominal Voltage", "V", "voltage", 1),
    ("full_voltage", "Full-Charge Voltage", "V", "voltage", 2),
    ("cutoff_voltage", "Cut-Off Voltage", "V", "voltage", 2),
    ("internal_resistance", "Internal Resistance (50% DoD)", "Ω", "resistance", 4),
    ("max_current", "Max Continuous Current", "A", "current", 1),
    ("energy", "Energy", "Wh", "energy", 1),
)
_OVERRIDE_TOOLTIP = "Check to override the value derived from the chemistry."
_GEOMETRY_OVERRIDE_TOOLTIP = "Check to override the dimension derived from the cells."
# Geometry override rows: (key, label, min_val, max_val, step, decimals).
_POUCH_GEOMETRY_PROPERTIES = (
    ("pack_length", "Length (X)", 5.0, 2000.0, 1.0, 1),
    ("pack_width", "Width (Y)", 5.0, 2000.0, 1.0, 1),
    ("pack_height", "Height (Z)", 2.0, 2000.0, 1.0, 1),
    ("pack_corner_radius", "Corner Radius", 0.0, 100.0, 0.5, 1),
)
_CYLINDRICAL_GEOMETRY_PROPERTIES = (
    ("cell_diameter", "Cell Diameter", 5.0, 200.0, 0.5, 1),
    ("cell_height", "Cell Height", 10.0, 500.0, 1.0, 1),
    ("cell_spacing", "Cell Spacing", 0.0, 50.0, 0.5, 1),
)
_GEOMETRY_OVERRIDES = (*BATTERY_POUCH_OVERRIDES, *BATTERY_CYLINDRICAL_OVERRIDES)


class BatteryEditor(PropertyTableMixin, QWidget):
    """Property editor for a battery pack of one cell chemistry."""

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
        self._geometry_format: str | None = None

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
        self_ref = weakref.ref(self)

        def _on_content_changed(_project: Any = None) -> None:
            editor = self_ref()
            if editor is not None:
                editor._on_project_content_changed()

        api.on_project_content_changed(_on_content_changed)
        self.destroyed.connect(
            lambda _obj=None, a=api, fn=_on_content_changed: a.remove_project_content_listener(fn)
        )

    def _on_project_content_changed(self, _project: Any = None) -> None:
        if not self._loading:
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
            [
                ("name", "Name"),
                ("type", "Type"),
                ("chemistry", "Chemistry"),
            ]
        )
        self.general_table.cellChanged.connect(
            lambda row, column: self._update_text(self.general_table, row, column)
        )
        layout.addWidget(self.general_table)

    def _create_configuration_section(self) -> None:
        layout = self._create_section("Pack Configuration", "battery--full")
        self.config_table = self._property_table(
            [
                ("manufacturer", "Manufacturer"),
                ("model", "Model"),
                ("cell_count", "Series Count (S)"),
                ("parallel_count", "Parallel Count (P)"),
                ("cell_capacity", "Cell Capacity"),
            ]
        )
        self.config_table.cellChanged.connect(
            lambda row, column: self._update_text(self.config_table, row, column)
        )
        layout.addWidget(self.config_table)

    def _create_cell_section(self) -> None:
        layout = self._create_section("Cell Properties", "chip")
        self.cell_table = self._property_table(
            [(key, label) for key, label, *_ in _CELL_PROPERTIES]
        )
        for key, *_ in _CELL_PROPERTIES:
            item = self._label_item(self.cell_table, key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setToolTip(_OVERRIDE_TOOLTIP)
        self.cell_table.itemChanged.connect(self._on_override_toggled)
        layout.addWidget(self.cell_table)

    def _create_pack_section(self) -> None:
        layout = self._create_section("Pack Performance", "lightning")
        self.pack_table = self._property_table([(key, label) for key, label, *_ in _PACK_VALUES])
        layout.addWidget(self.pack_table)

    def _create_geometry_section(self) -> None:
        layout = self._create_section("Geometry", "battery--full")
        self.geometry_table = self._property_table([("pack_format", "Pack Format")])
        self.geometry_table.itemChanged.connect(self._on_geometry_override_toggled)
        layout.addWidget(self.geometry_table)

    @staticmethod
    def _label_item(table: QTableWidget, key: str) -> QTableWidgetItem:
        for row in range(table.rowCount()):
            item = table.item(row, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == key:
                return item
        raise KeyError(key)

    def _load_battery(self) -> None:
        self._loading = True
        try:
            params = self._component["parameters"]
            self._load_general()
            self._load_configuration(params)
            try:
                pack = battery_pack(params)
                geom = battery_geometry(params)
            except ValueError as exc:
                # Keep the configuration editable so the value can be corrected.
                self._api.show_status(f"{self._component.get('name')}: {exc}", "error", 8000)
                return
            self._load_cell_properties(params, pack)
            self._load_pack_values(pack)
            self._load_geometry(params, geom)
        finally:
            self._loading = False

    def _load_general(self) -> None:
        component = self._component
        self._set_property_value(self.general_table, "name", str(component.get("name") or ""))
        self._set_property_value(
            self.general_table, "type", str(component.get("type") or ""), editable=False
        )
        self._set_property_combo(
            self.general_table,
            "chemistry",
            str(component["parameters"]["chemistry"]),
            list(CHEMISTRIES),
            self._on_chemistry_changed,
        )

    def _load_configuration(self, params: dict[str, Any]) -> None:
        for key in ("manufacturer", "model"):
            self._set_property_value(self.config_table, key, str(self._component.get(key) or ""))
        # The model's fields set the ranges, so typed values and formulas agree.
        for field in (BatteryModel.cell_count, BatteryModel.parallel_count):
            self._set_property_spinbox(
                self.config_table,
                field.key,
                params[field.key],
                min_val=float(field.min_value or 0),
                max_val=float(field.max_value or 0),
                step=1,
                decimals=0,
                target_data=params,
                on_changed=lambda v, k=field.key: self._on_param_changed(self.config_table, k, v),
            )
        capacity = BatteryModel.cell_capacity
        self._set_property_spinbox(
            self.config_table,
            "cell_capacity",
            float(params["cell_capacity"]),
            min_val=float(capacity.min_value or 0),
            max_val=float(capacity.max_value or 0),
            step=100.0,
            decimals=0,
            quantity="capacity",
            unit="mAh",
            target_data=params,
            on_changed=lambda v: self._on_param_changed(self.config_table, "cell_capacity", v),
        )

    def _load_cell_properties(self, params: dict[str, Any], pack: BatteryPack) -> None:
        profile = pack.profile
        values = {
            "charge_voltage": pack.charge_voltage_v,
            "cell_resistance": pack.cell_resistance_ohm,
            "c_rate": pack.c_rate,
            "pack_mass": pack.mass_g,
        }
        limits = {
            "charge_voltage": (profile.min_charge_voltage_v, profile.max_charge_voltage_v),
            "cell_resistance": (1e-5, 10.0),
            "c_rate": (0.1, 500.0),
            "pack_mass": (1.0, 1e6),
        }
        for key, _label, unit, quantity, decimals, step in _CELL_PROPERTIES:
            overridden = params[key] is not None
            self._label_item(self.cell_table, key).setCheckState(
                Qt.CheckState.Checked if overridden else Qt.CheckState.Unchecked
            )
            min_val, max_val = limits[key]
            self._set_property_spinbox(
                self.cell_table,
                key,
                values[key],
                min_val=min_val,
                max_val=max_val,
                step=step,
                decimals=decimals,
                quantity=quantity,
                unit=unit,
                target_data=params,
                on_changed=lambda v, k=key: self._on_param_changed(self.cell_table, k, v),
                read_only=not overridden,
            )

    def _load_pack_values(self, pack: BatteryPack) -> None:
        values = {
            "capacity": pack.capacity_mah,
            "nominal_voltage": pack.nominal_voltage_v,
            "full_voltage": pack.full_voltage_v,
            "cutoff_voltage": pack.cutoff_voltage_v,
            "internal_resistance": pack.internal_resistance_ohm,
            "max_current": pack.max_current_a,
            "energy": pack.energy_wh,
        }
        for key, _label, unit, quantity, decimals in _PACK_VALUES:
            self._set_property_spinbox(
                self.pack_table,
                key,
                values[key],
                decimals=decimals,
                quantity=quantity,
                unit=unit,
                read_only=True,
            )

    def _load_geometry(self, params: dict[str, Any], geom: BatteryGeometry) -> None:
        if geom.pack_format == PACK_FORMAT_POUCH:
            specs = _POUCH_GEOMETRY_PROPERTIES
        elif geom.pack_format == PACK_FORMAT_CYLINDRICAL:
            specs = _CYLINDRICAL_GEOMETRY_PROPERTIES
        else:
            specs = ()

        if self._geometry_format != geom.pack_format:
            rows = [("pack_format", "Pack Format")]
            if geom.pack_format == PACK_FORMAT_CYLINDRICAL:
                rows.append(("cell_size", "Cell Size"))
            rows.extend((key, label) for key, label, *_ in specs)
            self._configure_property_table(self.geometry_table, rows)
            for key, *_ in specs:
                item = self._label_item(self.geometry_table, key)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setToolTip(_GEOMETRY_OVERRIDE_TOOLTIP)
            self._geometry_format = geom.pack_format

        raw_format = str(params.get("pack_format") or PACK_FORMAT_AUTO)
        self._set_property_combo(
            self.geometry_table,
            "pack_format",
            raw_format,
            list(PACK_FORMAT_OPTIONS),
            self._on_pack_format_changed,
        )
        if geom.pack_format == PACK_FORMAT_CYLINDRICAL:
            raw_cell_size = str(params.get("cell_size") or CELL_SIZE_AUTO)
            self._set_property_combo(
                self.geometry_table,
                "cell_size",
                raw_cell_size,
                list(CELL_SIZE_OPTIONS),
                self._on_cell_size_changed,
            )
        values = {
            "pack_length": geom.length_mm,
            "pack_width": geom.width_mm,
            "pack_height": geom.height_mm,
            "pack_corner_radius": geom.corner_radius_mm,
            "cell_diameter": geom.cell_diameter_mm,
            "cell_height": geom.cell_height_mm,
            "cell_spacing": geom.cell_spacing_mm,
        }
        for key, _label, min_val, max_val, step, decimals in specs:
            overridden = params.get(key) is not None
            self._label_item(self.geometry_table, key).setCheckState(
                Qt.CheckState.Checked if overridden else Qt.CheckState.Unchecked
            )
            self._set_property_spinbox(
                self.geometry_table,
                key,
                values[key],
                min_val=min_val,
                max_val=max_val,
                step=step,
                decimals=decimals,
                quantity="length",
                unit="mm",
                target_data=params,
                on_changed=lambda v, k=key: self._on_param_changed(self.geometry_table, k, v),
                read_only=not overridden,
            )

    def _update_text(self, table: QTableWidget, row: int, column: int) -> None:
        """Store an edited name, manufacturer or model."""
        if self._loading or column != 1:
            return
        key = self._property_key(table, row)
        if key not in ("name", "manufacturer", "model"):
            return
        val_text = self._property_text(table, row).strip()
        if key == "name":
            if not val_text:
                was_loading = self._loading
                self._loading = True
                try:
                    self._load_general()
                finally:
                    self._loading = was_loading
                return
            if val_text == str(self._component.get("name") or ""):
                return

        def apply_edit() -> None:
            if key == "name":
                self._component["name"] = val_text
            elif key in {"manufacturer", "model"}:
                if val_text:
                    self._component[key] = val_text
                elif key in self._component:
                    self._component.pop(key)

        self._api.edit_component(self._component, f"Edit {key}", apply_edit)

    def _on_param_changed(self, table: QTableWidget, key: str, value: Any) -> None:
        if self._loading:
            return
        cell = self._property_cell(table, key)
        expr_to_store = cell.stored_expression() if cell is not None else None
        number = float(value)

        def apply_edit() -> None:
            params = self._component["parameters"]
            set_expression(params, key, expr_to_store)
            params[key] = round(number) if key in {"cell_count", "parallel_count"} else number

        self._api.edit_component(self._component, f"Set {key}", apply_edit)
        self._load_battery()

    def _on_override_toggled(self, item: QTableWidgetItem) -> None:
        if self._loading or item.column() != 0:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        if key not in BATTERY_OVERRIDES:
            return
        params = self._component["parameters"]
        overridden = item.checkState() == Qt.CheckState.Checked
        if overridden == (params[key] is not None):
            return
        try:
            pack = battery_pack(params)
        except ValueError as exc:
            self._api.show_status(f"{self._component.get('name')}: {exc}", "error", 8000)
            was_loading = self._loading
            self._loading = True
            try:
                item.setCheckState(
                    Qt.CheckState.Checked if params[key] is not None else Qt.CheckState.Unchecked
                )
            finally:
                self._loading = was_loading
            return
        current = {
            "charge_voltage": pack.charge_voltage_v,
            "cell_resistance": pack.cell_resistance_ohm,
            "c_rate": pack.c_rate,
            "pack_mass": pack.mass_g,
        }[key]

        def apply_edit() -> None:
            set_expression(params, key, None)
            params[key] = current if overridden else None

        label = "Override" if overridden else "Use default"
        self._api.edit_component(self._component, f"{label} {key}", apply_edit)
        self._load_battery()

    def _on_chemistry_changed(self, chemistry: str) -> None:
        if self._loading:
            return

        def apply_edit() -> None:
            params = self._component["parameters"]
            params["chemistry"] = chemistry
            for key in BATTERY_OVERRIDES:
                set_expression(params, key, None)
                params[key] = None

        self._api.edit_component(
            self._component, f"Set battery chemistry '{chemistry}'", apply_edit
        )
        self._load_battery()

    def _on_pack_format_changed(self, pack_format: str) -> None:
        if self._loading:
            return

        def apply_edit() -> None:
            self._component["parameters"]["pack_format"] = pack_format

        self._api.edit_component(
            self._component, f"Set battery pack format '{pack_format}'", apply_edit
        )
        self._load_battery()

    def _on_cell_size_changed(self, cell_size: str) -> None:
        if self._loading:
            return

        def apply_edit() -> None:
            params = self._component["parameters"]
            params["cell_size"] = cell_size
            for key in ("cell_diameter", "cell_height"):
                set_expression(params, key, None)
                params[key] = None

        self._api.edit_component(
            self._component, f"Set battery cell size '{cell_size}'", apply_edit
        )
        self._load_battery()

    def _on_geometry_override_toggled(self, item: QTableWidgetItem) -> None:
        if self._loading or item.column() != 0:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        if key not in _GEOMETRY_OVERRIDES:
            return
        params = self._component["parameters"]
        overridden = item.checkState() == Qt.CheckState.Checked
        if overridden == (params.get(key) is not None):
            return
        try:
            geom = battery_geometry(params)
        except ValueError as exc:
            self._api.show_status(f"{self._component.get('name')}: {exc}", "error", 8000)
            was_loading = self._loading
            self._loading = True
            try:
                item.setCheckState(
                    Qt.CheckState.Checked
                    if params.get(key) is not None
                    else Qt.CheckState.Unchecked
                )
            finally:
                self._loading = was_loading
            return
        current = {
            "pack_length": geom.length_mm,
            "pack_width": geom.width_mm,
            "pack_height": geom.height_mm,
            "pack_corner_radius": geom.corner_radius_mm,
            "cell_diameter": geom.cell_diameter_mm,
            "cell_height": geom.cell_height_mm,
            "cell_spacing": geom.cell_spacing_mm,
        }[key]

        def apply_edit() -> None:
            set_expression(params, key, None)
            params[key] = current if overridden else None

        label = "Override" if overridden else "Use default"
        self._api.edit_component(self._component, f"{label} {key}", apply_edit)
        self._load_battery()
