"""Component property editor for org.setuav.core:root-fairing."""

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
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api import StudioAPI, StudioEvents
from setuav_studio.model.expression import get_expression, set_expression
from setuav_studio.ui.style.icons import set_label_icon
from setuav_studio.ui.widget.spinbox import NoWheelComboBox, evaluate_table_cell_input
from setuav_studio.ui.widget.table import PropertyTableMixin

from ..engine.lifting_surface_root_fairing import (
    carry_through_parameters,
    new_root_fairing_geometry,
    root_blend_parameters,
    root_fairing_type,
)

_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"
_ROOT_FAIRING_TYPE = "org.setuav.core:root-fairing"

_FAIRING_TYPE_OPTIONS = [
    ("blend", "Root Blend (LERX / Fillet)"),
    ("carry_through", "Carry-Through (Centerline)"),
]

_CARRY_THROUGH_DIRECTION_OPTIONS = [
    ("horizontal", "Horizontal (Flat Center Box)"),
    ("follow_dihedral", "Follow Dihedral"),
]


class _FairingField(NamedTuple):
    key: str
    label: str
    section: str | None
    field_key: str
    min_val: float
    max_val: float
    step: float
    decimals: int
    suffix: str


_BLEND_FIELDS = (
    _FairingField("blend_span", "Blend Span", None, "blend_span", 0.0, 5000.0, 5.0, 1, "mm"),
    _FairingField("le_extension", "LE Extension", "le", "extension", 0.0, 3.0, 0.05, 2, "x"),
    _FairingField("le_angle_deg", "LE Takeoff Angle", "le", "angle_deg", 0.0, 90.0, 2.0, 1, "°"),
    _FairingField("le_fullness", "LE Fullness", "le", "fullness", 0.0, 1.0, 0.05, 2, ""),
    _FairingField("te_extension", "TE Extension", "te", "extension", 0.0, 3.0, 0.05, 2, "x"),
    _FairingField("te_angle_deg", "TE Takeoff Angle", "te", "angle_deg", 0.0, 90.0, 2.0, 1, "°"),
    _FairingField("te_fullness", "TE Fullness", "te", "fullness", 0.0, 1.0, 0.05, 2, ""),
    _FairingField(
        "thickness_scale",
        "Root Thickness Scale",
        None,
        "thickness_scale",
        0.1,
        4.0,
        0.05,
        2,
        "x",
    ),
    _FairingField("z_offset", "Root Z Offset", None, "z_offset", -1000.0, 1000.0, 1.0, 1, "mm"),
)

_BLEND_FIELD_MAP = {field.key: field for field in _BLEND_FIELDS}


class RootFairingEditor(PropertyTableMixin, QWidget):
    """Property editor for a lifting-surface Root Fairing subpart."""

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
        layout = self._create_section("Root Fairing", "geometry_add_root_fairing")
        self.properties_table = self._property_table([("fairing_type", "Fairing Type")])
        layout.addWidget(self.properties_table)

    def _geometry(self) -> dict[str, Any]:
        params = self._component.setdefault("parameters", {})
        geom = params.get("geometry")
        if not isinstance(geom, dict):
            geom = new_root_fairing_geometry("blend")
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
        comp_type = str(self._component.get("type") or _ROOT_FAIRING_TYPE)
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
                    and c.get("type") == _ROOT_FAIRING_TYPE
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
        geom = self._geometry()
        ftype = root_fairing_type(geom)

        definitions: list[tuple[str, str]] = [("fairing_type", "Fairing Type")]
        if ftype == "carry_through":
            ct = carry_through_parameters(geom)
            definitions.append(("direction", "Direction"))
            blend = None
        else:
            blend = root_blend_parameters(geom)
            ct = None
            for field in _BLEND_FIELDS:
                definitions.append((field.key, field.label))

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
                "fairing_type",
                ftype,
                _FAIRING_TYPE_OPTIONS,
                self._on_fairing_type_changed,
            )

            if ct is not None:
                self._set_property_combo(
                    self.properties_table,
                    "direction",
                    ct.direction,
                    _CARRY_THROUGH_DIRECTION_OPTIONS,
                    self._on_direction_changed,
                )
            elif blend is not None:
                values = {
                    "blend_span": blend.blend_span,
                    "le_extension": blend.le.extension,
                    "le_angle_deg": blend.le.angle_deg,
                    "le_fullness": blend.le.fullness,
                    "te_extension": blend.te.extension,
                    "te_angle_deg": blend.te.angle_deg,
                    "te_fullness": blend.te.fullness,
                    "thickness_scale": blend.thickness_scale,
                    "z_offset": blend.z_offset,
                }
                for field in _BLEND_FIELDS:
                    target = geom[field.section] if field.section else geom
                    self._set_property_spinbox(
                        self.properties_table,
                        field.key,
                        values[field.key],
                        min_val=field.min_val,
                        max_val=field.max_val,
                        step=field.step,
                        decimals=field.decimals,
                        suffix=field.suffix,
                        expression=get_expression(target, field.field_key),
                        raw_callback=True,
                        api=self._api,
                        on_changed=lambda text, k=field.key: self._on_blend_spinbox_changed(
                            k, text
                        ),
                    )

            self._fit_table_height(self.properties_table, len(definitions))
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
        new_name = item.text().strip()
        if not new_name or new_name == str(self._component.get("name") or ""):
            return

        def change() -> None:
            self._component["name"] = new_name

        self._edit_component("Rename root fairing", change)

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

        self._edit_component("Attach root fairing to lifting surface", change)

    def _on_fairing_type_changed(self, new_type: str) -> None:
        if self._loading:
            return
        params = self._component.setdefault("parameters", {})
        current = params.get("geometry")

        def change() -> None:
            params["geometry"] = new_root_fairing_geometry(new_type, current)

        self._edit_component(f"Set root fairing type to {new_type}", change)
        self._load_properties()

    def _on_direction_changed(self, new_dir: str) -> None:
        if self._loading:
            return
        geom = self._geometry()

        def change() -> None:
            geom["direction"] = new_dir

        self._edit_component(f"Set carry-through direction to {new_dir}", change)

    def _on_blend_spinbox_changed(self, key: str, text: object) -> None:
        if self._loading:
            return
        field = _BLEND_FIELD_MAP[key]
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
        target = geom[field.section] if field.section else geom

        def change() -> None:
            target[field.field_key] = value
            set_expression(target, field.field_key, expression)

        self._edit_component(f"Change root fairing {field.label}", change)
