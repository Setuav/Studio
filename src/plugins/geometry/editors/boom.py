"""Component property editor for org.setuav.core:boom."""

from __future__ import annotations

import weakref
from collections.abc import Callable
from typing import Any, NamedTuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from setuav_studio.api import StudioAPI, StudioEvents
from setuav_studio.model.expression import set_expression
from setuav_studio.ui.style.icons import set_label_icon
from setuav_studio.ui.widget.spinbox import NoWheelComboBox, evaluate_table_cell_input
from setuav_studio.ui.widget.table import PropertyTableMixin
from setuav_studio.units import get_unit_manager

from ..engine.boom_geometry import boom_parameters, new_boom_geometry

_BOOM_TYPE = "org.setuav.core:boom"

_SYMMETRY_OPTIONS = [
    ("auto", "Follow Parent"),
    ("bilateral", "Bilateral"),
    ("single", "Single"),
]

_CONSTRUCTION_OPTIONS = [
    ("tube", "Tube"),
    ("lofted", "Lofted"),
]

_CROSS_SECTION_OPTIONS = [
    ("circle", "Round"),
    ("square", "Square"),
]


class _NumericField(NamedTuple):
    key: str
    label: str
    min_val: float
    max_val: float
    step: float
    decimals: int
    suffix: str


_LENGTH_FIELDS = (
    _NumericField("length", "Length", 1.0, 20000.0, 10.0, 1, "mm"),
    _NumericField("forward_extension", "Forward Extension", 0.0, 20000.0, 10.0, 1, "mm"),
)

_TUBE_FIELDS = (_NumericField("diameter", "Diameter", 1.0, 5000.0, 1.0, 1, "mm"),)

_LOFTED_FIELDS = (
    _NumericField("root_diameter", "Root Diameter", 1.0, 5000.0, 1.0, 1, "mm"),
    _NumericField("tip_diameter", "Tip Diameter", 1.0, 5000.0, 1.0, 1, "mm"),
    _NumericField("aspect_ratio", "Height / Width Ratio", 0.2, 5.0, 0.05, 2, "x"),
)

_BOOM_FIELD_MAP = {field.key: field for field in (*_LENGTH_FIELDS, *_TUBE_FIELDS, *_LOFTED_FIELDS)}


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
        self._geom_row_keys: list[str] = []

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(6, 6, 6, 8)
        self._content_layout.setSpacing(10)

        self._create_general_section()
        self._create_geometry_section()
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
                ("symmetry", "Symmetry"),
            ]
        )
        self.general_table.cellChanged.connect(self._on_general_edited)
        layout.addWidget(self.general_table)

    def _create_geometry_section(self) -> None:
        layout = self._create_section("Geometry", "geometry_add_boom")
        rows = [("construction", "Construction")]
        self._geom_row_keys = ["construction"]
        self.geometry_table = self._property_table(rows)
        layout.addWidget(self.geometry_table)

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
        params = boom_parameters(self._geometry())
        self._set_property_value(self.general_table, "name", name, editable=True)
        self._set_property_value(self.general_table, "type", ctype, editable=False)
        self._set_property_combo(
            self.general_table,
            "symmetry",
            params.symmetry,
            _SYMMETRY_OPTIONS,
            self._on_symmetry_changed,
        )

    def _load_geometry(self) -> None:
        if not isValid(self.geometry_table):
            return
        geom = self._geometry()
        params = boom_parameters(geom)
        is_tube = params.construction == "tube"
        is_square = params.cross_section == "square"

        rows: list[tuple[str, str]] = [("construction", "Construction")]
        rows.extend((field.key, field.label) for field in _LENGTH_FIELDS)
        if is_tube:
            rows.append(("cross_section", "Cross-Section"))
            rows.append(("diameter", "Width" if is_square else "Diameter"))
        else:
            rows.extend((field.key, field.label) for field in _LOFTED_FIELDS)
        rows.append(("aft_length", "Aft Length"))

        values = {
            "length": params.length,
            "forward_extension": params.forward_extension,
            "diameter": params.diameter,
            "root_diameter": params.root_diameter,
            "tip_diameter": params.tip_diameter,
            "aspect_ratio": params.aspect_ratio,
        }

        was_loading = self._loading
        self._loading = True
        try:
            row_keys = [key for key, _ in rows]
            if row_keys != self._geom_row_keys:
                self._configure_property_table(self.geometry_table, rows)
                self._geom_row_keys = row_keys
            else:
                for r, (_key, label) in enumerate(rows):
                    item = self.geometry_table.item(r, 0)
                    if item is not None and item.text() != label:
                        item.setText(label)

            self._set_property_combo(
                self.geometry_table,
                "construction",
                params.construction,
                _CONSTRUCTION_OPTIONS,
                self._on_construction_changed,
            )

            active_numeric: tuple[_NumericField, ...] = (
                (*_LENGTH_FIELDS, *_TUBE_FIELDS) if is_tube else (*_LENGTH_FIELDS, *_LOFTED_FIELDS)
            )
            if is_tube:
                self._set_property_combo(
                    self.geometry_table,
                    "cross_section",
                    params.cross_section,
                    _CROSS_SECTION_OPTIONS,
                    self._on_cross_section_changed,
                )

            for field in active_numeric:
                self._set_property_spinbox(
                    self.geometry_table,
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
                    on_changed=lambda text, key=field.key: self._on_field_changed(key, text),
                )

            um = get_unit_manager()
            self._set_property_value(
                self.geometry_table,
                "aft_length",
                um.format_value(params.aft_length, "length", 1),
                editable=False,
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

    def _on_construction_changed(self, value: str) -> None:
        if self._loading:
            return
        geom = self._geometry()
        if boom_parameters(geom).construction == value:
            return
        self._edit_component(
            f"Set boom construction to {value}",
            lambda: geom.__setitem__("construction", value),
        )
        self._load_geometry()

    def _on_cross_section_changed(self, value: str) -> None:
        if self._loading:
            return
        geom = self._geometry()
        if boom_parameters(geom).cross_section == value:
            return
        self._edit_component(
            f"Set boom cross-section to {value}",
            lambda: geom.__setitem__("cross_section", value),
        )
        self._load_geometry()

    def _on_field_changed(self, key: str, text: object) -> None:
        if self._loading:
            return
        field = _BOOM_FIELD_MAP[key]
        parsed = evaluate_table_cell_input(
            text,
            self._api,
            cell=self._property_cell(self.geometry_table, key),
            label=field.label,
            min_val=field.min_val,
            max_val=field.max_val,
        )
        if parsed is None:
            return
        value, expression = parsed
        geom = self._geometry()

        trial = dict(geom)
        trial[key] = value
        try:
            boom_parameters(trial)
        except ValueError as exc:
            self._api.show_status(f"Invalid boom parameter: {exc}", "warning", 4000)
            self._load_geometry()
            return

        def change() -> None:
            geom[key] = value
            set_expression(geom, key, expression)

        self._edit_component(f"Change boom {key}", change)
        self._load_geometry()
