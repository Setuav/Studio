"""Propulsor editors: the propulsor itself, and its motor and propeller picked from the catalogs."""

from __future__ import annotations

import weakref
from typing import Any

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from plugins.electrical_propulsion.catalog_dialog import ComponentCatalogDialog
from plugins.electrical_propulsion.models.propulsor import (
    PROPULSOR_SYMMETRY_OPTIONS,
    PropulsorModel,
    has_motor,
    has_propeller,
    is_propulsor_mirrored,
    motor_geometry_keys,
    motor_type,
    motor_type_parameters,
)
from plugins.electrical_propulsion.shapes import DEFAULT_PROPELLER_COLOR, default_motor_colors
from setuav_studio.api import ParameterField, StudioAPI
from setuav_studio.model.appearance import is_hex_color
from setuav_studio.model.expression import set_expression
from setuav_studio.ui.widget.button import (
    button_bar,
    set_button_role,
    set_native_button,
    set_swatch_button,
)
from setuav_studio.ui.widget.color_popup import pick_color
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.table import PropertyTableMixin

MOTOR_SELECTION_KIND = "propulsor-motor"
PROPELLER_SELECTION_KIND = "propulsor-propeller"

_FIELDS = {field.key: field for field in PropulsorModel.get_scalar_fields()}
_NOT_SELECTED = "Not selected: pick one from the catalog"


class _PropulsorPage(PropertyTableMixin, QWidget):
    """Scrollable page of property sections that edit one propulsor."""

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__()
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

    def _finish(self) -> None:
        self._content_layout.addStretch()
        self._load()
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

    def _on_project_content_changed(self, _project: Any = None) -> None:
        if self._loading:
            return
        comp_id = str(self._component.get("id") or "")
        if comp_id and self._api.project is not None:
            live = self._api.project.get_component(comp_id)
            if live is None:
                return
            self._component = live
        self._load()

    def _load(self) -> None:
        raise NotImplementedError

    def _create_section(
        self,
        title: str,
        icon_name: str,
        rows: list[tuple[str, str]],
        on_catalog: Any | None = None,
    ) -> QTableWidget:
        section = QWidget()
        section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        header = SectionTitle(title)
        layout.addWidget(header)
        table = self._property_table(rows)
        layout.addWidget(table)
        if on_catalog is not None:
            button = QPushButton(f"Choose {title} from Catalog…", self)
            set_button_role(button, "primary")
            button.clicked.connect(on_catalog)
            layout.addWidget(button_bar(button))
        self._content_layout.addWidget(section)
        return table

    def _load_number(self, table: QTableWidget, key: str, *, editable: bool) -> None:
        field: ParameterField = _FIELDS[key]
        value = self._component["parameters"][key]
        self._set_property_spinbox(
            table,
            key,
            "" if value is None else value,
            min_val=field.min_value if field.min_value is not None else -1e6,
            max_val=field.max_value if field.max_value is not None else 1e6,
            step=1.0 if field.field_type is int else 0.1,
            decimals=field.decimals,
            quantity=field.quantity,
            unit=field.unit,
            target_data=self._component["parameters"],
            on_changed=lambda v, k=key, t=table: self._on_param_changed(t, k, v),
            read_only=not editable,
        )

    def _on_param_changed(self, table: QTableWidget, key: str, value: Any) -> None:
        if self._loading:
            return
        cell = self._property_cell(table, key)
        expr_to_store = cell.stored_expression() if cell is not None else None
        number = float(value)

        def apply_edit() -> None:
            params = self._component["parameters"]
            set_expression(params, key, expr_to_store)
            params[key] = int(number) if _FIELDS[key].field_type is int else number

        self._api.edit_component(self._component, f"Set {key}", apply_edit)

    def _add_color_row(
        self,
        table: QTableWidget,
        row: int,
        param_key: str,
        title: str,
        default_getter: Any,
    ) -> tuple[QPushButton, QPushButton]:
        cell = QWidget(table)
        cell_layout = QHBoxLayout(cell)
        cell_layout.setContentsMargins(2, 1, 2, 1)
        cell_layout.setSpacing(4)
        swatch_btn = QPushButton(cell)
        swatch_btn.setToolTip(f"Choose {title.lower()}")
        default_btn = QPushButton("Default", cell)
        default_btn.setFlat(True)
        set_native_button(default_btn)
        default_btn.setToolTip(f"Reset {title.lower()} to default")

        def choose() -> None:
            current_hex = self._resolved_color(param_key, str(default_getter()))
            chosen = pick_color(QColor(current_hex), swatch_btn, title)
            if chosen is not None:
                self._set_color_param(param_key, chosen.name().upper(), title)

        def reset() -> None:
            self._set_color_param(param_key, None, title)

        swatch_btn.clicked.connect(choose)
        default_btn.clicked.connect(reset)
        cell_layout.addWidget(swatch_btn, 1)
        cell_layout.addWidget(default_btn)
        table.setCellWidget(row, 1, cell)
        return swatch_btn, default_btn

    def _resolved_color(self, param_key: str, default_hex: str) -> str:
        raw = self._component["parameters"].get(param_key)
        return str(raw).upper() if is_hex_color(raw) else default_hex

    def _refresh_color_row(
        self,
        swatch_btn: QPushButton,
        default_btn: QPushButton,
        param_key: str,
        default_hex: str,
    ) -> None:
        raw = self._component["parameters"].get(param_key)
        color = str(raw).upper() if is_hex_color(raw) else default_hex
        swatch_btn.setText(color)
        set_swatch_button(swatch_btn, color)
        default_btn.setEnabled(is_hex_color(raw))

    def _set_color_param(self, param_key: str, color: str | None, label: str) -> None:
        if self._loading:
            return

        def apply_edit() -> None:
            self._component["parameters"][param_key] = color

        self._api.edit_component(self._component, f"Set {label}", apply_edit)


class PropulsorEditor(_PropulsorPage):
    """A propulsor's identity and assembly, whose mass sums up its motor and
    propeller; those have pages of their own."""

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__(api, component)
        self.general_table = self._create_section(
            "General",
            "information",
            [
                ("name", "Name"),
                ("type", "Type"),
            ],
        )
        self.general_table.cellChanged.connect(self._update_name)
        self.assembly_table = self._create_section(
            "Assembly",
            "propulsion_propulsor",
            [
                ("symmetry", "Symmetry"),
                ("mass", "Mass [Motor + Propeller]"),
                ("motor", "Motor"),
                ("propeller", "Propeller"),
            ],
        )
        self._finish()

    def _load(self) -> None:
        self._loading = True
        try:
            component = self._component
            params = component["parameters"]
            self._set_property_value(self.general_table, "name", str(component.get("name") or ""))
            self._set_property_value(
                self.general_table, "type", str(component["type"]), editable=False
            )
            raw_sym = params.get("symmetry")
            sym_val = (
                str(raw_sym)
                if raw_sym is not None
                else ("bilateral" if is_propulsor_mirrored(params) else "single")
            )
            self._set_property_combo(
                self.assembly_table,
                "symmetry",
                sym_val,
                list(PROPULSOR_SYMMETRY_OPTIONS),
                self._on_symmetry_changed,
            )
            self._set_property_spinbox(
                self.assembly_table,
                "mass",
                float(component["mass"]),
                quantity="mass",
                unit="g",
                decimals=1,
                label="Mass",
                read_only=True,
            )
            motor = str(params["motor_model"]) if has_motor(params) else "Not selected"
            propeller = (
                str(params["propeller_catalog_id"]) if has_propeller(params) else "Not selected"
            )
            self._set_property_value(self.assembly_table, "motor", motor, editable=False)
            self._set_property_value(self.assembly_table, "propeller", propeller, editable=False)
        finally:
            self._loading = False

    def _update_name(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        if self._property_key(self.general_table, row) != "name":
            return
        name = self._property_text(self.general_table, row).strip()
        if not name:
            self._load()
            return
        if name == str(self._component.get("name") or ""):
            return

        def apply_edit() -> None:
            self._component["name"] = name

        self._api.edit_component(self._component, "Edit name", apply_edit)

    def _on_symmetry_changed(self, symmetry: str) -> None:
        if self._loading:
            return

        def apply_edit() -> None:
            self._component["parameters"]["symmetry"] = symmetry

        self._api.edit_component(self._component, "Change propulsor symmetry", apply_edit)


class PropulsorMotorEditor(_PropulsorPage):
    """The propulsor's motor: picked from the catalog, with an editable mass, and its
    geometry, which the catalog does not have."""

    _KEYS = (
        "motor_manufacturer",
        "motor_model",
        "motor_kv",
        "motor_resistance",
        "motor_no_load_current",
        "motor_max_current",
        "motor_mass",
    )

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__(api, component)
        self.motor_table = self._create_section(
            "Motor",
            "propulsion_motor",
            [(key, _FIELDS[key].label) for key in self._KEYS],
            self._open_catalog,
        )
        self.geometry_table = self._create_section("Geometry", "propulsion_motor", [])
        self.appearance_table = self._create_section(
            "Appearance",
            "view_colored",
            [
                ("motor_color", "Body Color"),
                ("motor_accent_color", "Top Color"),
            ],
        )
        self.body_color_button, self.default_body_color_button = self._add_color_row(
            self.appearance_table,
            0,
            "motor_color",
            "Motor Body Color",
            lambda: default_motor_colors(motor_type(self._component["parameters"]))[0],
        )
        self.top_color_button, self.default_top_color_button = self._add_color_row(
            self.appearance_table,
            1,
            "motor_accent_color",
            "Motor Top Color",
            lambda: default_motor_colors(motor_type(self._component["parameters"]))[1],
        )
        self._finish()

    def _load(self) -> None:
        self._loading = True
        try:
            params = self._component["parameters"]
            self.bind_parametric_properties(
                self.geometry_table,
                params,
                [_FIELDS[key] for key in ("motor_type", *motor_geometry_keys(params))],
                on_changed=self._on_geometry_changed,
                api=self._api,
            )
            body_default, top_default = default_motor_colors(motor_type(params))
            self._refresh_color_row(
                self.body_color_button,
                self.default_body_color_button,
                "motor_color",
                body_default,
            )
            self._refresh_color_row(
                self.top_color_button,
                self.default_top_color_button,
                "motor_accent_color",
                top_default,
            )
            picked = has_motor(params)
            self._set_property_value(
                self.motor_table,
                "motor_manufacturer",
                str(params["motor_manufacturer"] or "") if picked else "",
                editable=False,
            )
            self._set_property_value(
                self.motor_table,
                "motor_model",
                str(params["motor_model"]) if picked else _NOT_SELECTED,
                editable=False,
            )
            for key in self._KEYS[2:]:
                self._load_number(self.motor_table, key, editable=picked and key == "motor_mass")
        finally:
            self._loading = False

    def _on_geometry_changed(self, key: str, value: Any, expression: str | None) -> None:
        if self._loading:
            return

        def apply_edit() -> None:
            params = self._component["parameters"]
            if key == "motor_type":
                # Another type has other dimensions; it starts from its own.
                dimensions = motor_type_parameters(str(value))
                for name in dimensions:
                    set_expression(params, name, None)
                params.update(dimensions)
                return
            set_expression(params, key, expression)
            params[key] = value

        self._api.edit_component(self._component, f"Set {_FIELDS[key].label}", apply_edit)

    def _open_catalog(self) -> None:
        dialog = ComponentCatalogDialog(component_type="motor", parent=self.window())
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected_motor:
            return
        motor = dialog.selected_motor

        def apply_edit() -> None:
            params = self._component["parameters"]
            for key in self._KEYS:
                set_expression(params, key, None)
            params.update(
                motor_manufacturer=motor.manufacturer or None,
                motor_model=motor.name,
                motor_kv=float(motor.kv),
                motor_resistance=float(motor.resistance),
                motor_no_load_current=float(motor.io),
                motor_max_current=float(motor.max_current),
                motor_mass=float(motor.weight_g),
            )

        self._api.edit_component(self._component, f"Pick motor '{motor.name}'", apply_edit)


class PropulsorPropellerEditor(_PropulsorPage):
    """The propulsor's propeller: picked from the catalog, with a mass entered by hand."""

    _KEYS = (
        "propeller_catalog_id",
        "propeller_diameter",
        "propeller_pitch",
        "propeller_blade_count",
        "propeller_mass",
    )

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__(api, component)
        self.propeller_table = self._create_section(
            "Propeller",
            "propulsion_propeller",
            [(key, _FIELDS[key].label) for key in self._KEYS],
            self._open_catalog,
        )
        self.appearance_table = self._create_section(
            "Appearance",
            "view_colored",
            [("propeller_color", "Color")],
        )
        self.color_button, self.default_color_button = self._add_color_row(
            self.appearance_table,
            0,
            "propeller_color",
            "Propeller Color",
            lambda: DEFAULT_PROPELLER_COLOR,
        )
        self._finish()

    def _load(self) -> None:
        self._loading = True
        try:
            params = self._component["parameters"]
            picked = has_propeller(params)
            self._set_property_value(
                self.propeller_table,
                "propeller_catalog_id",
                str(params["propeller_catalog_id"]) if picked else _NOT_SELECTED,
                editable=False,
            )
            for key in self._KEYS[1:]:
                self._load_number(
                    self.propeller_table, key, editable=picked and key == "propeller_mass"
                )
            self._refresh_color_row(
                self.color_button,
                self.default_color_button,
                "propeller_color",
                DEFAULT_PROPELLER_COLOR,
            )
        finally:
            self._loading = False

    def _open_catalog(self) -> None:
        dialog = ComponentCatalogDialog(component_type="propeller", parent=self.window())
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected_propeller:
            return
        propeller = dialog.selected_propeller

        def apply_edit() -> None:
            params = self._component["parameters"]
            for key in self._KEYS[:-1]:
                set_expression(params, key, None)
            params.update(
                propeller_catalog_id=propeller.metadata.id,
                propeller_diameter=round(propeller.diameter_m * 1000.0, 1),
                propeller_pitch=round(propeller.pitch_m * 1000.0, 1),
                propeller_blade_count=int(propeller.metadata.blade_count),
            )

        self._api.edit_component(
            self._component, f"Pick propeller '{propeller.metadata.id}'", apply_edit
        )


def propulsor_part_nodes(component: dict[str, Any]) -> tuple[dict[str, str], ...]:
    """Selections of a propulsor's motor and propeller nodes in the project tree.

    The nodes are named after their part; the picked catalog model shows in the editor.
    """
    component_id = str(component["id"])
    return (
        {
            "kind": MOTOR_SELECTION_KIND,
            "id": f"{component_id}:motor",
            "component_id": component_id,
            "name": "Motor",
        },
        {
            "kind": PROPELLER_SELECTION_KIND,
            "id": f"{component_id}:propeller",
            "component_id": component_id,
            "name": "Propeller",
        },
    )


__all__ = [
    "MOTOR_SELECTION_KIND",
    "PROPELLER_SELECTION_KIND",
    "PropulsorEditor",
    "PropulsorMotorEditor",
    "PropulsorPropellerEditor",
    "propulsor_part_nodes",
]
