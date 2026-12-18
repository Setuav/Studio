"""Component property editor for org.setuav.core:boom."""

from __future__ import annotations

import weakref
from collections.abc import Callable
from dataclasses import replace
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

from setuav_studio.api import ParameterField, StudioAPI, StudioEvents
from setuav_studio.model.expression import set_expression
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.spinbox import NoWheelComboBox
from setuav_studio.ui.widget.table import PropertyTableMixin

from ...engine.boom_geometry import BOOM_DEFAULTS, boom_parameters, new_boom_geometry

_BOOM_TYPE = "org.setuav.core:boom"

_SYMMETRY_OPTIONS = (
    ("auto", "Follow Parent"),
    ("bilateral", "Bilateral"),
    ("single", "Single"),
)

_CONSTRUCTION_OPTIONS = (
    ("tube", "Tube"),
    ("lofted", "Lofted"),
)

_CROSS_SECTION_OPTIONS = (
    ("circle", "Round"),
    ("square", "Square"),
)

# The main choice of a boom, shown in General: it decides the cross-section fields.
_CONSTRUCTION_FIELD = ParameterField(
    key="construction",
    label="Construction",
    field_type=str,
    default=BOOM_DEFAULTS.construction,
    options=_CONSTRUCTION_OPTIONS,
)

_DIMENSION_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="length",
        label="Length",
        quantity="length",
        default=BOOM_DEFAULTS.length,
        min_value=1.0,
        max_value=20000.0,
        step=10.0,
        decimals=1,
    ),
    ParameterField(
        key="forward_extension",
        label="Forward Extension",
        quantity="length",
        default=BOOM_DEFAULTS.forward_extension,
        min_value=0.0,
        max_value=20000.0,
        step=10.0,
        decimals=1,
    ),
    ParameterField(
        key="aft_length",
        label="Aft Length",
        quantity="length",
        default=BOOM_DEFAULTS.aft_length,
        decimals=1,
        readonly=True,
    ),
)

_TUBE_ROUND_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="cross_section",
        label="Profile",
        field_type=str,
        default=BOOM_DEFAULTS.cross_section,
        options=_CROSS_SECTION_OPTIONS,
    ),
    ParameterField(
        key="diameter",
        label="Diameter",
        quantity="length",
        default=BOOM_DEFAULTS.diameter,
        min_value=1.0,
        max_value=5000.0,
        step=1.0,
        decimals=1,
    ),
    ParameterField(
        key="inner_diameter",
        label="Inner Diameter",
        quantity="length",
        default=0.0,
        min_value=0.0,
        max_value=5000.0,
        step=1.0,
        decimals=1,
        tooltip="Bore of the tube, the room for cables. 0 for a solid rod.",
    ),
)

_TUBE_SQUARE_FIELDS: tuple[ParameterField, ...] = (
    _TUBE_ROUND_FIELDS[0],
    ParameterField(
        key="diameter",
        label="Width",
        quantity="length",
        default=BOOM_DEFAULTS.diameter,
        min_value=1.0,
        max_value=5000.0,
        step=1.0,
        decimals=1,
    ),
    replace(
        _TUBE_ROUND_FIELDS[2],
        label="Inner Width",
        tooltip="Inside width of the tube, the room for cables. 0 for a solid rod.",
    ),
)

_LOFTED_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="root_diameter",
        label="Root Diameter",
        quantity="length",
        default=BOOM_DEFAULTS.root_diameter,
        min_value=1.0,
        max_value=5000.0,
        step=1.0,
        decimals=1,
    ),
    ParameterField(
        key="tip_diameter",
        label="Tip Diameter",
        quantity="length",
        default=BOOM_DEFAULTS.tip_diameter,
        min_value=1.0,
        max_value=5000.0,
        step=1.0,
        decimals=1,
    ),
    ParameterField(
        key="aspect_ratio",
        label="Height / Width Ratio",
        unit="x",
        default=BOOM_DEFAULTS.aspect_ratio,
        min_value=0.2,
        max_value=5.0,
        step=0.05,
        decimals=2,
    ),
)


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
        self._suppress_content_reload = False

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

    @property
    def property_tables(self) -> tuple[QTableWidget, ...]:
        """All grouped geometry tables in display order."""
        return (self.geometry_table, self.cross_section_table)

    def _on_project_content_changed(self) -> None:
        if self._loading or self._suppress_content_reload:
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
                (_CONSTRUCTION_FIELD.key, _CONSTRUCTION_FIELD.label),
            ]
        )
        self.general_table.cellChanged.connect(self._on_general_edited)
        layout.addWidget(self.general_table)

    def _create_geometry_sections(self) -> None:
        dim_layout = self._create_section("Dimensions", "geometry_add_boom")
        self.symmetry_table = self._property_table([("symmetry", "Symmetry")])
        dim_layout.addWidget(self.symmetry_table)
        self.geometry_table = self._property_table([(f.key, f.label) for f in _DIMENSION_FIELDS])
        dim_layout.addWidget(self.geometry_table)

        xs_layout = self._create_section("Cross-Section", "shapes")
        self.cross_section_table = self._property_table(
            [(f.key, f.label) for f in _TUBE_ROUND_FIELDS]
        )
        xs_layout.addWidget(self.cross_section_table)

    def _geometry(self) -> dict[str, Any]:
        params = self._component.setdefault("parameters", {})
        geom = params.get("geometry")
        if not isinstance(geom, dict):
            geom = new_boom_geometry()
            params["geometry"] = geom
        return geom

    def _load_general(self) -> None:
        if not isValid(self.general_table):
            return
        name = str(self._component.get("name") or self._component.get("id") or "")
        ctype = str(self._component.get("type") or _BOOM_TYPE)
        try:
            symmetry = boom_parameters(self._geometry()).symmetry
        except ValueError:
            symmetry = str(self._geometry().get("symmetry") or BOOM_DEFAULTS.symmetry)
        self._set_property_value(self.general_table, "name", name, editable=True)
        self._set_property_value(self.general_table, "type", ctype, editable=False)
        self._set_property_combo(
            self.symmetry_table,
            "symmetry",
            symmetry,
            list(_SYMMETRY_OPTIONS),
            self._on_symmetry_changed,
        )

    def _load_geometry(self) -> None:
        if not isValid(self.geometry_table) or not isValid(self.cross_section_table):
            return
        geom = self._geometry()
        try:
            params = boom_parameters(geom)
        except ValueError as exc:
            self._api.show_status(f"Invalid boom parameters: {exc}", "warning", 4000)
            return

        is_tube = params.construction == "tube"
        is_square = params.cross_section == "square"
        xs_fields = (
            (_TUBE_SQUARE_FIELDS if is_square else _TUBE_ROUND_FIELDS)
            if is_tube
            else _LOFTED_FIELDS
        )
        dim_view: dict[str, Any] = {
            **geom,
            "construction": params.construction,
            "length": params.length,
            "forward_extension": params.forward_extension,
            "aft_length": params.aft_length,
        }

        was_loading = self._loading
        self._loading = True
        try:
            self._bind_single_parametric_field(
                self.general_table,
                _CONSTRUCTION_FIELD,
                dim_view,
                self._on_parameter_changed,
                self._api,
            )
            self.bind_parametric_properties(
                self.geometry_table,
                dim_view,
                _DIMENSION_FIELDS,
                on_changed=self._on_parameter_changed,
                api=self._api,
            )
            self.bind_parametric_properties(
                self.cross_section_table,
                geom,
                xs_fields,
                on_changed=self._on_parameter_changed,
                api=self._api,
            )
        finally:
            self._loading = was_loading

    def _edit_component(self, description: str, change_fn: Callable[[], None]) -> None:
        self._suppress_content_reload = True
        try:
            self._api.edit_component(self._component, description, change_fn)
        finally:
            self._suppress_content_reload = False

    def _on_general_edited(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        key_item = self.general_table.item(row, 0)
        val_item = self.general_table.item(row, 1)
        if key_item is None or val_item is None:
            return
        if key_item.data(Qt.ItemDataRole.UserRole) != "name":
            return
        new_name = val_item.text().strip()
        if not new_name or new_name == str(self._component.get("name") or ""):
            return
        self._edit_component("Rename boom", lambda: self._component.__setitem__("name", new_name))

    def _on_symmetry_changed(self, value: str) -> None:
        if self._loading:
            return
        geom = self._geometry()
        if geom.get("symmetry") == value:
            return

        def change() -> None:
            geom["symmetry"] = value
            if value == "bilateral":
                geom["mirror"] = True
            elif value == "single":
                geom["mirror"] = False

        self._edit_component("Set boom symmetry", change)

    def _on_parameter_changed(self, key: str, value: Any, expression: str | None) -> None:
        if self._loading:
            return
        geom = self._geometry()
        if key in ("construction", "cross_section"):
            new_str = str(value)
            if geom.get(key) == new_str:
                return
            self._edit_component(
                f"Set boom {key} to {new_str}",
                lambda: geom.__setitem__(key, new_str),
            )
            self._load_geometry()
            return

        num_val = float(value)
        trial = dict(geom)
        trial[key] = num_val
        try:
            boom_parameters(trial)
        except ValueError as exc:
            self._api.show_status(f"Invalid boom parameter: {exc}", "warning", 4000)
            self._load_geometry()
            return

        def change() -> None:
            geom[key] = num_val
            set_expression(geom, key, expression)

        self._edit_component(f"Change boom {key}", change)
        self._load_geometry()
