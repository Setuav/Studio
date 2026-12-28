"""Shared physical-envelope editor for non-geometric components."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHeaderView,
    QScrollArea,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api import StudioAPI, StudioEvents
from setuav_studio.ui.language import shown
from setuav_studio.ui.style.theme import table_header_height, table_row_height
from setuav_studio.ui.widget.section import SectionTitle, add_section
from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input, set_table_spinbox
from setuav_studio.ui.widget.table import (
    ExpressionPropertyCell,
    PropertyTableMixin,
    set_field_from_cell,
)
from setuav_studio.units import get_unit_manager
from setuav_studio.utilities.envelope import (
    is_geometry_envelope,
    resolve_component_envelope,
)

translate = QCoreApplication.translate

_CYLINDER_AXES = (("x", "X"), ("y", "Y"), ("z", "Z"))


class EnvelopeEditor(PropertyTableMixin, QWidget):
    """Edit a component's local bounding envelope and show its volume."""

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
        self.setObjectName("core.envelope_editor")
        self._api = api
        component_id = str(component["id"])
        self._component = (
            api.project.get_component(component_id)
            if api.project is not None and component_id
            else None
        )
        self._loading = False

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

        self._create_definition_section()
        self._create_dimensions_section()
        self._create_offset_section()
        self._create_sections_section()
        self._content_layout.addStretch(1)

        self._component_id = component_id
        if self._component is not None:
            self._load_component(self._component)
        else:
            self._set_enabled(False)

        self._api.on_project_content_changed(self._on_project_content_changed)
        self._api.subscribe(StudioEvents.UNITS_CHANGED, self._on_units_changed)

    def _on_units_changed(self, _payload: Any = None) -> None:
        if not self._loading and self._component is not None:
            self._load_component(self._component)

    def _on_project_content_changed(self, _project: Any = None) -> None:
        if self._loading or not self._component_id:
            return
        project = self._api.project
        if project is None:
            return
        comp = project.get_component(self._component_id)
        if comp is not None:
            self._component = comp
            self._load_component(comp)

    def closeEvent(self, event: Any) -> None:
        self._api.remove_project_content_listener(self._on_project_content_changed)
        self._api.unsubscribe(StudioEvents.UNITS_CHANGED, self._on_units_changed)
        super().closeEvent(event)

    def _defined_shapes(self) -> list[tuple[str, str]]:
        """Shapes that a hand-defined envelope can take; geometry-derived envelopes keep
        the shape they were integrated with."""
        return [
            ("box", self.tr("Box")),
            ("cylinder", self.tr("Cylinder")),
            ("sphere", self.tr("Sphere")),
        ]

    def _shape_name(self, shape: str) -> str:
        """The name of a shape, which a plugin gives when only its geometry makes it."""
        name = shape.replace("_", " ").title()
        return dict(self._defined_shapes()).get(shape) or shown(name)

    def _create_definition_section(self) -> None:
        layout = add_section(self._content_layout, self.tr("Envelope"))
        self.definition_table = self._property_table(
            [
                ("component", self.tr("Component")),
                ("shape", self.tr("Shape")),
                ("axis", self.tr("Cylinder Axis")),
                ("volume", self.tr("Volume")),
            ]
        )
        layout.addWidget(self.definition_table)
        self._set_property_combo(
            self.definition_table,
            "shape",
            "box",
            self._defined_shapes(),
            self._on_shape_changed,
        )
        self.shape_combo = self._find_combo(self.definition_table, "shape")
        self._set_property_combo(
            self.definition_table,
            "axis",
            "x",
            list(_CYLINDER_AXES),
            self._on_axis_changed,
        )
        self.axis_combo = self._find_combo(self.definition_table, "axis")

    def _create_dimensions_section(self) -> None:
        layout = add_section(self._content_layout, self.tr("Dimensions"))
        self.dimensions_table = self._vector_table(self.tr("Size"))
        self.dimension_spins = {
            axis: self._set_vector_spin(self.dimensions_table, column, axis)
            for column, axis in enumerate(("x", "y", "z"))
        }
        layout.addWidget(self.dimensions_table)

    def _create_offset_section(self) -> None:
        layout = add_section(self._content_layout, self.tr("Local Offset"))
        self.offset_table = self._vector_table(self.tr("Offset"))
        self.offset_spins = {
            axis: self._set_vector_spin(self.offset_table, column, axis)
            for column, axis in enumerate(("x", "y", "z"))
        }
        layout.addWidget(self.offset_table)

    def _create_sections_section(self) -> None:
        self._sections_container = QWidget()
        layout = QVBoxLayout(self._sections_container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        self._sections_title = SectionTitle("", self._sections_container)
        layout.addWidget(self._sections_title)

        self.sections_table = QTableWidget(0, 5)
        self.sections_table.setHorizontalHeaderLabels(
            [
                self.tr("Station"),
                self.tr("Width"),
                self.tr("Height"),
                self.tr("Z Pos"),
                self.tr("Shape"),
            ]
        )
        self.sections_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.sections_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.sections_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.sections_table.setAlternatingRowColors(True)
        columns = self.sections_table.horizontalHeader()
        columns.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        columns.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.sections_table.horizontalHeader().setFixedHeight(table_header_height())
        self.sections_table.verticalHeader().setDefaultSectionSize(table_row_height())
        self.sections_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sections_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.sections_table)

        self._content_layout.addWidget(self._sections_container)
        self._sections_container.setVisible(False)

    @staticmethod
    def _vector_table(row_label: str) -> QTableWidget:
        table = QTableWidget(1, 3)
        table.setHorizontalHeaderLabels(
            [
                translate("EnvelopeEditor", "X"),
                translate("EnvelopeEditor", "Y"),
                translate("EnvelopeEditor", "Z"),
            ]
        )
        table.setVerticalHeaderLabels([row_label])
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setTabKeyNavigation(False)
        table.setAlternatingRowColors(True)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setFixedHeight(table_header_height())
        table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        table.verticalHeader().setDefaultSectionSize(table_row_height())
        table.verticalHeader().setMinimumWidth(96)
        table.setFixedHeight(table_header_height() + table_row_height() + 2)
        return table

    def _set_vector_spin(
        self,
        table: QTableWidget,
        column: int,
        _axis: str,
    ) -> ExpressionPropertyCell:
        cell = set_table_spinbox(
            table,
            0,
            column,
            0.0,
            min_val=0.0 if table is self.dimensions_table else -1_000_000_000.0,
            max_val=1_000_000_000.0,
            step=1.0,
            decimals=3,
            quantity="length",
            suffix="mm",
            raw_callback=True,
            on_changed=lambda raw: self._on_vector_changed(cell, raw),
            api=self._api,
        )
        return cell

    def _on_vector_changed(self, cell: ExpressionPropertyCell, raw: str) -> None:
        if self._loading or self._component is None:
            return
        size_axis = next((a for a, s in self.dimension_spins.items() if s is cell), None)
        offset_axis = next((a for a, s in self.offset_spins.items() if s is cell), None)
        key = f"envelope_size_{size_axis}" if size_axis else f"envelope_offset_{offset_axis}"
        parsed = evaluate_table_cell_input(raw, self._api, cell=cell, label=self.tr("Envelope"))
        if parsed is None:
            return
        value, formula = parsed
        if set_field_from_cell(self._api, self._component, key, value, formula, cell=cell):
            self._update_volume_display()

    def _load_component(self, component: dict[str, Any]) -> None:
        self._loading = True
        try:
            self._set_property_value(
                self.definition_table,
                "component",
                str(component.get("name") or component.get("id") or ""),
                editable=False,
            )
            envelope = self._envelope(component)
            shape = str(envelope.get("shape") or "box")
            derived = is_geometry_envelope(envelope)
            size_derived = derived or self._api.envelope_fields(component)[0].readonly
            if self.shape_combo is not None:
                self.shape_combo.clear()
                for value, label in self._defined_shapes():
                    self.shape_combo.addItem(label, value)
                if self.shape_combo.findData(shape) < 0:
                    self.shape_combo.addItem(self._shape_name(shape), shape)
                self.shape_combo.setCurrentIndex(self.shape_combo.findData(shape))
                self.shape_combo.setEnabled(not size_derived)
            if self.axis_combo is not None:
                cylinder = shape == "cylinder"
                axis = str(envelope["axis"]) if cylinder else "x"
                self.axis_combo.setCurrentIndex(self.axis_combo.findData(axis))
                self.axis_combo.setEnabled(cylinder and not size_derived)
            for spin in self.dimension_spins.values():
                spin.setEnabled(not size_derived)
            for spin in self.offset_spins.values():
                spin.setEnabled(not derived)
            self._load_vector(
                self.dimension_spins,
                envelope.get("size_mm"),
            )
            self._load_vector(
                self.offset_spins,
                envelope.get("offset_mm"),
            )
            self._load_sections(envelope.get("sections"))
            self._update_volume_display()
        finally:
            self._loading = False

    def _load_sections(self, sections: object) -> None:
        if isinstance(sections, list) and sections:
            self._sections_container.setVisible(True)
            self.sections_table.setRowCount(len(sections))
            self.sections_table.setFixedHeight(
                table_header_height() + len(sections) * table_row_height() + 2
            )
            from PySide6.QtWidgets import QTableWidgetItem

            units = get_unit_manager()
            # The cells have no room for the unit.
            self._sections_title.label.setText(
                f"{self.tr('BBox Sections')} [{units.get_unit_symbol('length')}]"
            )
            for row, sec in enumerate(sections):
                if not isinstance(sec, dict):
                    continue
                pos = sec.get("position", {}) if isinstance(sec.get("position"), dict) else {}
                lengths = (
                    sec.get("station_x_mm", sec.get("span_y_mm", 0.0)),
                    sec.get("width_mm", sec.get("chord_mm", 0.0)),
                    sec.get("height_mm", sec.get("thickness_mm", 0.0)),
                    pos.get("z", 0.0),
                )
                sh = sec.get("shape", "box")
                for col, val in enumerate(
                    (
                        *(units.format_number(_number(v), "length", 1) for v in lengths),
                        self._shape_name(str(sh)),
                    )
                ):
                    item = QTableWidgetItem(val)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.sections_table.setItem(row, col, item)
        else:
            self._sections_container.setVisible(False)
            self.sections_table.setRowCount(0)
            self.sections_table.setFixedHeight(0)

    def _on_shape_changed(self, shape: str) -> None:
        self._set_choice("envelope_shape", shape)

    def _on_axis_changed(self, axis: str) -> None:
        self._set_choice("envelope_axis", axis)

    def _set_choice(self, key: str, value: str) -> None:
        if self._loading or self._component is None:
            return
        if set_field_from_cell(self._api, self._component, key, value, None):
            self._update_volume_display()
        else:
            self._load_component(self._component)

    def _update_volume_display(self) -> None:
        self._set_property_spinbox(
            self.definition_table,
            "volume",
            self.volume_value() / 1_000_000.0,
            quantity="volume",
            unit="dm3",
            decimals=3,
            label=self.tr("Volume"),
            read_only=True,
        )

    def volume_value(self) -> float:
        """Return the current envelope volume in cubic millimetres."""
        if self._component is None:
            return 0.0
        return _number(self._envelope(self._component).get("volume_mm3"))

    def _envelope(self, component: dict[str, Any]) -> dict[str, Any]:
        comp_id = str(component.get("id") or "")
        envelope = component.get("envelope")
        if isinstance(envelope, dict) and envelope.get("size_mm"):
            return resolve_component_envelope(component)

        if self._api.ui.viewport is not None:
            scene_obj = self._api.ui.viewport.get_object(comp_id)
            if scene_obj is not None:
                computed = scene_obj.get_envelope()
                if isinstance(computed, dict) and computed.get("size_mm"):
                    return computed
        return envelope if isinstance(envelope, dict) else {}

    @staticmethod
    def _load_vector(spins: dict[str, ExpressionPropertyCell], value: object) -> None:
        values = value if isinstance(value, dict) else {}
        for axis, spin in spins.items():
            spin.setText(str(_number(values.get(axis))))

    @staticmethod
    def _find_combo(table: QTableWidget, key: str) -> QComboBox | None:
        for row in range(table.rowCount()):
            item = table.item(row, 0)
            if item is None or str(item.data(Qt.ItemDataRole.UserRole) or "") != key:
                continue
            widget = table.cellWidget(row, 1)
            return widget if isinstance(widget, QComboBox) else None
        return None

    def _set_enabled(self, enabled: bool) -> None:
        self.definition_table.setEnabled(enabled)
        self.dimensions_table.setEnabled(enabled)
        self.offset_table.setEnabled(enabled)
        self.sections_table.setEnabled(enabled)


def _number(value: object) -> float:
    if isinstance(value, (int, float, str)):
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0
    return 0.0
