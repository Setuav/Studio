"""Shared component-level transform editor."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api import AttachmentAnchorContribution, ParameterField, StudioAPI
from setuav_studio.model.expression import get_expression, set_expression
from setuav_studio.ui.style.theme import table_header_height, table_row_height
from setuav_studio.ui.widget.button import set_native_button, set_swatch_button
from setuav_studio.ui.widget.color_popup import pick_color
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.spinbox import (
    NoWheelComboBox,
    evaluate_table_cell_input,
    set_table_spinbox,
)
from setuav_studio.ui.widget.table import ExpressionPropertyCell, PropertyTableMixin
from setuav_studio.utilities.transform import attached_component_ids, components_by_id

_VEHICLE_LABEL = "Vehicle"
_ORIGIN_ANCHOR_LABEL = "Origin"


class TransformEditor(PropertyTableMixin, QWidget):
    """Edit what a component is attached to, optional anchor point, and relative transform.

    When a registered attachment anchor is active on the parent component, Position X/Y/Z
    acts as an offset relative to the resolved anchor point (never locked).
    """

    table_combo_cls = NoWheelComboBox
    table_scroll_policy_off = True
    table_max_visible_rows = None
    table_property_text_spinbox = True
    table_edit_triggers = QAbstractItemView.EditTrigger.NoEditTriggers
    table_value_placeholder = "-"
    table_value_editable_default = False

    def __init__(
        self,
        api: StudioAPI,
        component: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("core.transform_editor")
        self._api = api
        component_id = str(component["id"])
        self._component = (
            api.project.get_component(component_id)
            if api.project is not None and component_id
            else None
        )
        self._loading = False
        self._reference_row_keys: list[str] = []

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._content_layout.setContentsMargins(6, 6, 6, 8)
        self._content_layout.setSpacing(10)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(content)
        root_layout.addWidget(scroll)

        self._create_reference_section()
        self._create_transform_section()
        self._create_appearance_section()
        self._content_layout.addStretch(1)

        if self._component is not None:
            self._load_component(self._component)
            api.on_project_content_changed(self._on_project_content_changed)
        else:
            self._set_enabled(False)

    def _on_project_content_changed(self, _project: Any = None) -> None:
        if self._loading or self._component is None:
            return
        comp_id = str(self._component.get("id") or "")
        if comp_id and self._api.project is not None:
            live = self._api.project.get_component(comp_id)
            if live is not None:
                self._component = live
        self._load_component(self._component)

    def _create_section(self, title: str, icon_name: str) -> QVBoxLayout:
        section = QWidget()
        section.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Maximum,
        )
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        header = SectionTitle(title, section)

        layout.addWidget(header)
        self._content_layout.addWidget(section)
        return layout

    def _create_reference_section(self) -> None:
        layout = self._create_section("Reference Frame", "transform")
        rows = [
            ("component", "Component"),
            ("attach_to", "Attached to"),
        ]
        self._reference_row_keys = [key for key, _ in rows]
        self.reference_table = self._property_table(rows)
        layout.addWidget(self.reference_table)

    def _create_transform_section(self) -> None:
        layout = self._create_section("Transform", "transform")
        self.transform_table = QTableWidget(2, 3)
        self.transform_table.setHorizontalHeaderLabels(["X", "Y", "Z"])
        self.transform_table.setVerticalHeaderLabels(["Position", "Rotation"])
        self.transform_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.transform_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.transform_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.transform_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.transform_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.transform_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.transform_table.horizontalHeader().setFixedHeight(table_header_height())
        self.transform_table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.transform_table.verticalHeader().setDefaultSectionSize(table_row_height())
        self.transform_table.verticalHeader().setMinimumWidth(96)
        self.transform_table.setAlternatingRowColors(True)
        self.transform_table.setFixedHeight(table_header_height() + 2 * table_row_height() + 2)

        self.position_spins = {
            axis: self._set_transform_spin(
                row=0,
                column=column,
                minimum=-1_000_000_000.0,
                maximum=1_000_000_000.0,
                step=1.0,
                decimals=3,
                quantity="length",
                suffix="mm",
            )
            for column, axis in enumerate(("x", "y", "z"))
        }
        self.rotation_spins = {
            axis: self._set_transform_spin(
                row=1,
                column=column,
                minimum=-360.0,
                maximum=360.0,
                step=1.0,
                decimals=3,
                quantity="angle",
                suffix="°",
            )
            for column, axis in enumerate(("roll", "pitch", "yaw"))
        }
        layout.addWidget(self.transform_table)

    def _create_appearance_section(self) -> None:
        layout = self._create_section("Appearance", "view_colored")
        self.appearance_table = self._property_table([("color", "Color")])
        cell = QWidget(self.appearance_table)
        cell_layout = QHBoxLayout(cell)
        cell_layout.setContentsMargins(2, 1, 2, 1)
        cell_layout.setSpacing(4)
        self.color_button = QPushButton(cell)
        self.color_button.setToolTip("Choose the color the component is drawn in")
        self.color_button.clicked.connect(self._choose_color)
        self.default_color_button = QPushButton("Default", cell)
        self.default_color_button.setFlat(True)
        set_native_button(self.default_color_button)
        self.default_color_button.setToolTip("Draw the component in the default gray")
        self.default_color_button.clicked.connect(self._reset_color)
        cell_layout.addWidget(self.color_button, 1)
        cell_layout.addWidget(self.default_color_button)
        self.appearance_table.setCellWidget(0, 1, cell)
        layout.addWidget(self.appearance_table)

    def _load_color(self, component: dict[str, Any]) -> None:
        color = self._api.component_color(str(component["id"]))
        self.color_button.setText(color)
        set_swatch_button(self.color_button, color)
        self.default_color_button.setEnabled("color" in component)

    def _choose_color(self) -> None:
        component = self._component
        if component is None:
            return
        current = QColor(self._api.component_color(str(component["id"])))
        chosen = pick_color(current, self.color_button, "Component Color")
        if chosen is not None:
            self._api.set_component_color(str(component["id"]), chosen.name().upper())

    def _reset_color(self) -> None:
        if self._component is not None:
            self._api.set_component_color(str(self._component["id"]), None)

    def _transform(self) -> dict[str, Any]:
        if self._component is None:
            return {}
        tf = self._component.get("transform")
        if not isinstance(tf, dict):
            tf = {}
            self._component["transform"] = tf
        return tf

    def _position(self) -> dict[str, Any]:
        tf = self._transform()
        pos = tf.get("position")
        if not isinstance(pos, dict):
            pos = {}
            tf["position"] = pos
        return pos

    def _rotation(self) -> dict[str, Any]:
        tf = self._transform()
        rot = tf.get("rotation")
        if not isinstance(rot, dict):
            rot = {}
            tf["rotation"] = rot
        return rot

    def _anchor_offset(self, anchor: dict[str, Any]) -> dict[str, Any]:
        raw = anchor.get("offset")
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, (list, tuple)) and len(raw) >= 3:
            offset: dict[str, Any] = {
                "x": _number(raw[0]),
                "y": _number(raw[1]),
                "z": _number(raw[2]),
            }
        else:
            offset = {
                "x": _number(anchor.get("x_offset")),
                "y": _number(anchor.get("y_offset")),
                "z": _number(anchor.get("z_offset")),
            }
        anchor["offset"] = offset
        return offset

    def _available_anchors(
        self,
        component: dict[str, Any],
        components: dict[str, dict[str, Any]],
    ) -> tuple[AttachmentAnchorContribution, ...]:
        if component.get("type") in self._api.subpart_types:
            return ()
        target_id = str(component.get("attach_to") or "")
        target = components.get(target_id) if target_id else None
        if target is None:
            return ()
        all_anchors = self._api.attachment_anchors_for(str(target.get("type") or ""))
        comp_type = str(component.get("type") or "")
        return tuple(
            anchor
            for anchor in all_anchors
            if (anchor.component_types is None or comp_type in anchor.component_types)
            and (anchor.available_when is None or anchor.available_when(target))
        )

    def _active_anchor(
        self,
        component: dict[str, Any],
        available: Sequence[AttachmentAnchorContribution],
    ) -> tuple[AttachmentAnchorContribution | None, dict[str, Any] | None]:
        raw_anchor = component.get("anchor")
        if not isinstance(raw_anchor, dict):
            return None, None
        anchor_id = str(raw_anchor.get("type") or "")
        for contrib in available:
            if contrib.id == anchor_id:
                return contrib, raw_anchor
        return None, None

    def _anchor_fields(
        self,
        component: dict[str, Any],
        contrib: AttachmentAnchorContribution,
        anchor: dict[str, Any],
    ) -> tuple[ParameterField, ...]:
        base = contrib.fields(anchor) if callable(contrib.fields) else contrib.fields
        comp_contrib = self._api.get_component_type(str(component.get("type") or ""))
        if comp_contrib is not None and comp_contrib.anchor_fields is not None:
            extra = comp_contrib.anchor_fields(anchor, contrib.id)
            if extra:
                return (*base, *extra)
        return base

    def _set_transform_spin(
        self,
        *,
        row: int,
        column: int,
        minimum: float,
        maximum: float,
        step: float,
        decimals: int,
        quantity: str,
        suffix: str,
        target_data: dict[str, Any] | None = None,
        transform_kind: str = "position",
        axis: str = "x",
        value: float | str = 0.0,
        label: str = "",
    ) -> ExpressionPropertyCell:
        return set_table_spinbox(
            self.transform_table,
            row,
            column,
            value,
            min_val=minimum,
            max_val=maximum,
            step=step,
            decimals=decimals,
            quantity=quantity,
            suffix=suffix,
            target_data=target_data,
            property_key=axis,
            raw_callback=True,
            api=self._api,
            label=label,
            on_changed=lambda val, k=transform_kind, a=axis: self._on_transform_changed(k, a, val),
        )

    def _load_component(self, component: dict[str, Any]) -> None:
        self._component = component
        self._loading = True
        try:
            active_contrib, anchor = self._load_reference_section(component)
            self._load_color(component)
            self._load_transform_rows(active_contrib, anchor)
        finally:
            self._loading = False

    def _load_reference_section(
        self,
        component: dict[str, Any],
    ) -> tuple[AttachmentAnchorContribution | None, dict[str, Any] | None]:
        project = self._api.project
        assert project is not None
        components = components_by_id(project)
        available = self._available_anchors(component, components)
        active_contrib, anchor = self._active_anchor(component, available)
        fields = (
            self._anchor_fields(component, active_contrib, anchor)
            if active_contrib is not None and anchor is not None
            else ()
        )

        rows: list[tuple[str, str]] = [
            ("component", "Component"),
            ("attach_to", "Attached to"),
        ]
        if available:
            rows.append(("anchor_mode", "Anchor"))
            for field in fields:
                rows.append((f"anchor:{field.key}", field.label))

        row_keys = [key for key, _ in rows]
        if row_keys != self._reference_row_keys:
            self._configure_property_table(self.reference_table, rows)
            self._reference_row_keys = row_keys

        self._set_property_value(
            self.reference_table,
            "component",
            str(component.get("name") or component.get("id") or ""),
            editable=False,
        )
        self._load_attach_to(component, components)

        if available:
            options = [("", _ORIGIN_ANCHOR_LABEL)] + [(a.id, a.name) for a in available]
            current_anchor_id = active_contrib.id if active_contrib is not None else ""
            self._set_property_combo(
                self.reference_table,
                "anchor_mode",
                current_anchor_id,
                options,
                self._on_anchor_mode_changed,
            )

        if active_contrib is not None and anchor is not None:
            for field in fields:
                self._bind_anchor_field(active_contrib, anchor, field)

        return active_contrib, anchor

    def _bind_anchor_field(
        self,
        contrib: AttachmentAnchorContribution,
        anchor: dict[str, Any],
        field: ParameterField,
    ) -> None:
        row_key = f"anchor:{field.key}"
        if field.options is not None:
            current = str(anchor.get(field.key, field.default))
            self._set_property_combo(
                self.reference_table,
                row_key,
                current,
                field.options,
                lambda val, c=contrib, k=field.key: self._on_anchor_combo_changed(c, k, val),
            )
            return

        val = _number(anchor.get(field.key, field.default))
        self._set_property_spinbox(
            self.reference_table,
            row_key,
            val,
            min_val=-1_000_000_000.0 if field.min_value is None else field.min_value,
            max_val=1_000_000_000.0 if field.max_value is None else field.max_value,
            step=1.0 if field.step is None else field.step,
            decimals=field.decimals,
            quantity=field.quantity,
            suffix=field.unit,
            expression=get_expression(anchor, field.key),
            raw_callback=True,
            api=self._api,
            on_changed=lambda text, c=contrib, f=field: self._on_anchor_numeric_changed(c, f, text),
        )

    def _load_transform_rows(
        self,
        active_contrib: AttachmentAnchorContribution | None,
        anchor: dict[str, Any] | None,
    ) -> None:
        using_offset = active_contrib is not None and anchor is not None
        pos_data = (
            self._anchor_offset(anchor) if using_offset and anchor is not None else self._position()
        )
        rot = self._rotation()

        row0_label = "Offset" if using_offset else "Position"
        self.transform_table.setVerticalHeaderLabels([row0_label, "Rotation"])

        for col, axis in enumerate(("x", "y", "z")):
            spin = self._set_transform_spin(
                row=0,
                column=col,
                minimum=-1_000_000_000.0,
                maximum=1_000_000_000.0,
                step=1.0,
                decimals=3,
                quantity="length",
                suffix="mm",
                target_data=pos_data,
                transform_kind="position",
                axis=axis,
                value=_number(pos_data.get(axis)),
                label=f"{row0_label} {axis.upper()}",
            )
            spin.setEnabled(True)
            spin.setToolTip(
                "Offset relative to the active Reference Frame anchor point" if using_offset else ""
            )
            self.position_spins[axis] = spin

        for col, axis in enumerate(("roll", "pitch", "yaw")):
            self.rotation_spins[axis] = self._set_transform_spin(
                row=1,
                column=col,
                minimum=-360.0,
                maximum=360.0,
                step=1.0,
                decimals=3,
                quantity="angle",
                suffix="°",
                target_data=rot,
                transform_kind="rotation",
                axis=axis,
                value=_number(rot.get(axis)),
                label=f"Rotation {axis.title()}",
            )

    def _on_transform_changed(self, kind: str, axis: str, value: Any) -> None:
        if self._loading or self._component is None:
            return
        spins = self.position_spins if kind == "position" else self.rotation_spins
        spin = spins.get(axis)
        parsed = evaluate_table_cell_input(
            value,
            self._api,
            cell=spin,
            label=f"{kind.title()} {axis.upper()}",
            min_val=-360.0 if kind == "rotation" else -1_000_000_000.0,
            max_val=360.0 if kind == "rotation" else 1_000_000_000.0,
        )
        if parsed is None:
            return
        num_val, expr_to_store = parsed
        if spin is not None and expr_to_store is None and spin.value() != num_val:
            spin.setText(str(num_val))
        component = self._component
        project = self._api.project
        components = components_by_id(project) if project is not None else {}
        active_contrib, anchor = self._active_anchor(
            component, self._available_anchors(component, components)
        )

        def change() -> None:
            if kind == "position" and active_contrib is not None and anchor is not None:
                target = self._anchor_offset(anchor)
            else:
                target = self._position() if kind == "position" else self._rotation()
            target[axis] = num_val
            set_expression(target, axis, expr_to_store)

        self._api.edit_component(
            component,
            f"Edit transform of {component.get('name') or 'component'}",
            change,
        )

    def _is_attachable_target(self, target_type: str) -> bool:
        contrib = self._api.get_component_type(target_type)
        return contrib is None or contrib.can_be_attach_target

    def _load_attach_to(
        self,
        component: dict[str, Any],
        components: dict[str, dict[str, Any]],
    ) -> None:
        current = str(component.get("attach_to") or "")
        if component.get("type") in self._api.subpart_types:
            target = components.get(current)
            name = str(target.get("name") or current) if target else _VEHICLE_LABEL
            self._set_property_value(self.reference_table, "attach_to", name, editable=False)
            return
        component_id = str(component["id"])
        excluded = {component_id} | attached_component_ids(component_id, components)
        comp_contrib = self._api.get_component_type(str(component.get("type") or ""))
        allowed_targets = (
            set(comp_contrib.attachable_targets)
            if comp_contrib is not None and comp_contrib.attachable_targets is not None
            else None
        )
        options = [("", _VEHICLE_LABEL)] + [
            (other_id, str(other.get("name") or other_id))
            for other_id, other in components.items()
            if other_id not in excluded
            and other.get("type") not in self._api.subpart_types
            and (
                other_id == current
                or (
                    self._is_attachable_target(str(other.get("type") or ""))
                    and (allowed_targets is None or str(other.get("type") or "") in allowed_targets)
                )
            )
        ]
        self._set_property_combo(
            self.reference_table, "attach_to", current, options, self._on_attach_to_changed
        )

    def _on_attach_to_changed(self, target_id: str) -> None:
        if self._loading or self._component is None:
            return
        if target_id == str(self._component.get("attach_to") or ""):
            return
        self._loading = True
        try:
            self._api.attach_component(
                self._component, target_id or None, preserve_world_transform=True
            )
        finally:
            self._loading = False
        self._load_component(self._component)

    def _on_anchor_mode_changed(self, anchor_id: str) -> None:
        if self._loading or self._component is None:
            return
        component = self._component
        raw_anchor = component.get("anchor")
        current_id = str(raw_anchor.get("type") or "") if isinstance(raw_anchor, dict) else ""
        if anchor_id == current_id:
            return

        contrib = self._api.attachment_anchor(anchor_id) if anchor_id else None
        comp_contrib = self._api.get_component_type(str(component.get("type") or ""))
        comp_name = str(component.get("name") or component.get("id") or "component")

        def change() -> None:
            if contrib is None:
                component.pop("anchor", None)
            else:
                component["anchor"] = contrib.create_default()
            if comp_contrib is not None and comp_contrib.on_anchor_changed is not None:
                comp_contrib.on_anchor_changed(
                    component, contrib.id if contrib is not None else None
                )

        self._api.edit_component(
            component,
            f"Set {comp_name} anchor to {contrib.name if contrib else _ORIGIN_ANCHOR_LABEL}",
            change,
        )

    def _on_anchor_combo_changed(
        self,
        contrib: AttachmentAnchorContribution,
        key: str,
        value: str,
    ) -> None:
        if self._loading or self._component is None:
            return
        anchor = self._component.get("anchor")
        if not isinstance(anchor, dict) or str(anchor.get(key, "")) == value:
            return
        component = self._component

        def change() -> None:
            anchor[key] = value
            if contrib.on_field_changed is not None:
                contrib.on_field_changed(anchor, key, value)

        self._api.edit_component(component, f"Change anchor {key}", change)

    def _on_anchor_numeric_changed(
        self,
        contrib: AttachmentAnchorContribution,
        field: ParameterField,
        raw_value: Any,
    ) -> None:
        if self._loading or self._component is None:
            return
        anchor = self._component.get("anchor")
        if not isinstance(anchor, dict):
            return
        cell = self._property_cell(self.reference_table, f"anchor:{field.key}")
        parsed = evaluate_table_cell_input(
            raw_value,
            self._api,
            cell=cell,
            label=field.label,
            min_val=-1_000_000_000.0 if field.min_value is None else field.min_value,
            max_val=1_000_000_000.0 if field.max_value is None else field.max_value,
        )
        if parsed is None:
            return
        num_val, expr = parsed
        if cell is not None and expr is None and cell.value() != num_val:
            cell.setText(str(num_val))
        component = self._component

        def change() -> None:
            anchor[field.key] = num_val
            set_expression(anchor, field.key, expr)
            if contrib.on_field_changed is not None:
                contrib.on_field_changed(anchor, field.key, num_val)

        self._api.edit_component(component, f"Change anchor {field.key}", change)

    def _set_enabled(self, enabled: bool) -> None:
        self.reference_table.setEnabled(enabled)
        self.transform_table.setEnabled(enabled)
        self.appearance_table.setEnabled(enabled)


def _number(value: object) -> float:
    if isinstance(value, (int, float, str)):
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0
    return 0.0
