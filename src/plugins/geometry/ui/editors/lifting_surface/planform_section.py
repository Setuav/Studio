"""Whole-surface planform sizing and overall angles for the Lifting Surface Editor."""

from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout

from setuav_studio.ui.widget.table import ExpressionPropertyCell, set_field_from_cell

from ....fields.lifting_surface import (
    ANGLES,
    PLANFORM_DRIVERS,
    SWEEP_LOCATION,
    TWIST_LOCATION,
    planform_fields,
)
from .host import LiftingSurfaceEditorHost
from .planform_driver_table import DriverPlanformTable

# The angle rows: each angle, the sweep and twist followed by the chord they are taken at.
_ANGLE_FIELDS = (ANGLES[0], SWEEP_LOCATION, ANGLES[1], ANGLES[2], TWIST_LOCATION)


class PlanformSectionMixin(LiftingSurfaceEditorHost):
    """The whole surface's planform drivers and its overall sweep, dihedral and twist.

    The values are measured from the sections. A number typed into a driver or an angle
    changes the sections at once; a formula keeps changing them whenever it evaluates
    to a new value.
    """

    def _create_planform_section(self, parent_layout: QVBoxLayout | None = None) -> None:
        """Whole-surface planform drivers (3-driver checkbox system)."""
        layout = self._create_section("Planform", "ruler--alt", parent_layout=parent_layout)
        self.planform_table = DriverPlanformTable(
            active_drivers=[],
            on_driver_changed=self._on_planform_driver_changed,
            on_drivers_changed=lambda drivers: self._set_field(PLANFORM_DRIVERS.key, drivers),
            api=self._api,
        )
        layout.addWidget(self.planform_table)

    def _create_angles_section(self, parent_layout: QVBoxLayout | None = None) -> None:
        """Overall sweep, dihedral and twist with their reference chord locations."""
        layout = self._create_section("Angles", "rotate", parent_layout=parent_layout)
        self.angles_table = self._property_table([(f.key, f.label) for f in _ANGLE_FIELDS])
        layout.addWidget(self.angles_table)

    def _on_planform_driver_changed(
        self, key: str, value: float, formula: str | None, cell: ExpressionPropertyCell
    ) -> None:
        if not self._loading:
            set_field_from_cell(self._api, self._component, key, value, formula, cell=cell)

    def _refresh_planform_table(self) -> None:
        """Show the planform drivers and overall angles measured from the sections."""
        self._show_driver_table(
            self.planform_table,
            planform_fields(self._component),
            self._api.get_field(self._component, PLANFORM_DRIVERS.key),
        )
        self.bind_item_fields(self.angles_table, self._component, _ANGLE_FIELDS, self._api)
