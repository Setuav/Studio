"""Whole-surface planform sizing and overall angles for the Lifting Surface Editor."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QVBoxLayout

from setuav_studio.ui.widget.section import add_section
from setuav_studio.ui.widget.table import ExpressionPropertyCell, set_field_from_cell

from ....components import LiftingSurface
from ....engine.lifting_surface_driver_solver import PLANFORM_PARAM_KEYS
from .host import LiftingSurfaceEditorHost
from .planform_driver_table import DriverPlanformTable

translate = QCoreApplication.translate

# The angle rows: each angle, the sweep and twist followed by the chord they are taken at.
_ANGLE_FIELDS = (
    LiftingSurface.sweep,
    LiftingSurface.sweep_location,
    LiftingSurface.dihedral,
    LiftingSurface.twist,
    LiftingSurface.twist_location,
)


class PlanformSectionMixin(LiftingSurfaceEditorHost):
    """The whole surface's planform drivers and its overall sweep, dihedral and twist.

    The values are measured from the sections. A number typed into a driver or an angle
    changes the sections at once; a formula keeps changing them whenever it evaluates
    to a new value.
    """

    def _create_planform_section(self, parent_layout: QVBoxLayout) -> None:
        """Whole-surface planform drivers (3-driver checkbox system)."""
        layout = add_section(parent_layout, translate("PlanformSectionMixin", "Planform"))
        self.planform_table = DriverPlanformTable(
            active_drivers=[],
            on_driver_changed=self._on_planform_driver_changed,
            on_drivers_changed=lambda drivers: self._set_field("planform_drivers", drivers),
            api=self._api,
        )
        layout.addWidget(self.planform_table)

    def _create_angles_section(self, parent_layout: QVBoxLayout) -> None:
        """Overall sweep, dihedral and twist with their reference chord locations."""
        layout = add_section(parent_layout, translate("PlanformSectionMixin", "Angles"))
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
            [
                field
                for field in self._api.component_fields(self._component)
                if field.key in PLANFORM_PARAM_KEYS
            ],
            self._api.get_field(self._component, "planform_drivers"),
        )
        self.bind_item_fields(self.angles_table, self._component, _ANGLE_FIELDS, self._api)
