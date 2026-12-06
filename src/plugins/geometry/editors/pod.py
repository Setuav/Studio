"""Standalone single-segment section editor for org.setuav.core:pod."""

from __future__ import annotations

import weakref
from collections.abc import Callable
from copy import deepcopy
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from setuav_studio.api import StudioAPI, StudioEvents
from setuav_studio.model.expression import get_expression, set_expression
from setuav_studio.ui.style.icons import set_label_icon
from setuav_studio.ui.widget.button import set_native_button
from setuav_studio.ui.widget.spinbox import (
    NoWheelComboBox,
    evaluate_table_cell_input,
    set_table_spinbox,
)
from setuav_studio.ui.widget.table import ExpressionPropertyCell, PropertyTableMixin
from setuav_studio.units import get_unit_manager

from ..engine.fuselage_geometry import (
    FUSELAGE_PROFILE_TYPES,
    create_default_section,
    get_default_profile,
)
from ..engine.pod_geometry import new_pod_geometry, pod_segment
from .fuselage.profile_editor import (
    OPTIONAL_PROFILE_KEYS,
    POINT_END_CONDITION_OPTIONS,
    PROFILE_FIELDS,
    SUPER_ELLIPSE_EXPONENT_KEYS,
    format_profile_size,
)
from .fuselage.section_dialog import FuselageSectionDialog

_POD_TYPE = "org.setuav.core:pod"

_SYMMETRY_OPTIONS = [
    ("auto", "Follow Parent"),
    ("bilateral", "Bilateral"),
    ("single", "Single"),
]

_LOFT_OPTIONS = [
    ("smooth", "Smooth"),
    ("ruled", "Ruled"),
]

_ORIENTATION_OPTIONS = [
    ("up", "Up"),
    ("down", "Down"),
]


class PodEditor(PropertyTableMixin, QWidget):
    """Standalone single-segment cross-section editor for ``org.setuav.core:pod``."""

    table_combo_cls = NoWheelComboBox
    table_scroll_policy_off = True
    table_max_visible_rows = None
    table_property_text_spinbox = True

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__()
        self._api = api
        self._component = component
        self._section_index = -1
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
        self._create_sections_section()
        self._create_section_transform_section()
        self._create_section_properties_section()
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

    # ------------------------------------------------------------------
    # Lifecycle & Layout Helpers
    # ------------------------------------------------------------------

    def _on_project_content_changed(self) -> None:
        if self._loading or self._suppress_content_reload:
            return
        self.load_component(self._component, preserve_selection=True)

    def _on_units_changed(self, _payload: object = None) -> None:
        if not isValid(self.sections_table):
            return
        self._populate_sections()
        if self._section_index >= 0:
            self._load_section(self._section_index)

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

        header_layout.addWidget(QLabel(title))
        header_layout.addStretch()

        layout.addWidget(header)
        self._content_layout.addWidget(section)
        return layout

    @staticmethod
    def _action_button(icon_name: str, tooltip: str, callback: Callable[[], None]) -> QToolButton:
        button = QToolButton()
        set_native_button(button, icon_name)
        button.setToolTip(tooltip)
        button.setFixedSize(24, 24)
        button.setAutoRaise(True)
        button.clicked.connect(callback)
        return button

    def _create_general_section(self) -> None:
        layout = self._create_section("General", "fa6s.circle-info")
        self.general_table = self._property_table(
            [
                ("name", "Name"),
                ("type", "Type"),
                ("symmetry", "Symmetry"),
                ("loft", "Loft"),
            ]
        )
        self.general_table.cellChanged.connect(self._on_general_edited)
        layout.addWidget(self.general_table)

    def _create_sections_section(self) -> None:
        layout = self._create_section("Sections", "mdi6.vector-polygon")

        self.sections_table = self._table(["#", "Profile", "X", "Size"])
        self.sections_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.sections_table.setColumnWidth(0, 32)
        self.sections_table.currentCellChanged.connect(self._on_section_selected)
        self.sections_table.doubleClicked.connect(self._inspect_section)
        layout.addWidget(self.sections_table)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 2, 0, 2)
        actions.setSpacing(2)
        self.inspect_section_button = self._action_button(
            "mdi6.eye-outline", "Inspect 2D Cross-Section", self._inspect_section
        )
        self.add_section_button = self._action_button("add", "Add section", self._add_section)
        self.duplicate_section_button = self._action_button(
            "instance", "Duplicate section", self._duplicate_section
        )
        self.move_section_up_button = self._action_button(
            "fa6s.arrow-up", "Move section up", lambda: self._move_section(-1)
        )
        self.move_section_down_button = self._action_button(
            "fa6s.arrow-down", "Move section down", lambda: self._move_section(1)
        )
        self.delete_section_button = self._action_button(
            "remove", "Delete section", self._delete_section
        )
        for btn in (
            self.inspect_section_button,
            self.add_section_button,
            self.duplicate_section_button,
            self.move_section_up_button,
            self.move_section_down_button,
            self.delete_section_button,
        ):
            actions.addWidget(btn)
        actions.addStretch()
        layout.addLayout(actions)

    def _create_section_transform_section(self) -> None:
        layout = self._create_section("Section Transform", "mdi6.axis-arrow")
        self.transform_table = QTableWidget(2, 3)
        self.transform_table.setHorizontalHeaderLabels(["X", "Y", "Z"])
        self.transform_table.setVerticalHeaderLabels(["Position", "Rotation"])
        self.transform_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.transform_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.transform_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.transform_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.transform_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.transform_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.transform_table.horizontalHeader().setFixedHeight(23)
        self.transform_table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.transform_table.verticalHeader().setDefaultSectionSize(23)
        self.transform_table.verticalHeader().setMinimumWidth(82)
        self.transform_table.setAlternatingRowColors(True)
        self.transform_table.setFixedHeight(71)
        layout.addWidget(self.transform_table)

    def _create_section_properties_section(self) -> None:
        layout = self._create_section("Section Properties", "fa6s.sliders")
        self.inspect_2d_button = QPushButton("Inspect & Edit 2D Section...")
        set_native_button(self.inspect_2d_button, "mdi6.vector-polygon")
        self.inspect_2d_button.clicked.connect(self._inspect_section)
        layout.addWidget(self.inspect_2d_button)

        self.section_properties_table = self._property_table([])
        layout.addWidget(self.section_properties_table)

        self.vertices_table = self._table(["Y", "Z", "Radius"])
        self.vertices_table.setVisible(False)
        layout.addWidget(self.vertices_table)

    # ------------------------------------------------------------------
    # Data Accessors
    # ------------------------------------------------------------------

    def _geometry(self) -> dict[str, Any]:
        params = self._component.setdefault("parameters", {})
        geom = params.get("geometry")
        if not isinstance(geom, dict) or not isinstance(geom.get("segments"), list):
            geom = new_pod_geometry()
            params["geometry"] = geom
        return geom

    def _segment(self) -> dict[str, Any]:
        return pod_segment(self._geometry())

    def _sections(self) -> list[dict[str, Any]]:
        secs = self._segment().get("sections")
        return secs if isinstance(secs, list) else []

    def _current_section(self) -> dict[str, Any] | None:
        secs = self._sections()
        if 0 <= self._section_index < len(secs):
            return secs[self._section_index]
        return None

    @staticmethod
    def _subdict(parent: dict[str, Any], key: str) -> dict[str, Any]:
        val = parent.get(key)
        if not isinstance(val, dict):
            val = {}
            parent[key] = val
        return val

    # ------------------------------------------------------------------
    # Loading & Refreshing
    # ------------------------------------------------------------------

    def load_component(
        self,
        component: dict[str, Any],
        *,
        preserve_selection: bool = False,
    ) -> None:
        prev_idx = self._section_index if preserve_selection else 0
        self._component = component
        self._loading = True
        try:
            self._load_general()
            self._populate_sections()
            secs = self._sections()
            target_idx = min(max(prev_idx, 0), len(secs) - 1) if secs else -1
            if target_idx >= 0:
                self.sections_table.selectRow(target_idx)
        finally:
            self._loading = False

        if self._sections():
            self._load_section(target_idx)
        else:
            self._section_index = -1
        self._update_section_actions()

    def _load_general(self) -> None:
        if not isValid(self.general_table):
            return
        geom = self._geometry()
        seg = self._segment()
        loft = seg.get("loft")
        loft_method = str(loft.get("method") or "smooth") if isinstance(loft, dict) else "smooth"
        raw_sym = geom.get("symmetry")
        sym = (
            ("bilateral" if geom.get("mirror") is True else "single")
            if raw_sym is None
            else str(raw_sym)
        )
        name = str(self._component.get("name") or self._component.get("id") or "")
        ctype = str(self._component.get("type") or _POD_TYPE)

        self._set_property_value(self.general_table, "name", name, editable=True)
        self._set_property_value(self.general_table, "type", ctype, editable=False)
        self._set_property_combo(
            self.general_table, "symmetry", sym, _SYMMETRY_OPTIONS, self._on_symmetry_changed
        )
        self._set_property_combo(
            self.general_table, "loft", loft_method, _LOFT_OPTIONS, self._on_loft_changed
        )

    def _populate_sections(self) -> None:
        um = get_unit_manager()
        sections = self._sections()
        self.sections_table.setRowCount(len(sections))
        for row, sec in enumerate(sections):
            raw_profile = sec.get("profile")
            profile: dict[str, Any] = raw_profile if isinstance(raw_profile, dict) else {}
            raw_position = sec.get("position")
            position: dict[str, Any] = raw_position if isinstance(raw_position, dict) else {}
            x_val = float(position.get("x") or 0.0)
            row_vals = (
                str(row + 1),
                str(profile.get("type") or ""),
                um.format_value(x_val, "length", 1),
                format_profile_size(profile),
            )
            for col, text in enumerate(row_vals):
                self.sections_table.setItem(row, col, QTableWidgetItem(text))
        self._fit_table_height(self.sections_table, len(sections))

    def _refresh_section_row(self) -> None:
        sec = self._current_section()
        if sec is None or self._section_index < 0:
            return
        um = get_unit_manager()
        raw_profile = sec.get("profile")
        profile: dict[str, Any] = raw_profile if isinstance(raw_profile, dict) else {}
        raw_position = sec.get("position")
        position: dict[str, Any] = raw_position if isinstance(raw_position, dict) else {}
        x_val = float(position.get("x") or 0.0)
        row_vals = (
            str(self._section_index + 1),
            str(profile.get("type") or ""),
            um.format_value(x_val, "length", 1),
            format_profile_size(profile),
        )
        for col, text in enumerate(row_vals):
            self.sections_table.setItem(self._section_index, col, QTableWidgetItem(text))

    def _load_section(self, index: int) -> None:
        sections = self._sections()
        if not 0 <= index < len(sections):
            self._section_index = -1
            self.vertices_table.setVisible(False)
            return

        self._loading = True
        try:
            self._section_index = index
            sec = sections[index]
            pos = self._subdict(sec, "position")
            rot = self._subdict(sec, "rotation")
            profile = self._subdict(sec, "profile")
            self._load_section_transform(pos, rot)
            self._load_section_properties(profile)
            self._load_polygon_vertices(profile)
        finally:
            self._loading = False

    def _load_section_transform(self, pos: dict[str, Any], rot: dict[str, Any]) -> None:
        for col, axis in enumerate(("x", "y", "z")):
            set_table_spinbox(
                self.transform_table,
                0,
                col,
                float(pos.get(axis) or 0.0),
                min_val=-100_000.0,
                max_val=100_000.0,
                step=1.0,
                decimals=2,
                quantity="length",
                suffix="mm",
                target_data=pos,
                property_key=axis,
                raw_callback=True,
                api=self._api,
                label=f"Section Position {axis.upper()}",
                on_changed=lambda val, a=axis: self._on_section_transform_changed(
                    "position", a, val
                ),
            )
            set_table_spinbox(
                self.transform_table,
                1,
                col,
                float(rot.get(axis) or 0.0),
                min_val=-180.0,
                max_val=180.0,
                step=1.0,
                decimals=2,
                quantity="angle",
                suffix="°",
                target_data=rot,
                property_key=axis,
                raw_callback=True,
                api=self._api,
                label=f"Section Rotation {axis.upper()}",
                on_changed=lambda val, a=axis: self._on_section_transform_changed(
                    "rotation", a, val
                ),
            )

    def _is_end_section(self) -> bool:
        secs = self._sections()
        return len(secs) >= 2 and self._section_index in (0, len(secs) - 1)

    def _end_condition_key(self) -> str | None:
        secs = self._sections()
        if len(secs) < 2:
            return None
        if self._section_index == 0:
            return "start_condition"
        if self._section_index == len(secs) - 1:
            return "end_condition"
        return None

    def _load_section_properties(self, profile: dict[str, Any]) -> None:
        ptype = str(profile.get("type") or "circle")
        fields = PROFILE_FIELDS.get(ptype, [])
        sec = self._current_section()
        end_cond_key = self._end_condition_key()
        show_end_fillet = sec is not None and end_cond_key is not None and ptype != "point"
        show_point_cond = sec is not None and end_cond_key is not None and ptype == "point"
        loft_cfg = self._segment().get("loft")
        raw_cond = (
            loft_cfg.get(end_cond_key)
            if isinstance(loft_cfg, dict) and end_cond_key is not None
            else None
        )
        cond_dict: dict[str, Any] = raw_cond if isinstance(raw_cond, dict) else {}
        cond_type = str(cond_dict.get("type") or "free").lower()

        rows: list[tuple[str, str]] = [("type", "Profile"), *fields]
        if show_end_fillet:
            rows.append(("fillet_radius", "Edge Fillet"))
        elif show_point_cond:
            rows.append(("end_condition", "End Condition"))
            if cond_type == "point_tangent":
                rows.append(("end_condition_weight", "Tangent Weight"))
        self._configure_property_table(self.section_properties_table, rows)

        self._set_property_combo(
            self.section_properties_table,
            "type",
            ptype,
            [(value, value.replace("_", " ").title()) for value in FUSELAGE_PROFILE_TYPES],
            self._on_profile_type_changed,
        )

        for key, label in fields:
            if key == "orientation":
                self._set_property_combo(
                    self.section_properties_table,
                    key,
                    str(profile.get(key) or "up"),
                    _ORIENTATION_OPTIONS,
                    self._on_orientation_changed,
                )
            elif key == "vertices":
                verts = profile.get("vertices")
                count = len(verts) if isinstance(verts, list) else 0
                self._set_property_value(
                    self.section_properties_table, key, f"{count} vertices", editable=False
                )
            elif key in SUPER_ELLIPSE_EXPONENT_KEYS:
                is_optional = key in OPTIONAL_PROFILE_KEYS
                raw_val: float | str = (
                    ""
                    if (is_optional and profile.get(key) is None)
                    else float(profile.get(key, 2.0))
                )
                self._set_property_spinbox(
                    self.section_properties_table,
                    key,
                    raw_val,
                    min_val=0.1,
                    max_val=50.0,
                    step=0.2,
                    decimals=2,
                    quantity=None,
                    suffix="",
                    expression=get_expression(profile, key),
                    raw_callback=True,
                    allow_empty=is_optional,
                    api=self._api,
                    label=label,
                    on_changed=lambda text, k=key, lbl=label: self._on_profile_field_changed(
                        k, lbl, text
                    ),
                )
            else:
                val = float(profile.get(key) or 0.0)
                self._set_property_spinbox(
                    self.section_properties_table,
                    key,
                    val,
                    min_val=0.0,
                    max_val=100_000.0,
                    step=1.0,
                    decimals=2,
                    quantity="length",
                    suffix="mm",
                    expression=get_expression(profile, key),
                    raw_callback=True,
                    api=self._api,
                    label=label,
                    on_changed=lambda text, k=key, lbl=label: self._on_profile_field_changed(
                        k, lbl, text
                    ),
                )

        if show_end_fillet and sec is not None:
            fillet_val = float(sec.get("fillet_radius") or 0.0)
            self._set_property_spinbox(
                self.section_properties_table,
                "fillet_radius",
                fillet_val,
                min_val=0.0,
                max_val=100_000.0,
                step=1.0,
                decimals=2,
                quantity="length",
                suffix="mm",
                expression=get_expression(sec, "fillet_radius"),
                raw_callback=True,
                api=self._api,
                label="Edge Fillet",
                on_changed=self._on_section_fillet_changed,
            )
        elif show_point_cond:
            self._set_property_combo(
                self.section_properties_table,
                "end_condition",
                cond_type,
                POINT_END_CONDITION_OPTIONS,
                self._on_end_condition_changed,
            )
            if cond_type == "point_tangent":
                self._set_property_spinbox(
                    self.section_properties_table,
                    "end_condition_weight",
                    float(cond_dict.get("weight", 1.0)),
                    min_val=0.05,
                    max_val=10.0,
                    step=0.1,
                    decimals=2,
                    quantity=None,
                    suffix="",
                    expression=get_expression(cond_dict, "weight"),
                    raw_callback=True,
                    api=self._api,
                    label="Tangent Weight",
                    on_changed=self._on_end_condition_weight_changed,
                )

    def _load_polygon_vertices(self, profile: dict[str, Any]) -> None:
        if profile.get("type") != "polygon":
            self.vertices_table.setVisible(False)
            return
        verts = profile.get("vertices")
        if not isinstance(verts, list):
            verts = []
        um = get_unit_manager()
        self.vertices_table.setVisible(True)
        self.vertices_table.setRowCount(len(verts))
        for r, v in enumerate(verts):
            if not isinstance(v, dict):
                continue
            for c, axis in enumerate(("y", "z", "radius")):
                item = QTableWidgetItem(um.format_value(float(v.get(axis) or 0.0), "length", 2))
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.vertices_table.setItem(r, c, item)
        self._fit_table_height(self.vertices_table, len(verts))

    def _update_section_actions(self) -> None:
        secs = self._sections()
        idx = self._section_index
        has = 0 <= idx < len(secs)
        self.inspect_section_button.setEnabled(has)
        self.inspect_2d_button.setEnabled(has)
        self.add_section_button.setEnabled(True)
        self.duplicate_section_button.setEnabled(has)
        self.move_section_up_button.setEnabled(has and idx > 0)
        self.move_section_down_button.setEnabled(has and idx < len(secs) - 1)
        self.delete_section_button.setEnabled(has and len(secs) > 2)

    def _publish_section_selection(self) -> None:
        comp_id = self._component.get("id")
        if isinstance(comp_id, str) and self._section_index >= 0:
            self._api.set_section_selection((comp_id, 0, self._section_index))
        else:
            self._api.set_section_selection(None)

    # ------------------------------------------------------------------
    # Edit Handlers
    # ------------------------------------------------------------------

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
        self._edit_component("Rename pod", lambda: self._component.__setitem__("name", new_name))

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

        self._edit_component("Set pod symmetry", change)

    def _on_loft_changed(self, method: str) -> None:
        if self._loading:
            return
        seg = self._segment()
        loft = self._subdict(seg, "loft")
        if loft.get("method") == method:
            return
        self._edit_component("Set pod loft method", lambda: loft.__setitem__("method", method))

    def _on_section_selected(self, row: int, _col: int, *_prev: int) -> None:
        if self._loading:
            return
        if row >= 0:
            self._load_section(row)
        else:
            self._section_index = -1
        self._update_section_actions()
        self._publish_section_selection()

    def _reload_sections(self, selected_index: int) -> None:
        self._loading = True
        try:
            self._populate_sections()
            secs = self._sections()
            idx = min(max(selected_index, 0), len(secs) - 1) if secs else -1
            if idx >= 0:
                self.sections_table.selectRow(idx)
        finally:
            self._loading = False
        if idx >= 0:
            self._load_section(idx)
        else:
            self._section_index = -1
        self._update_section_actions()
        self._publish_section_selection()

    def _add_section(self) -> None:
        secs = self._sections()
        insert_at = self._section_index + 1 if 0 <= self._section_index < len(secs) else len(secs)
        x_val = _interpolated_x(secs, insert_at)
        new_sec = create_default_section(x_val, "circle")
        new_sec["profile"]["diameter"] = 48.0
        self._edit_component("Add pod section", lambda: secs.insert(insert_at, new_sec))
        self._reload_sections(insert_at)

    def _duplicate_section(self) -> None:
        secs = self._sections()
        idx = self._section_index
        if not 0 <= idx < len(secs):
            return
        insert_at = idx + 1
        dup = deepcopy(secs[idx])
        self._edit_component("Duplicate pod section", lambda: secs.insert(insert_at, dup))
        self._reload_sections(insert_at)

    def _move_section(self, delta: int) -> None:
        secs = self._sections()
        src = self._section_index
        dst = src + delta
        if not (0 <= src < len(secs) and 0 <= dst < len(secs)):
            return
        self._edit_component("Move pod section", lambda: secs.insert(dst, secs.pop(src)))
        self._reload_sections(dst)

    def _delete_section(self) -> None:
        secs = self._sections()
        idx = self._section_index
        if len(secs) <= 2 or not 0 <= idx < len(secs):
            return

        def change() -> None:
            secs.pop(idx)

        self._edit_component("Delete pod section", change)
        self._reload_sections(min(idx, len(secs) - 1))

    def _inspect_section(self, _index: Any = None) -> None:
        if self._section_index < 0 or self._section_index >= len(self._sections()):
            return
        dlg = FuselageSectionDialog(
            self._api,
            self._component,
            segment_index=0,
            section_index=self._section_index,
            parent=self,
        )
        if dlg.exec():
            self.load_component(self._component, preserve_selection=True)

    def _on_section_transform_changed(self, kind: str, axis: str, raw: Any) -> None:
        if self._loading:
            return
        sec = self._current_section()
        if sec is None:
            return
        target = self._subdict(sec, kind)
        row = 0 if kind == "position" else 1
        col = ("x", "y", "z").index(axis)
        widget = self.transform_table.cellWidget(row, col)
        cell = widget if isinstance(widget, ExpressionPropertyCell) else None
        parsed = evaluate_table_cell_input(
            raw,
            self._api,
            cell=cell,
            label=f"Section {kind} {axis.upper()}",
            min_val=-180.0 if kind == "rotation" else -100_000.0,
            max_val=180.0 if kind == "rotation" else 100_000.0,
        )
        if parsed is None:
            return
        num_val, expr = parsed

        def change() -> None:
            target[axis] = num_val
            set_expression(target, axis, expr)

        self._edit_component(f"Edit pod section {kind} {axis}", change)
        self._refresh_section_row()

    def _on_profile_type_changed(self, ptype: str) -> None:
        if self._loading:
            return
        sec = self._current_section()
        if sec is None or str(self._subdict(sec, "profile").get("type")) == ptype:
            return
        self._edit_component(
            f"Set pod section profile to {ptype}",
            lambda: sec.__setitem__("profile", get_default_profile(ptype)),
        )
        self._load_section(self._section_index)
        self._refresh_section_row()

    def _on_orientation_changed(self, orientation: str) -> None:
        if self._loading:
            return
        sec = self._current_section()
        if sec is None:
            return
        profile = self._subdict(sec, "profile")
        self._edit_component(
            "Set pod profile orientation",
            lambda: profile.__setitem__("orientation", orientation),
        )
        self._refresh_section_row()

    def _on_profile_field_changed(self, key: str, label: str, text: Any) -> None:
        if self._loading:
            return
        sec = self._current_section()
        if sec is None:
            return
        profile = self._subdict(sec, "profile")
        if key in OPTIONAL_PROFILE_KEYS and (text is None or str(text).strip() == ""):

            def clear_opt() -> None:
                profile.pop(key, None)
                set_expression(profile, key, None)

            self._edit_component(f"Clear pod section {key}", clear_opt)
            self._refresh_section_row()
            return

        is_exp = key in SUPER_ELLIPSE_EXPONENT_KEYS
        parsed = evaluate_table_cell_input(
            text,
            self._api,
            cell=self._property_cell(self.section_properties_table, key),
            label=label,
            min_val=1e-3 if is_exp else 0.0,
            max_val=100.0 if is_exp else 100_000.0,
        )
        if parsed is None:
            return
        num_val, expr = parsed

        def change() -> None:
            profile[key] = num_val
            set_expression(profile, key, expr)

        self._edit_component(f"Change pod section {key}", change)
        self._refresh_section_row()

    def _on_section_fillet_changed(self, text: Any) -> None:
        if self._loading:
            return
        sec = self._current_section()
        if sec is None:
            return
        parsed = evaluate_table_cell_input(
            text,
            self._api,
            cell=self._property_cell(self.section_properties_table, "fillet_radius"),
            label="Edge Fillet",
            min_val=0.0,
            max_val=100_000.0,
        )
        if parsed is None:
            return
        num_val, expr = parsed

        def change() -> None:
            set_expression(sec, "fillet_radius", expr)
            if num_val == 0.0 and expr is None:
                sec.pop("fillet_radius", None)
            else:
                sec["fillet_radius"] = num_val

        self._edit_component("Change pod end fillet", change)

    def _on_end_condition_changed(self, cond_type: str) -> None:
        if self._loading:
            return
        end_cond_key = self._end_condition_key()
        if end_cond_key is None:
            return
        loft = self._subdict(self._segment(), "loft")
        current = loft.get(end_cond_key)
        cur_type = (
            str(current.get("type") or "free").lower() if isinstance(current, dict) else "free"
        )
        if cur_type == cond_type:
            return

        def change() -> None:
            if cond_type == "point_tangent":
                existing_w = float(current.get("weight", 1.0)) if isinstance(current, dict) else 1.0
                loft[end_cond_key] = {"type": "point_tangent", "weight": existing_w}
            else:
                loft.pop(end_cond_key, None)

        self._edit_component("Change pod end condition", change)
        self._load_section(self._section_index)

    def _on_end_condition_weight_changed(self, text: Any) -> None:
        if self._loading:
            return
        end_cond_key = self._end_condition_key()
        if end_cond_key is None:
            return
        loft = self._subdict(self._segment(), "loft")
        cond = self._subdict(loft, end_cond_key)
        parsed = evaluate_table_cell_input(
            text,
            self._api,
            cell=self._property_cell(self.section_properties_table, "end_condition_weight"),
            label="Tangent Weight",
            min_val=0.05,
            max_val=10.0,
        )
        if parsed is None:
            return
        num_val, expr = parsed

        def change() -> None:
            cond["type"] = "point_tangent"
            cond["weight"] = num_val
            set_expression(cond, "weight", expr)

        self._edit_component("Change pod tangent weight", change)


def _interpolated_x(sections: list[dict[str, Any]], insert_at: int) -> float:
    def x_at(i: int) -> float:
        pos = sections[i].get("position")
        return float(pos.get("x") or 0.0) if isinstance(pos, dict) else 0.0

    has_prev = insert_at > 0
    has_next = insert_at < len(sections)
    if has_prev and has_next:
        return round(0.5 * (x_at(insert_at - 1) + x_at(insert_at)), 1)
    if has_prev:
        return round(x_at(insert_at - 1) + 60.0, 1)
    if has_next:
        return round(x_at(insert_at) - 60.0, 1)
    return 0.0
