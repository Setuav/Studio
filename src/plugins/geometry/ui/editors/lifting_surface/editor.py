"""Lifting Surface Editor widget for configuring wings, stabilizers and fins."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtGui import QCloseEvent, QHideEvent
from PySide6.QtWidgets import (
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from setuav_studio.api import ParameterField, StudioAPI, StudioEvents
from setuav_studio.model.symbol import build_component_symbol_map
from setuav_studio.operations import OperationError, Session
from setuav_studio.ui.widget.button import set_native_button
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.spinbox import (
    NoWheelComboBox,
)
from setuav_studio.ui.widget.table import PropertyTableMixin

from .general_section import GeneralSectionMixin
from .planform_driver_table import DriverPlanformTable
from .planform_section import PlanformSectionMixin
from .sections_section import SectionsSectionMixin


class LiftingSurfaceEditor(
    GeneralSectionMixin,
    PlanformSectionMixin,
    SectionsSectionMixin,
    PropertyTableMixin,
    QWidget,
):
    """Component property editor for org.setuav.core:lifting-surface."""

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

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(6, 6, 6, 8)
        self._content_layout.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(content)
        layout.addWidget(scroll)

        self._create_general_section()
        self._create_sections_selector()

        # Detail area: Whole Surface (row 0) vs selected Section (rows 1..N).
        self._whole_surface_container = QWidget()
        whole_layout = QVBoxLayout(self._whole_surface_container)
        whole_layout.setContentsMargins(0, 0, 0, 0)
        whole_layout.setSpacing(10)
        self._create_planform_section(parent_layout=whole_layout)
        self._create_angles_section(parent_layout=whole_layout)
        self._create_airfoil_shaping_section(parent_layout=whole_layout)
        self._content_layout.addWidget(self._whole_surface_container)

        self._section_container = QWidget()
        section_layout = QVBoxLayout(self._section_container)
        section_layout.setContentsMargins(0, 0, 0, 0)
        section_layout.setSpacing(10)
        self._create_section_detail(parent_layout=section_layout)
        self._section_container.setVisible(False)
        self._content_layout.addWidget(self._section_container)

        self._content_layout.addStretch()

        self._api.subscribe(StudioEvents.UNITS_CHANGED, self._on_units_changed)

        self._api.on_project_content_changed(self._on_project_content_changed)
        self.destroyed.connect(
            lambda _obj=None, a=self._api, fn=self._on_project_content_changed: (
                a.remove_project_content_listener(fn)
            )
        )

        self._load_component()

    def _on_project_content_changed(self, _project: object = None) -> None:
        if self._loading:
            return
        self._load_component(preserve_selection=True)

    def _on_units_changed(self, _payload: object = None) -> None:
        if not isValid(self.sections_table):
            return
        self._populate_sections()
        if self._section_index >= 0:
            self._load_section(self._section_index)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._api.set_section_selection(None)
        super().closeEvent(event)

    def hideEvent(self, event: QHideEvent) -> None:
        self._api.set_section_selection(None)
        super().hideEvent(event)

    # -------------------------------------------------------------------------
    # UI Sections Creation
    # -------------------------------------------------------------------------

    def _create_section(
        self,
        title: str,
        icon_name: str | None = None,
        *,
        parent_layout: QVBoxLayout | None = None,
    ) -> QVBoxLayout:
        section = QWidget()
        section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        header = SectionTitle(title)

        layout.addWidget(header)
        target = parent_layout if parent_layout is not None else self._content_layout
        target.addWidget(section)
        return layout

    @staticmethod
    def _action_button(
        icon_name: str,
        tooltip: str,
        callback: Callable[[], None],
    ) -> QToolButton:
        button = QToolButton()
        set_native_button(button, icon_name)
        button.setToolTip(tooltip)
        button.setFixedSize(24, 24)
        button.setAutoRaise(True)
        button.clicked.connect(callback)
        return button

    # -------------------------------------------------------------------------
    # Loading & Populating Data
    # -------------------------------------------------------------------------

    def _load_component(self, *, preserve_selection: bool = False) -> None:
        prev_sec = self._section_index if preserve_selection else -1
        self._loading = True

        # General (Name, Type, Symmetry)
        self._load_general()

        # Whole-surface planform & angles
        self._refresh_planform_table()

        # Airfoil Shaping
        self._load_airfoil_shaping()

        # Master selector (Whole Surface + Sections)
        sections = self._get_sections()
        if prev_sec < 0 or not sections:
            self._section_index = -1
            target_row = 0
        else:
            self._section_index = min(prev_sec, len(sections) - 1)
            target_row = self._section_index + 1
        self._populate_sections()

        self._loading = False

        self.sections_table.selectRow(target_row)
        self._show_detail_for_row(target_row)

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    def _geometry(self) -> dict[str, Any]:
        return self._component["parameters"]["geometry"]

    def _set_field(self, key: str, value: Any) -> None:
        """Set the field ``key``; the status bar says why when it is refused."""
        try:
            self._api.set_field(self._component, key, value)
        except ValueError as error:
            self._api.show_status(str(error), "error", 6000)
            self._load_component(preserve_selection=True)

    def _run_operation(self, operation_id: str, **inputs: Any) -> None:
        """Run the operation ``operation_id`` on the lifting surface; the status bar says
        why when it fails."""
        try:
            Session(self._api).run(operation_id, component=f"#{self._component['id']}", **inputs)
        except OperationError as error:
            self._api.show_status(str(error), "error", 6000)

    def _show_driver_table(
        self,
        table: DriverPlanformTable,
        fields: Sequence[ParameterField],
        drivers: list[str],
        prefix: str = "",
    ) -> None:
        """Show ``fields`` in a driver table, named there without ``prefix``, with the
        formulas of the drivers."""
        project = self._api.project
        symbols = build_component_symbol_map(project.data) if project is not None else None
        values: dict[str, float] = {}
        formulas: dict[str, str] = {}
        for field in fields:
            key = field.key.removeprefix(prefix)
            values[key] = self._api.get_field(self._component, field.key)
            formula = self._api.field_formula(self._component, field.key)
            if formula is not None and symbols is not None:
                formulas[key] = symbols.to_storage(formula)
        table.set_parameters(values, active_drivers=drivers, expressions=formulas)
