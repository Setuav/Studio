"""Wing-fuselage intersection fillet handling for the Lifting Surface Editor."""

from __future__ import annotations

from typing import NamedTuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidgetItem

from setuav_studio.model.expression import set_expression
from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input

from .host import LiftingSurfaceEditorHost


class _FilletSpinField(NamedTuple):
    key: str
    label: str
    min_val: float
    max_val: float
    step: float
    decimals: int
    suffix: str


_FILLET_FIELDS = (
    _FilletSpinField("upper_radius", "Upper Radius", 0.0, 1e4, 1.0, 1, "mm"),
    _FilletSpinField("lower_radius", "Lower Radius", 0.0, 1e4, 1.0, 1, "mm"),
)

_FILLET_SPIN_FIELDS = {field.key: field for field in _FILLET_FIELDS}


class RootFilletSectionMixin(LiftingSurfaceEditorHost):
    """Wing-fuselage intersection fillet configuration section (0 mm = disabled)."""

    def _create_root_fillet_section(self) -> None:
        """Fuselage intersection fillet configuration section."""
        layout = self._create_section("Fuselage Fillet", "geometry_add_root_fairing")

        self.root_fillet_table = self._property_table(
            [(field.key, field.label) for field in _FILLET_FIELDS]
        )
        layout.addWidget(self.root_fillet_table)

    def _load_root_fillet(self) -> None:
        geom = self._geometry()
        raw = geom.get("root_fillet")
        fillet = raw if isinstance(raw, dict) else None

        was_loading = self._loading
        self._loading = True
        try:
            self.root_fillet_table.setRowCount(len(_FILLET_FIELDS))
            for r, field in enumerate(_FILLET_FIELDS):
                item = QTableWidgetItem(field.label)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setData(Qt.ItemDataRole.UserRole, field.key)
                self.root_fillet_table.setItem(r, 0, item)

                val = float(fillet.get(field.key, 0.0)) if fillet is not None else 0.0
                self._set_property_spinbox(
                    self.root_fillet_table,
                    field.key,
                    val,
                    min_val=field.min_val,
                    max_val=field.max_val,
                    step=field.step,
                    decimals=field.decimals,
                    suffix=field.suffix,
                    target_data=fillet,
                    raw_callback=True,
                    api=self._api,
                    on_changed=lambda text, key=field.key: self._on_root_fillet_spinbox_changed(
                        key, text
                    ),
                )

            self._fit_table_height(self.root_fillet_table, len(_FILLET_FIELDS))
        finally:
            self._loading = was_loading

    def _refresh_root_fillet_units(self) -> None:
        self._load_root_fillet()

    def _on_root_fillet_spinbox_changed(self, key: str, text: object) -> None:
        if self._loading:
            return
        field = _FILLET_SPIN_FIELDS[key]
        parsed = evaluate_table_cell_input(
            text,
            self._api,
            cell=self._property_cell(self.root_fillet_table, key),
            label=field.label,
            min_val=field.min_val,
            max_val=field.max_val,
        )
        if parsed is None:
            return
        value, expression = parsed
        geom = self._geometry()

        def change() -> None:
            raw = geom.get("root_fillet")
            fillet = raw if isinstance(raw, dict) else {"upper_radius": 0.0, "lower_radius": 0.0}
            fillet[key] = value
            set_expression(fillet, key, expression)
            has_exprs = isinstance(fillet.get("_expressions"), dict) and bool(
                fillet["_expressions"]
            )
            if (
                float(fillet.get("upper_radius", 0.0)) <= 1e-6
                and float(fillet.get("lower_radius", 0.0)) <= 1e-6
                and not has_exprs
            ):
                geom.pop("root_fillet", None)
            else:
                geom["root_fillet"] = fillet

        self._edit_component(f"Change fuselage fillet {key}", change)
