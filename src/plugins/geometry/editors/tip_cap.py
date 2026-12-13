"""Component property editor for org.setuav.core:tip-cap."""

from __future__ import annotations

import weakref
from collections.abc import Callable
from typing import Any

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

from ..engine.lifting_surface_tips import (
    RAKED_TIP_DEFAULTS,
    TIP_CAP_DEFAULTS,
    WINGLET_DEFAULTS,
    compute_winglet_projected_dimensions,
    new_tip_cap_geometry,
    tip_cap_type,
    winglet_parameters,
)

_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"
_TIP_CAP_TYPE = "org.setuav.core:tip-cap"

_SHAPE_OPTIONS = (
    ("round", "Round"),
    ("sharp", "Sharp"),
    ("raked", "Raked"),
    ("winglet", "Winglet"),
)

_CAP_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="length",
        label="Length",
        quantity="length",
        default=TIP_CAP_DEFAULTS.length,
        min_value=0.0,
        max_value=1e6,
        step=2.0,
        decimals=1,
    ),
    ParameterField(
        key="offset_x",
        label="Sweep Offset",
        quantity="length",
        default=TIP_CAP_DEFAULTS.offset_x,
        min_value=-1e6,
        max_value=1e6,
        step=2.0,
        decimals=1,
    ),
)

_RAKED_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="length",
        label="Length",
        quantity="length",
        default=RAKED_TIP_DEFAULTS.length,
        min_value=0.0,
        max_value=1e6,
        step=2.0,
        decimals=1,
    ),
    ParameterField(
        key="tip_chord_ratio",
        label="Chord Ratio",
        default=RAKED_TIP_DEFAULTS.tip_chord_ratio,
        min_value=0.0,
        max_value=1.0,
        step=0.05,
        decimals=2,
    ),
    ParameterField(
        key="le_curvature",
        label="LE Curvature",
        default=RAKED_TIP_DEFAULTS.le_curvature,
        min_value=0.0,
        max_value=1.0,
        step=0.05,
        decimals=2,
    ),
)

_MATCH_TANGENT_OPTIONS = (
    ("true", "Continuous"),
    ("false", "Manual"),
)

_GEOMETRY_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="match_wing_tangent",
        label="Match Tangent",
        field_type=str,
        default="true",
        options=_MATCH_TANGENT_OPTIONS,
    ),
    ParameterField(
        key="winglet_height",
        label="Arc Span",
        quantity="length",
        default=WINGLET_DEFAULTS.winglet_height,
        min_value=0.0,
        max_value=5000.0,
        step=10.0,
        decimals=1,
    ),
    ParameterField(
        key="projected_height",
        label="Projected Height",
        quantity="length",
        default=0.0,
        decimals=1,
        readonly=True,
    ),
    ParameterField(
        key="projected_span",
        label="Projected Span",
        quantity="length",
        default=0.0,
        decimals=1,
        readonly=True,
    ),
    ParameterField(
        key="blend_radius",
        label="Blend Radius",
        quantity="length",
        default=WINGLET_DEFAULTS.blend_radius,
        min_value=0.0,
        max_value=1000.0,
        step=5.0,
        decimals=1,
    ),
)

_LE_ROOT_FIELD = ParameterField(
    key="le_sweep_root",
    label="Sweep Root",
    quantity="angle",
    default=WINGLET_DEFAULTS.le_sweep_root,
    min_value=-85.0,
    max_value=85.0,
    step=5.0,
    decimals=1,
)

_LE_COMMON_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="le_sweep_tip",
        label="Sweep Tip",
        quantity="angle",
        default=WINGLET_DEFAULTS.le_sweep_tip,
        min_value=-85.0,
        max_value=85.0,
        step=5.0,
        decimals=1,
    ),
    ParameterField(
        key="le_curvature",
        label="Curvature",
        quantity="length",
        default=WINGLET_DEFAULTS.le_curvature,
        min_value=-500.0,
        max_value=500.0,
        step=5.0,
        decimals=1,
    ),
)

_TE_ROOT_FIELD = ParameterField(
    key="te_sweep_root",
    label="Sweep Root",
    quantity="angle",
    default=WINGLET_DEFAULTS.te_sweep_root,
    min_value=-85.0,
    max_value=85.0,
    step=5.0,
    decimals=1,
)

_TE_COMMON_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="te_sweep_tip",
        label="Sweep Tip",
        quantity="angle",
        default=WINGLET_DEFAULTS.te_sweep_tip,
        min_value=-85.0,
        max_value=85.0,
        step=5.0,
        decimals=1,
    ),
    ParameterField(
        key="te_curvature",
        label="Curvature",
        quantity="length",
        default=WINGLET_DEFAULTS.te_curvature,
        min_value=-500.0,
        max_value=500.0,
        step=5.0,
        decimals=1,
    ),
)

_CANT_TOE_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="cant_root",
        label="Cant Root",
        quantity="angle",
        default=WINGLET_DEFAULTS.cant_root,
        min_value=-90.0,
        max_value=90.0,
        step=5.0,
        decimals=1,
    ),
    ParameterField(
        key="cant_tip",
        label="Cant Tip",
        quantity="angle",
        default=WINGLET_DEFAULTS.cant_tip,
        min_value=-90.0,
        max_value=90.0,
        step=5.0,
        decimals=1,
    ),
    ParameterField(
        key="toe_root",
        label="Toe Root",
        quantity="angle",
        default=WINGLET_DEFAULTS.toe_root,
        min_value=-45.0,
        max_value=45.0,
        step=0.5,
        decimals=1,
    ),
    ParameterField(
        key="toe_tip",
        label="Toe Tip",
        quantity="angle",
        default=WINGLET_DEFAULTS.toe_tip,
        min_value=-45.0,
        max_value=45.0,
        step=0.5,
        decimals=1,
    ),
)

_CHORD_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="root_chord_scale",
        label="Root Chord Scale",
        unit="x",
        default=WINGLET_DEFAULTS.root_chord_scale,
        min_value=0.01,
        max_value=5.0,
        step=0.05,
        decimals=2,
    ),
    ParameterField(
        key="tip_chord_scale",
        label="Tip Chord Scale",
        unit="x",
        default=WINGLET_DEFAULTS.tip_chord_scale,
        min_value=0.01,
        max_value=5.0,
        step=0.05,
        decimals=2,
    ),
    ParameterField(
        key="tip_thickness_scale",
        label="Tip Thickness Scale",
        unit="x",
        default=WINGLET_DEFAULTS.tip_thickness_scale,
        min_value=0.01,
        max_value=5.0,
        step=0.05,
        decimals=2,
    ),
)

_WINGLET_TIP_CAP_OPTIONS = (
    ("none", "None"),
    ("round", "Round"),
    ("sharp", "Sharp"),
)

_WINGLET_TIP_CAP_STYLE_FIELD = ParameterField(
    key="tip_cap",
    label="Tip Cap",
    field_type=str,
    default=WINGLET_DEFAULTS.tip_cap,
    options=_WINGLET_TIP_CAP_OPTIONS,
)

_WINGLET_TIP_CAP_LENGTH_FIELD = ParameterField(
    key="tip_cap_length",
    label="Cap Length",
    quantity="length",
    default=WINGLET_DEFAULTS.tip_cap_length,
    min_value=0.0,
    max_value=500.0,
    step=1.0,
    decimals=1,
)


class TipCapEditor(PropertyTableMixin, QWidget):
    """Property editor for a lifting-surface Tip Cap subpart.

    General holds the cap's identity and its shape; the sections below show the
    parameters of the chosen shape.
    """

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
        self._sections: dict[str, QWidget] = {}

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
        """The parameter tables of the tip cap's shape, in display order."""
        if self._geometry().get("type") != "winglet":
            return (self.cap_table,)
        return (
            self.geometry_table,
            self.le_table,
            self.te_table,
            self.cant_toe_table,
            self.chord_table,
            self.winglet_tip_cap_table,
        )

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

        header = SectionTitle(title)

        layout.addWidget(header)
        self._content_layout.addWidget(section)
        self._sections[title] = section
        return layout

    def _create_general_section(self) -> None:
        layout = self._create_section("General", "information")
        self.general_table = self._property_table(
            [
                ("name", "Name"),
                ("type", "Type"),
                ("attach_to", "Lifting Surface"),
                ("shape", "Shape"),
            ]
        )
        self.general_table.cellChanged.connect(self._update_general)
        layout.addWidget(self.general_table)

    def _create_properties_sections(self) -> None:
        cap_layout = self._create_section("Cap")
        self.cap_table = self._property_table([(f.key, f.label) for f in _RAKED_FIELDS])
        cap_layout.addWidget(self.cap_table)

        geom_layout = self._create_section("Geometry", "geometry_add_winglet")
        self.geometry_table = self._property_table([(f.key, f.label) for f in _GEOMETRY_FIELDS])
        geom_layout.addWidget(self.geometry_table)

        le_layout = self._create_section("Leading Edge", "math-curve")
        self.le_table = self._property_table([(f.key, f.label) for f in _LE_COMMON_FIELDS])
        le_layout.addWidget(self.le_table)

        te_layout = self._create_section("Trailing Edge", "math-curve")
        self.te_table = self._property_table([(f.key, f.label) for f in _TE_COMMON_FIELDS])
        te_layout.addWidget(self.te_table)

        cant_layout = self._create_section("Orientation", "compass")
        self.cant_toe_table = self._property_table([(f.key, f.label) for f in _CANT_TOE_FIELDS])
        cant_layout.addWidget(self.cant_toe_table)

        chord_layout = self._create_section("Scaling", "arrows--horizontal")
        self.chord_table = self._property_table([(f.key, f.label) for f in _CHORD_FIELDS])
        chord_layout.addWidget(self.chord_table)

        wl_cap_layout = self._create_section("Winglet Tip Cap")
        self.winglet_tip_cap_table = self._property_table(
            [
                (_WINGLET_TIP_CAP_STYLE_FIELD.key, _WINGLET_TIP_CAP_STYLE_FIELD.label),
                (_WINGLET_TIP_CAP_LENGTH_FIELD.key, _WINGLET_TIP_CAP_LENGTH_FIELD.label),
            ]
        )
        wl_cap_layout.addWidget(self.winglet_tip_cap_table)

    def _geometry(self) -> dict[str, Any]:
        params = self._component.setdefault("parameters", {})
        geom = params.get("geometry")
        if not isinstance(geom, dict):
            geom = new_tip_cap_geometry()
            params["geometry"] = geom
        return geom

    def _edit_component(self, description: str, change_fn: Callable[[], None]) -> None:
        self._suppress_content_reload = True
        try:
            self._api.edit_component(self._component, description, change_fn)
        finally:
            self._suppress_content_reload = False

    def _load_general(self) -> None:
        if not isValid(self.general_table):
            return
        name = str(self._component.get("name") or self._component.get("id") or "")
        comp_type = str(self._component.get("type") or _TIP_CAP_TYPE)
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
                    and c.get("type") == _TIP_CAP_TYPE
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
        self._set_property_combo(
            self.general_table,
            "shape",
            str(self._geometry().get("type") or ""),
            list(_SHAPE_OPTIONS),
            self._on_shape_changed,
        )

    def _load_properties(self) -> None:
        if not isValid(self.geometry_table):
            return
        geom = self._geometry()
        try:
            shape = tip_cap_type(geom)
        except ValueError as exc:
            self._api.show_status(f"Invalid tip cap: {exc}", "warning", 4000)
            return
        is_winglet = shape == "winglet"
        self._sections["Cap"].setVisible(not is_winglet)
        for title in (
            "Geometry",
            "Leading Edge",
            "Trailing Edge",
            "Orientation",
            "Scaling",
            "Winglet Tip Cap",
        ):
            self._sections[title].setVisible(is_winglet)
        if not is_winglet:
            was_loading = self._loading
            self._loading = True
            try:
                self.bind_parametric_properties(
                    self.cap_table,
                    geom,
                    _RAKED_FIELDS if shape == "raked" else _CAP_FIELDS,
                    on_changed=self._on_parameter_changed,
                    api=self._api,
                )
            finally:
                self._loading = was_loading
            return
        winglet = winglet_parameters(geom)

        h_proj, s_proj = compute_winglet_projected_dimensions(winglet)
        geom_view: dict[str, Any] = {
            **geom,
            "match_wing_tangent": "true" if winglet.match_wing_tangent else "false",
            "winglet_height": winglet.winglet_height,
            "projected_height": h_proj,
            "projected_span": s_proj,
            "blend_radius": winglet.blend_radius,
        }
        le_fields = (
            _LE_COMMON_FIELDS
            if winglet.match_wing_tangent
            else (_LE_ROOT_FIELD, *_LE_COMMON_FIELDS)
        )
        te_fields = (
            _TE_COMMON_FIELDS
            if winglet.match_wing_tangent
            else (_TE_ROOT_FIELD, *_TE_COMMON_FIELDS)
        )

        wl_cap_fields = (
            (_WINGLET_TIP_CAP_STYLE_FIELD,)
            if winglet.tip_cap == "none"
            else (_WINGLET_TIP_CAP_STYLE_FIELD, _WINGLET_TIP_CAP_LENGTH_FIELD)
        )
        wl_cap_view: dict[str, Any] = {
            **geom,
            "tip_cap": winglet.tip_cap,
            "tip_cap_length": winglet.tip_cap_length,
        }

        was_loading = self._loading
        self._loading = True
        try:
            self.bind_parametric_properties(
                self.geometry_table,
                geom_view,
                _GEOMETRY_FIELDS,
                on_changed=self._on_parameter_changed,
                api=self._api,
            )
            self.bind_parametric_properties(
                self.le_table,
                geom,
                le_fields,
                on_changed=self._on_parameter_changed,
                api=self._api,
            )
            self.bind_parametric_properties(
                self.te_table,
                geom,
                te_fields,
                on_changed=self._on_parameter_changed,
                api=self._api,
            )
            self.bind_parametric_properties(
                self.cant_toe_table,
                geom,
                _CANT_TOE_FIELDS,
                on_changed=self._on_parameter_changed,
                api=self._api,
            )
            self.bind_parametric_properties(
                self.chord_table,
                geom,
                _CHORD_FIELDS,
                on_changed=self._on_parameter_changed,
                api=self._api,
            )
            self.bind_parametric_properties(
                self.winglet_tip_cap_table,
                wl_cap_view,
                wl_cap_fields,
                on_changed=self._on_parameter_changed,
                api=self._api,
            )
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

        self._edit_component("Rename tip cap", change)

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

        self._edit_component("Attach tip cap to lifting surface", change)

    def _on_shape_changed(self, shape: str) -> None:
        if self._loading:
            return
        geom = self._geometry()
        if shape == geom.get("type"):
            return
        replacement = new_tip_cap_geometry(shape, geom)

        def change() -> None:
            geom.clear()
            geom.update(replacement)

        self._edit_component(f"Set tip cap shape to {shape}", change)
        self._load_properties()

    def _on_match_wing_tangent_changed(self, val_str: str) -> None:
        if self._loading:
            return
        geom = self._geometry()
        val_bool = val_str.lower() == "true"

        def change() -> None:
            geom["match_wing_tangent"] = val_bool

        self._edit_component("Toggle tip cap match wing tangent", change)
        self._load_properties()

    def _on_parameter_changed(self, key: str, value: Any, expression: str | None) -> None:
        if self._loading:
            return
        if key == "match_wing_tangent":
            self._on_match_wing_tangent_changed(str(value))
            return
        geom = self._geometry()
        if key == "tip_cap":
            style = str(value)

            def change_cap() -> None:
                geom["tip_cap"] = style
                if "tip_cap_length" not in geom:
                    geom["tip_cap_length"] = WINGLET_DEFAULTS.tip_cap_length

            self._edit_component(f"Set winglet tip cap to {style}", change_cap)
            self._load_properties()
            return

        def change() -> None:
            geom[key] = float(value)
            set_expression(geom, key, expression)

        self._edit_component(f"Change tip cap {key}", change)
        self._load_properties()
