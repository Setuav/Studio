"""End caps (simple tip treatment) handling for the Lifting Surface Editor."""

from __future__ import annotations

from dataclasses import asdict
from typing import NamedTuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidgetItem

from setuav_studio.model.expression import set_expression
from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input

from ...engine.lifting_surface_tips import (
    new_tip_treatment,
    raked_tip_parameters,
    tip_cap_parameters,
    tip_treatment_type,
)
from .host import LiftingSurfaceEditorHost


class _SpinField(NamedTuple):
    key: str
    label: str
    min_val: float
    max_val: float
    step: float
    decimals: int
    suffix: str


_TIP_CAP_FIELDS = (
    _SpinField("length", "Tip Length", 0.0, 1e6, 2.0, 1, "mm"),
    _SpinField("offset_x", "Tip Sweep Offset", -1e6, 1e6, 2.0, 1, "mm"),
)

_RAKED_TIP_FIELDS = (
    _SpinField("length", "Tip Length", 0.0, 1e6, 2.0, 1, "mm"),
    _SpinField("tip_chord_ratio", "Tip Chord Ratio", 0.05, 1.0, 0.05, 2, ""),
    _SpinField("le_curvature", "LE Curvature", 0.0, 1.0, 0.05, 2, ""),
)

_TIP_TYPE_OPTIONS = [
    ("flat", "Flat"),
    ("round", "Round (Dome)"),
    ("sharp", "Sharp (Bevel)"),
    ("raked", "Raked (Curved LE)"),
]

_SPIN_FIELDS = {field.key: field for field in (*_TIP_CAP_FIELDS, *_RAKED_TIP_FIELDS)}


class TipCapsSectionMixin(LiftingSurfaceEditorHost):
    """End caps / tip cap configuration handling (flat, round, sharp)."""

    def _create_tip_caps_section(self) -> None:
        """End Caps configuration section."""
        layout = self._create_section("End Caps", "fa6s.shapes")

        self.tip_caps_table = self._property_table([("tip_type", "Tip Cap Type")])
        self.tip_caps_table.cellChanged.connect(self._on_tip_cap_cell_edited)
        layout.addWidget(self.tip_caps_table)

    def _load_tip_caps(self) -> None:
        attached_winglet = self._attached_winglet()
        if attached_winglet is not None:
            winglet_name = str(
                attached_winglet.get("name") or attached_winglet.get("id") or "Winglet"
            )
            was_loading = self._loading
            self._loading = True
            try:
                self.tip_caps_table.setRowCount(1)
                item = QTableWidgetItem("Tip Cap Type")
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setData(Qt.ItemDataRole.UserRole, "tip_type")
                self.tip_caps_table.setItem(0, 0, item)
                self.tip_caps_table.removeCellWidget(0, 1)
                self._set_property_value(
                    self.tip_caps_table,
                    "tip_type",
                    f"Controlled by {winglet_name}",
                    editable=False,
                )
                self._fit_table_height(self.tip_caps_table, 1)
            finally:
                self._loading = was_loading
            return

        geom = self._geometry()
        tip_type = tip_treatment_type(geom)

        values: dict[str, float] = {}
        spin_fields: tuple[_SpinField, ...] = ()
        if tip_type in ("round", "sharp"):
            values = asdict(tip_cap_parameters(geom))
            spin_fields = _TIP_CAP_FIELDS
        elif tip_type == "raked":
            values = asdict(raked_tip_parameters(geom))
            spin_fields = _RAKED_TIP_FIELDS

        definitions = [("tip_type", "Tip Cap Type")]
        for field in spin_fields:
            definitions.append((field.key, field.label))

        was_loading = self._loading
        self._loading = True
        try:
            self.tip_caps_table.setRowCount(len(definitions))
            for r, (key, label) in enumerate(definitions):
                item = QTableWidgetItem(label)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setData(Qt.ItemDataRole.UserRole, key)
                self.tip_caps_table.setItem(r, 0, item)

            self._set_property_combo(
                self.tip_caps_table,
                "tip_type",
                tip_type,
                _TIP_TYPE_OPTIONS,
                self._on_tip_cap_type_changed,
            )

            for field in spin_fields:
                self._set_property_spinbox(
                    self.tip_caps_table,
                    field.key,
                    values[field.key],
                    min_val=field.min_val,
                    max_val=field.max_val,
                    step=field.step,
                    decimals=field.decimals,
                    quantity="length" if field.suffix == "mm" else None,
                    suffix=field.suffix,
                    target_data=geom.get("tip_treatment"),
                    raw_callback=True,
                    api=self._api,
                    on_changed=lambda text, key=field.key: self._on_tip_cap_spinbox_changed(
                        key, text
                    ),
                )

            self._fit_table_height(self.tip_caps_table, len(definitions))
        finally:
            self._loading = was_loading

    def _refresh_tip_caps_units(self) -> None:
        self._load_tip_caps()

    def _on_tip_cap_type_changed(self, new_type: str) -> None:
        if self._loading:
            return
        geom = self._geometry()
        current = geom.get("tip_treatment")

        def change() -> None:
            geom["tip_treatment"] = new_tip_treatment(new_type, current)

        self._edit_component(f"Set tip cap to {new_type}", change)
        self._load_tip_caps()

    def _on_tip_cap_spinbox_changed(self, key: str, text: object) -> None:
        if self._loading:
            return
        field = _SPIN_FIELDS[key]
        parsed = evaluate_table_cell_input(
            text,
            self._api,
            cell=self._property_cell(self.tip_caps_table, key),
            label=field.label,
            min_val=field.min_val,
            max_val=field.max_val,
        )
        if parsed is None:
            return
        value, expression = parsed
        geom = self._geometry()
        tip_treatment = geom["tip_treatment"]

        def change() -> None:
            tip_treatment[key] = value
            set_expression(tip_treatment, key, expression)

        self._edit_component(f"Change tip cap {key}", change)

    def _on_tip_cap_cell_edited(self, row: int, column: int) -> None:
        pass
