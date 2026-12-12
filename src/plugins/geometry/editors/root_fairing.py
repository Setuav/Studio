"""Component property editor for org.setuav.core:root-fairing."""

from __future__ import annotations

import weakref
from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import (
    QFrame,
    QLabel,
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

from ..engine.lifting_surface_root_fairing import (
    CARRY_THROUGH_DEFAULTS,
    ROOT_BLEND_DEFAULTS,
    carry_through_parameters,
    is_attached_to_body,
    new_root_fairing_geometry,
    resolve_parent_body,
    root_blend_parameters,
    root_fairing_exposed_span,
    root_fairing_type,
)

_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"
_ROOT_FAIRING_TYPE = "org.setuav.core:root-fairing"

_FAIRING_TYPE_OPTIONS = (
    ("straight", "Straight"),
    ("continue_wing", "Continuous"),
    ("fairing", "Blend"),
)

_DIRECTION_OPTIONS = (
    ("horizontal", "Horizontal"),
    ("follow_dihedral", "Follow Dihedral"),
)

# The main choice of a root extension, shown in General.
_MODE_FIELD = ParameterField(
    key="fairing_type",
    label="Shape",
    field_type=str,
    default="fairing",
    options=_FAIRING_TYPE_OPTIONS,
)

_DIRECTION_FIELD = ParameterField(
    key="direction",
    label="Direction",
    field_type=str,
    default=CARRY_THROUGH_DEFAULTS.direction,
    options=_DIRECTION_OPTIONS,
)

_BLEND_SPAN_FIELD = ParameterField(
    key="blend_span",
    label="Span",
    quantity="length",
    default=ROOT_BLEND_DEFAULTS.blend_span,
    min_value=0.0,
    max_value=2000.0,
    step=1.0,
    decimals=1,
)

_EDGE_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="extension",
        label="Extension",
        unit="x",
        default=ROOT_BLEND_DEFAULTS.le.extension,
        min_value=0.0,
        max_value=3.0,
        step=0.05,
        decimals=2,
    ),
    ParameterField(
        key="angle_deg",
        label="Takeoff Angle",
        quantity="angle",
        default=ROOT_BLEND_DEFAULTS.le.angle_deg,
        min_value=0.0,
        max_value=90.0,
        step=2.0,
        decimals=1,
    ),
    ParameterField(
        key="fullness",
        label="Fullness",
        default=ROOT_BLEND_DEFAULTS.le.fullness,
        min_value=0.0,
        max_value=1.0,
        step=0.05,
        decimals=2,
    ),
    ParameterField(
        key="z_offset",
        label="Z Offset",
        quantity="length",
        default=ROOT_BLEND_DEFAULTS.le.z_offset,
        min_value=-1000.0,
        max_value=1000.0,
        step=1.0,
        decimals=1,
    ),
)

_ROOT_PROFILE_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="thickness_scale",
        label="Thickness Scale",
        unit="x",
        default=ROOT_BLEND_DEFAULTS.thickness_scale,
        min_value=0.1,
        max_value=4.0,
        step=0.05,
        decimals=2,
    ),
)


class RootFairingEditor(PropertyTableMixin, QWidget):
    """Property editor for a lifting-surface Root Transition / Fairing subpart."""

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
        """All grouped parameter tables in display order."""
        return (
            self.properties_table,
            self.le_table,
            self.te_table,
            self.root_table,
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

    def _create_section(
        self, title: str, icon_name: str | None = None
    ) -> tuple[QWidget, QVBoxLayout]:
        section = QWidget()
        section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        header = SectionTitle(title)

        layout.addWidget(header)
        self._content_layout.addWidget(section)
        return section, layout

    def _create_general_section(self) -> None:
        _sec, layout = self._create_section("General", "fa6s.circle-info")
        self.general_table = self._property_table(
            [
                ("name", "Name"),
                ("type", "Type"),
                ("attach_to", "Lifting Surface"),
                (_MODE_FIELD.key, _MODE_FIELD.label),
            ]
        )
        self.general_table.cellChanged.connect(self._update_general)
        layout.addWidget(self.general_table)
        self.notice_label = QLabel("")
        self.notice_label.setWordWrap(True)
        self.notice_label.setVisible(False)
        layout.addWidget(self.notice_label)

    def _create_properties_sections(self) -> None:
        # The fields of the chosen shape: a straight extension's direction or a
        # blend's span; a continuous extension has none.
        self._transition_section, layout = self._create_section(
            "Root Extension", "geometry_add_root_fairing"
        )
        self.properties_table = self._property_table([])
        layout.addWidget(self.properties_table)

        self._le_section, le_layout = self._create_section("Leading Edge", "fa6s.bezier-curve")
        self.le_table = self._property_table([(f.key, f.label) for f in _EDGE_FIELDS])
        le_layout.addWidget(self.le_table)

        self._te_section, te_layout = self._create_section("Trailing Edge", "fa6s.bezier-curve")
        self.te_table = self._property_table([(f.key, f.label) for f in _EDGE_FIELDS])
        te_layout.addWidget(self.te_table)

        self._root_section, root_layout = self._create_section(
            "Root Profile", "fa6s.arrows-left-right"
        )
        self.root_table = self._property_table([(f.key, f.label) for f in _ROOT_PROFILE_FIELDS])
        root_layout.addWidget(self.root_table)

    def _geometry(self) -> dict[str, Any]:
        params = self._component.setdefault("parameters", {})
        geom = params.get("geometry")
        if not isinstance(geom, dict):
            geom = new_root_fairing_geometry("fairing")
            params["geometry"] = geom
        return geom

    def _edit_component(self, description: str, change_fn: Callable[[], None]) -> None:
        self._suppress_content_reload = True
        try:
            self._api.edit_component(self._component, description, change_fn)
        finally:
            self._suppress_content_reload = False

    def _parent_surface_and_body(
        self,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        project = self._api.project
        surface_id = str(self._component.get("attach_to") or "")
        if project is None or not surface_id:
            return None, None
        surface = project.get_component(surface_id)
        if not isinstance(surface, dict) or surface.get("type") != _LIFTING_SURFACE_TYPE:
            return None, None
        comps = project.data.get("components", [])
        body = resolve_parent_body(surface, comps if isinstance(comps, list) else None)
        return surface, (dict(body) if body is not None else None)

    def _load_general(self) -> None:
        if not isValid(self.general_table):
            return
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
            components = project.data["components"]
            for c in components:
                if (
                    isinstance(c, dict)
                    and c.get("type") == _ROOT_FAIRING_TYPE
                    and str(c.get("id") or "") != self_id
                    and c.get("attach_to")
                ):
                    occupied.add(str(c["attach_to"]))
            for c in components:
                if isinstance(c, dict) and c.get("type") == _LIFTING_SURFACE_TYPE:
                    cid = str(c["id"])
                    if cid in occupied and cid != surface_id:
                        continue
                    if not is_attached_to_body(c, components) and cid != surface_id:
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
        if not isValid(self.properties_table):
            return
        geom = self._geometry()
        try:
            ftype = root_fairing_type(geom)
        except ValueError as exc:
            self._api.show_status(f"Invalid root extension: {exc}", "warning", 4000)
            return

        surface, body = self._parent_surface_and_body()
        profiles = (
            surface.get("parameters", {}).get("geometry", {}).get("profiles", [])
            if surface is not None
            else []
        )
        y_root_abs, _exposed_span = (
            root_fairing_exposed_span(surface, profiles, body)
            if surface is not None and isinstance(profiles, list) and profiles
            else (0.0, 0.0)
        )

        transition_fields: list[ParameterField] = []
        transition_view: dict[str, Any] = {"fairing_type": ftype}

        if ftype == "straight":
            try:
                ct = carry_through_parameters(geom)
            except ValueError as exc:
                self._api.show_status(f"Invalid straight transition: {exc}", "warning", 4000)
                return
            transition_fields.append(_DIRECTION_FIELD)
            transition_view["direction"] = ct.direction
        elif ftype == "fairing":
            transition_fields.append(_BLEND_SPAN_FIELD)
            raw_span = geom.get("blend_span")
            if isinstance(raw_span, (int, float)) and not isinstance(raw_span, bool):
                transition_view["blend_span"] = (
                    float(raw_span) if float(raw_span) > 0.0 else y_root_abs
                )
            else:
                transition_view["blend_span"] = y_root_abs
            geom_exprs = geom.get("_expressions")
            if isinstance(geom_exprs, dict) and "blend_span" in geom_exprs:
                transition_view["_expressions"] = {"blend_span": geom_exprs["blend_span"]}

        is_fairing = ftype == "fairing"
        self._transition_section.setVisible(bool(transition_fields))
        self._le_section.setVisible(is_fairing)
        self._te_section.setVisible(is_fairing)
        self._root_section.setVisible(is_fairing)

        notice = ""
        if surface is not None and body is None:
            notice = "Attach the lifting surface to a fuselage to enable root transitions."
        self.notice_label.setText(notice)
        self.notice_label.setVisible(bool(notice))

        was_loading = self._loading
        self._loading = True
        try:
            self._bind_single_parametric_field(
                self.general_table,
                _MODE_FIELD,
                transition_view,
                self._on_transition_changed,
                self._api,
            )
            self.bind_parametric_properties(
                self.properties_table,
                transition_view,
                transition_fields,
                on_changed=self._on_transition_changed,
                api=self._api,
            )

            if is_fairing:
                try:
                    blend_params = root_blend_parameters(geom)
                except ValueError as exc:
                    self._api.show_status(f"Invalid fairing parameters: {exc}", "warning", 4000)
                    return
                le_data = dict(geom.get("le") or {})
                te_data = dict(geom.get("te") or {})
                le_data.setdefault("z_offset", blend_params.le.z_offset)
                te_data.setdefault("z_offset", blend_params.te.z_offset)
                self.bind_parametric_properties(
                    self.le_table,
                    le_data,
                    _EDGE_FIELDS,
                    on_changed=lambda k, v, e: self._on_edge_changed("le", k, v, e),
                    api=self._api,
                )
                self.bind_parametric_properties(
                    self.te_table,
                    te_data,
                    _EDGE_FIELDS,
                    on_changed=lambda k, v, e: self._on_edge_changed("te", k, v, e),
                    api=self._api,
                )
                self.bind_parametric_properties(
                    self.root_table,
                    geom,
                    _ROOT_PROFILE_FIELDS,
                    on_changed=self._on_root_profile_changed,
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

        self._edit_component("Rename root extension", change)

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

        self._edit_component("Attach root extension to lifting surface", change)
        self._load_properties()

    def _on_fairing_type_changed(self, new_type: str) -> None:
        if self._loading:
            return
        params = self._component.setdefault("parameters", {})
        current = params.get("geometry")

        def change() -> None:
            params["geometry"] = new_root_fairing_geometry(new_type, current)

        self._edit_component(f"Set root transition mode to {new_type}", change)
        self._load_properties()

    def _on_direction_changed(self, new_dir: str) -> None:
        if self._loading:
            return
        geom = self._geometry()

        def change() -> None:
            geom["direction"] = new_dir

        self._edit_component(f"Set straight transition direction to {new_dir}", change)

    def _on_transition_changed(self, key: str, value: Any, expression: str | None) -> None:
        if self._loading:
            return
        if key == "fairing_type":
            self._on_fairing_type_changed(str(value))
        elif key == "direction":
            self._on_direction_changed(str(value))
        elif key == "blend_span":
            geom = self._geometry()

            def change() -> None:
                geom["blend_span"] = float(value)
                set_expression(geom, "blend_span", expression)

            self._edit_component("Change root extension span", change)

    def _on_edge_changed(self, edge: str, key: str, value: Any, expression: str | None) -> None:
        if self._loading:
            return
        geom = self._geometry()
        target = geom.setdefault(edge, {})

        def change() -> None:
            target[key] = float(value)
            set_expression(target, key, expression)

        self._edit_component(f"Change root extension {edge}.{key}", change)

    def _on_root_profile_changed(self, key: str, value: Any, expression: str | None) -> None:
        if self._loading:
            return
        geom = self._geometry()

        def change() -> None:
            geom[key] = float(value)
            set_expression(geom, key, expression)

        self._edit_component(f"Change root extension {key}", change)
