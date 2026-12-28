"""Propulsor editors: the propulsor itself, and its motor and propeller picked from the catalogs."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import Any

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from plugins.electrical_propulsion.components import Propulsor
from plugins.electrical_propulsion.propulsor import (
    MOTOR_TYPE_DIMENSIONS,
    has_motor,
    has_propeller,
    motor_type,
    show_arrows,
)
from plugins.electrical_propulsion.shapes import DEFAULT_PROPELLER_COLOR, default_motor_colors
from plugins.electrical_propulsion.ui.catalog_dialog import ComponentCatalogDialog
from setuav_studio.api import ParameterField, StudioAPI
from setuav_studio.model.appearance import is_hex_color
from setuav_studio.operations import OperationError, Session
from setuav_studio.ui.language import shown
from setuav_studio.ui.widget.button import (
    button_bar,
    set_button_role,
    set_native_button,
    set_swatch_button,
)
from setuav_studio.ui.widget.color_popup import pick_color
from setuav_studio.ui.widget.section import add_section
from setuav_studio.ui.widget.table import PropertyTableMixin, rename_from_cell

_ASSEMBLY = (
    Propulsor.thrust_direction,
    Propulsor.propulsion_mode,
    Propulsor.rotation_direction,
    Propulsor.mirror_rotation,
)
_MOTOR = (
    Propulsor.motor_manufacturer,
    Propulsor.motor_model,
    Propulsor.motor_kv,
    Propulsor.motor_resistance,
    Propulsor.motor_no_load_current,
    Propulsor.motor_max_current,
    Propulsor.motor_mass,
)
_MOTOR_GEOMETRY = {
    "motor_type",
    *(key for dimensions in MOTOR_TYPE_DIMENSIONS.values() for key in dimensions),
}
_PROPELLER = (
    Propulsor.propeller_catalog_id,
    Propulsor.propeller_diameter,
    Propulsor.propeller_pitch,
    Propulsor.propeller_blade_count,
    Propulsor.propeller_mass,
)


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

    def _rows(self, fields: Iterable[ParameterField]) -> list[tuple[str, str]]:
        """The rows of ``fields``: the key of each and its name."""
        plugin = self._api._plugin_of(self._component)
        return [(f.key, shown(f.label, plugin)) for f in fields]

    def _finish(self) -> None:
        self._content_layout.addStretch()
        self._load()
        self._api.on_project_content_changed(self._on_project_content_changed)
        self.destroyed.connect(
            lambda _obj=None, a=self._api, fn=self._on_project_content_changed: (
                a.remove_project_content_listener(fn)
            )
        )

    def _on_project_content_changed(self, _project: Any = None) -> None:
        if self._loading or not isValid(self):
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
        rows: list[tuple[str, str]],
        on_catalog: Any | None = None,
    ) -> QTableWidget:
        layout = add_section(self._content_layout, title)
        table = self._property_table(rows)
        layout.addWidget(table)
        if on_catalog is not None:
            button = QPushButton(self.tr("Choose {title} from Catalog…").format(title=title), self)
            set_button_role(button, "primary")
            button.clicked.connect(on_catalog)
            layout.addWidget(button_bar(button))
        return table

    def _fields(self, keys: Collection[str]) -> list[ParameterField]:
        """The propulsor's fields out of ``keys`` as they are now."""
        return [f for f in self._api.component_fields(self._component) if f.key in keys]

    def _pick(self, part: str, entry: str) -> None:
        """Make the catalog's ``entry`` the propulsor's motor or propeller; the status bar
        says why when it fails."""
        record = f"#{self._component['id']}"
        try:
            Session(self._api).run("propulsor.pick", record=record, path=part, entry=entry)
        except OperationError as error:
            self._api.show_status(str(error), "error", 6000)

    def _set_field(self, key: str, value: Any) -> None:
        """Set the field ``key``; the status bar says why when it is refused."""
        try:
            self._api.set_field(self._component, key, value)
        except ValueError as error:
            self._api.show_status(str(error), "error", 6000)
            self._load()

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
        swatch_btn.setToolTip(self.tr("Choose {title}").format(title=title.lower()))
        default_btn = QPushButton(self.tr("Default"), cell)
        default_btn.setFlat(True)
        set_native_button(default_btn)
        default_btn.setToolTip(self.tr("Reset {title} to default").format(title=title.lower()))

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

    def _set_color_param(self, param_key: str, color: str | None, _label: str) -> None:
        if not self._loading:
            self._set_field(param_key, color)


class PropulsorEditor(_PropulsorPage):
    """A propulsor's identity and assembly, whose mass sums up its motor and
    propeller; those have pages of their own."""

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__(api, component)
        self.general_table = self._create_section(
            self.tr("General"),
            [
                ("name", self.tr("Name")),
                ("type", self.tr("Type")),
            ],
        )
        self.general_table.cellChanged.connect(self._update_name)
        self.assembly_table = self._create_section(
            self.tr("Assembly"),
            [
                *self._rows((*_ASSEMBLY, Propulsor.show_arrows)),
                ("mass", self.tr("Mass [Motor + Propeller]")),
                ("motor", self.tr("Motor")),
                ("propeller", self.tr("Propeller")),
            ],
        )
        arrows_row = next(
            r
            for r in range(self.assembly_table.rowCount())
            if self._property_key(self.assembly_table, r) == "show_arrows"
        )
        arrows_cell = QWidget(self.assembly_table)
        arrows_layout = QHBoxLayout(arrows_cell)
        arrows_layout.setContentsMargins(6, 0, 6, 0)
        self.show_arrows_checkbox = QCheckBox(arrows_cell)
        self.show_arrows_checkbox.setToolTip(
            self.tr("Show 3D rotation and thrust direction arrows in the viewport")
        )
        self.show_arrows_checkbox.toggled.connect(self._on_show_arrows_changed)
        arrows_layout.addWidget(self.show_arrows_checkbox)
        arrows_layout.addStretch(1)
        self.assembly_table.setCellWidget(arrows_row, 1, arrows_cell)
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
            self.bind_item_fields(self.assembly_table, component, _ASSEMBLY, self._api)
            mirror_widget = self._property_cell_widget("mirror_rotation")
            if mirror_widget is not None:
                mirror_widget.setEnabled(self._api.mirror_plane(component) is not None)
            self.show_arrows_checkbox.setChecked(show_arrows(params))
            self._set_property_spinbox(
                self.assembly_table,
                "mass",
                float(component["mass"]),
                quantity="mass",
                unit="g",
                decimals=1,
                label=self.tr("Mass"),
                read_only=True,
            )
            motor = str(params["motor_model"]) if has_motor(params) else self.tr("Not selected")
            propeller = (
                str(params["propeller_catalog_id"])
                if has_propeller(params)
                else self.tr("Not selected")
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
        if not rename_from_cell(
            self._api, self._component, self._property_text(self.general_table, row)
        ):
            self._load()

    def _property_cell_widget(self, key: str) -> QWidget | None:
        row = next(
            r
            for r in range(self.assembly_table.rowCount())
            if self._property_key(self.assembly_table, r) == key
        )
        return self.assembly_table.cellWidget(row, 1)

    def _on_show_arrows_changed(self, checked: bool) -> None:
        if not self._loading:
            self._set_field("show_arrows", bool(checked))


class PropulsorMotorEditor(_PropulsorPage):
    """The propulsor's motor: picked from the catalog, with an editable mass, and its
    geometry, which the catalog does not have."""

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__(api, component)
        self.motor_table = self._create_section(
            self.tr("Motor"),
            self._rows(_MOTOR),
            self._open_catalog,
        )
        self.geometry_table = self._create_section(self.tr("Geometry"), [])
        self.appearance_table = self._create_section(
            self.tr("Appearance"),
            [
                ("motor_color", self.tr("Body Color")),
                ("motor_accent_color", self.tr("Top Color")),
            ],
        )
        self.body_color_button, self.default_body_color_button = self._add_color_row(
            self.appearance_table,
            0,
            "motor_color",
            self.tr("Motor Body Color"),
            lambda: default_motor_colors(motor_type(self._component["parameters"]))[0],
        )
        self.top_color_button, self.default_top_color_button = self._add_color_row(
            self.appearance_table,
            1,
            "motor_accent_color",
            self.tr("Motor Top Color"),
            lambda: default_motor_colors(motor_type(self._component["parameters"]))[1],
        )
        self._finish()

    def _load(self) -> None:
        self._loading = True
        try:
            params = self._component["parameters"]
            geometry = self._fields(_MOTOR_GEOMETRY)
            self.show_item_fields(self.geometry_table, self._component, geometry, self._api)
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
                str(params["motor_model"])
                if picked
                else self.tr("Not selected: pick one from the catalog"),
                editable=False,
            )
            values = self._fields({f.key for f in _MOTOR[2:]})
            self.bind_item_fields(self.motor_table, self._component, values, self._api)
        finally:
            self._loading = False

    def _open_catalog(self) -> None:
        dialog = ComponentCatalogDialog(component_type="motor", parent=self.window())
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected_motor:
            return
        self._pick("motor", dialog.selected_motor.id)


class PropulsorPropellerEditor(_PropulsorPage):
    """The propulsor's propeller: picked from the catalog, with a mass entered by hand."""

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__(api, component)
        self.propeller_table = self._create_section(
            self.tr("Propeller"),
            self._rows(_PROPELLER),
            self._open_catalog,
        )
        self.appearance_table = self._create_section(
            self.tr("Appearance"),
            [("propeller_color", self.tr("Color"))],
        )
        self.color_button, self.default_color_button = self._add_color_row(
            self.appearance_table,
            0,
            "propeller_color",
            self.tr("Propeller Color"),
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
                str(params["propeller_catalog_id"])
                if picked
                else self.tr("Not selected: pick one from the catalog"),
                editable=False,
            )
            values = self._fields({f.key for f in _PROPELLER[1:]})
            self.bind_item_fields(self.propeller_table, self._component, values, self._api)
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
        self._pick("propeller", dialog.selected_propeller.metadata.id)


__all__ = [
    "PropulsorEditor",
    "PropulsorMotorEditor",
    "PropulsorPropellerEditor",
]
