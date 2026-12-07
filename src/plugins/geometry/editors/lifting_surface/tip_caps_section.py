"""End caps (simple tip treatment) handling for the Lifting Surface Editor."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidgetItem

from setuav_studio.api import ParameterField
from setuav_studio.model.expression import set_expression

from ...engine.lifting_surface_tips import (
    RAKED_TIP_DEFAULTS,
    TIP_CAP_DEFAULTS,
    new_tip_treatment,
    tip_treatment_type,
)
from .host import LiftingSurfaceEditorHost

_TIP_TYPE_OPTIONS = (
    ("flat", "Flat"),
    ("round", "Round"),
    ("sharp", "Sharp"),
    ("raked", "Raked"),
)

_TIP_TYPE_FIELD = ParameterField(
    key="tip_type",
    label="Type",
    field_type=str,
    default="flat",
    options=_TIP_TYPE_OPTIONS,
)

_TIP_CAP_FIELDS: tuple[ParameterField, ...] = (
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

_RAKED_TIP_FIELDS: tuple[ParameterField, ...] = (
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


class TipCapsSectionMixin(LiftingSurfaceEditorHost):
    """End caps / tip cap configuration handling (flat, round, sharp, raked)."""

    def _create_tip_caps_section(self) -> None:
        """End Caps configuration section."""
        layout = self._create_section("End Caps", "fa6s.shapes")

        self.tip_caps_table = self._property_table([("tip_type", "Type")])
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
                item = QTableWidgetItem("Type")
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
        try:
            tip_type = tip_treatment_type(geom)
        except ValueError as exc:
            self._api.show_status(f"Invalid tip cap: {exc}", "warning", 4000)
            return

        if tip_type in ("round", "sharp"):
            fields = (_TIP_TYPE_FIELD, *_TIP_CAP_FIELDS)
        elif tip_type == "raked":
            fields = (_TIP_TYPE_FIELD, *_RAKED_TIP_FIELDS)
        else:
            fields = (_TIP_TYPE_FIELD,)

        tip_data = geom.get("tip_treatment")
        target: dict[str, Any] = (
            {**tip_data, "tip_type": tip_type}
            if isinstance(tip_data, dict)
            else {"tip_type": tip_type}
        )

        was_loading = self._loading
        self._loading = True
        try:
            self.bind_parametric_properties(
                self.tip_caps_table,
                target,
                fields,
                on_changed=self._on_tip_cap_changed,
                api=self._api,
            )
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

    def _on_tip_cap_changed(self, key: str, value: Any, expression: str | None) -> None:
        if self._loading:
            return
        if key == "tip_type":
            self._on_tip_cap_type_changed(str(value))
            return
        geom = self._geometry()
        tip_treatment = geom["tip_treatment"]

        def change() -> None:
            tip_treatment[key] = float(value)
            set_expression(tip_treatment, key, expression)

        self._edit_component(f"Change tip cap {key}", change)
