"""Standalone single-segment section editor for org.setuav.core:pod."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from setuav_studio.api import ParameterField, StudioAPI, StudioEvents
from setuav_studio.ui.widget.button import set_native_button
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.spinbox import (
    NoWheelComboBox,
)
from setuav_studio.ui.widget.table import (
    PropertyTableMixin,
    rename_from_cell,
)

from ...fields.common import SYMMETRY
from ...fields.pod import END_CONDITIONS, LOFT_METHOD
from .section_rows import SectionRowsMixin

_POD_TYPE = "org.setuav.core:pod"

_SECTIONS = "sections"


class PodEditor(SectionRowsMixin, PropertyTableMixin, QWidget):
    """Standalone single-segment cross-section editor for ``org.setuav.core:pod``."""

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

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(6, 6, 6, 8)
        self._content_layout.setSpacing(10)

        self._create_general_section()
        self._create_body_section()
        self._create_section_rows()
        self._content_layout.addStretch(1)

        scroll.setWidget(content)
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.addWidget(scroll)

        self._api.subscribe(StudioEvents.UNITS_CHANGED, self._on_units_changed)

        self._api.on_project_content_changed(self._on_project_content_changed)
        self.destroyed.connect(
            lambda _obj=None, a=self._api, fn=self._on_project_content_changed: (
                a.remove_project_content_listener(fn)
            )
        )

        self.load_component(component)

    # ------------------------------------------------------------------
    # Lifecycle & Layout Helpers
    # ------------------------------------------------------------------

    def _on_project_content_changed(self, _project: object = None) -> None:
        if self._loading:
            return
        self.load_component(self._component, preserve_selection=True)

    def _on_units_changed(self, _payload: object = None) -> None:
        if not isValid(self.sections_table):
            return
        self._populate_sections()
        if self._section_index >= 0:
            self._load_section(self._section_index)

    def _create_section(self, title: str, icon_name: str | None = None) -> QVBoxLayout:
        section = QWidget()
        section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        header = SectionTitle(title)

        layout.addWidget(header)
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

    def _create_general_section(self) -> None:
        layout = self._create_section("General", "information")
        self.general_table = self._property_table(
            [
                ("name", "Name"),
                ("type", "Type"),
            ]
        )
        self.general_table.cellChanged.connect(self._on_general_edited)
        layout.addWidget(self.general_table)

    def _create_body_section(self) -> None:
        layout = self._create_section("Body", "geometry_add_pod")
        self.body_table = self._property_table([("symmetry", "Symmetry"), ("loft", "Loft")])
        layout.addWidget(self.body_table)

    # ------------------------------------------------------------------
    # Sections
    # ------------------------------------------------------------------

    def _sections_key(self) -> str:
        return _SECTIONS

    def _segment_number(self) -> int:
        return 0

    def _end_conditions(self, index: int, count: int) -> tuple[ParameterField, ...]:
        if count < 2 or index not in (0, count - 1):
            return ()
        condition, weight = END_CONDITIONS[0:2] if index == 0 else END_CONDITIONS[2:4]
        if self._api.get_field(self._component, condition.key) == "point_tangent":
            return (condition, weight)
        return (condition,)

    def _bind_end_conditions(self, fields: tuple[ParameterField, ...]) -> None:
        self.bind_item_fields(self.section_properties_table, self._component, fields, self._api)

    # ------------------------------------------------------------------
    # Loading & Editing
    # ------------------------------------------------------------------

    def load_component(
        self,
        component: dict[str, Any],
        *,
        preserve_selection: bool = False,
    ) -> None:
        self._component = component
        self._loading = True
        try:
            self._load_general()
        finally:
            self._loading = False
        self._show_sections(self._section_index if preserve_selection else 0)

    def _load_general(self) -> None:
        if not isValid(self.general_table):
            return
        name = str(self._component.get("name") or self._component.get("id") or "")
        ctype = str(self._component.get("type") or _POD_TYPE)
        self._set_property_value(self.general_table, "name", name, editable=True)
        self._set_property_value(self.general_table, "type", ctype, editable=False)
        self.bind_item_fields(self.body_table, self._component, (SYMMETRY, LOFT_METHOD), self._api)

    def _on_general_edited(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        key_item = self.general_table.item(row, 0)
        val_item = self.general_table.item(row, 1)
        if key_item is None or val_item is None:
            return
        if key_item.data(Qt.ItemDataRole.UserRole) != "name":
            return
        if not rename_from_cell(self._api, self._component, val_item.text()):
            self._load_general()
