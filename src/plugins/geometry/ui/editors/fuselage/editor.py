"""Component property editor for org.setuav.core:fuselage."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import (
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api import ParameterField, StudioAPI, StudioEvents
from setuav_studio.ui.widget.button import set_native_button
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.spinbox import NoWheelComboBox
from setuav_studio.ui.widget.table import PropertyTableMixin

from ....fields.fuselage import END_CONDITIONS
from ..section_rows import SectionRowsMixin
from .general_section import GeneralSectionMixin
from .segments_section import SEGMENTS, SegmentsSectionMixin


class FuselageEditor(
    GeneralSectionMixin,
    SegmentsSectionMixin,
    SectionRowsMixin,
    PropertyTableMixin,
    QWidget,
):
    """Component property editor for org.setuav.core:fuselage."""

    table_combo_cls = NoWheelComboBox
    table_scroll_policy_off = True
    table_max_visible_rows = None
    table_property_text_spinbox = True

    def __init__(self, api: StudioAPI, component: dict[str, Any]) -> None:
        super().__init__()
        self._api = api
        self._component = component
        self._segment_index = -1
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
        self._create_segments_section()
        self._create_section_rows()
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
        self._populate_sections()
        if self._section_index >= 0:
            self._load_section(self._section_index)

    def _create_section(self, title: str, icon_name: str | None = None) -> QVBoxLayout:
        section = QWidget()
        section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        layout.addWidget(SectionTitle(title))
        self._content_layout.addWidget(section)
        return layout

    @staticmethod
    def _action_button(icon_name: str, tooltip: str, callback: Callable[[], None]) -> QToolButton:
        button = QToolButton()
        set_native_button(button, icon_name)
        button.setToolTip(tooltip)
        button.setFixedSize(24, 24)
        button.setAutoRaise(True)
        button.clicked.connect(callback)
        return button

    def _load_component(self, *, preserve_selection: bool = False) -> None:
        segment = self._segment_index if preserve_selection else 0
        section = self._section_index if preserve_selection else 0
        self._loading = True
        try:
            self._set_property_value(
                self.general_table, "name", str(self._component.get("name") or "")
            )
            self._set_property_value(
                self.general_table, "type", str(self._component.get("type") or ""), editable=False
            )
        finally:
            self._loading = False
        self._show_segments(segment, section)

    # ------------------------------------------------------------------
    # Sections of the selected segment
    # ------------------------------------------------------------------

    def _sections_key(self) -> str | None:
        if 0 <= self._segment_index < len(self._segments()):
            return f"{SEGMENTS}.{self._segment_index}.sections"
        return None

    def _segment_number(self) -> int:
        return self._segment_index

    def _end_conditions(self, index: int, count: int) -> tuple[ParameterField, ...]:
        if count < 2 or index not in (0, count - 1):
            return ()
        condition, weight = END_CONDITIONS[0:2] if index == 0 else END_CONDITIONS[2:4]
        kept = self._api.get_cell(self._component, SEGMENTS, self._segment_index, condition.key)
        return (condition, weight) if kept == "point_tangent" else (condition,)

    def _bind_end_conditions(self, fields: tuple[ParameterField, ...]) -> None:
        self.bind_row_fields(
            self.section_properties_table,
            self._component,
            SEGMENTS,
            self._segment_index,
            fields,
            self._api,
        )
