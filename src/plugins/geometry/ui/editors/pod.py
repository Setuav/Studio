"""Standalone single-segment section editor for org.setuav.core:pod."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from setuav_studio.api import ParameterField, StudioAPI, StudioEvents
from setuav_studio.model.symbol import build_component_symbol_map
from setuav_studio.ui.style.theme import table_header_height, table_row_height
from setuav_studio.ui.widget.button import set_native_button
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.spinbox import (
    NoWheelComboBox,
    evaluate_table_cell_input,
    set_table_spinbox,
)
from setuav_studio.ui.widget.table import (
    ExpressionPropertyCell,
    PropertyTableMixin,
    rename_from_cell,
    set_cell_from_cell,
)

from ...fields.common import SYMMETRY
from ...fields.pod import END_CONDITIONS, LOFT_METHOD
from ...fields.sections import FILLET, POSITION, ROTATION, profile_columns
from .fuselage.profile_editor import section_list_headers, section_list_item, section_list_row

_POD_TYPE = "org.setuav.core:pod"

_SECTIONS = "sections"


class PodEditor(PropertyTableMixin, QWidget):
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
        self._create_sections_section()
        self._create_section_transform_section()
        self._create_section_properties_section()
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

    def _create_sections_section(self) -> None:
        layout = self._create_section("Sections", "draw")

        self.sections_table = self._table(section_list_headers())
        self.sections_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.sections_table.currentCellChanged.connect(self._on_section_selected)
        layout.addWidget(self.sections_table)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 2, 0, 2)
        actions.setSpacing(2)
        self.add_section_button = self._action_button("add", "Add section", self._add_section)
        self.duplicate_section_button = self._action_button(
            "instance", "Duplicate section", self._duplicate_section
        )
        self.move_section_up_button = self._action_button(
            "arrow--up", "Move section up", lambda: self._move_section(-1)
        )
        self.move_section_down_button = self._action_button(
            "arrow--down", "Move section down", lambda: self._move_section(1)
        )
        self.delete_section_button = self._action_button(
            "remove", "Delete section", self._delete_section
        )
        for btn in (
            self.add_section_button,
            self.duplicate_section_button,
            self.move_section_up_button,
            self.move_section_down_button,
            self.delete_section_button,
        ):
            actions.addWidget(btn)
        actions.addStretch()
        layout.addLayout(actions)

    def _create_section_transform_section(self) -> None:
        layout = self._create_section("Section Transform", "move")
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
        self.transform_table.verticalHeader().setMinimumWidth(82)
        self.transform_table.setAlternatingRowColors(True)
        self.transform_table.setFixedHeight(table_header_height() + 2 * table_row_height() + 2)
        layout.addWidget(self.transform_table)

    def _create_section_properties_section(self) -> None:
        layout = self._create_section("Section Properties", "settings--adjust")
        self.section_properties_table = self._property_table([])
        layout.addWidget(self.section_properties_table)

    # ------------------------------------------------------------------
    # Data Accessors
    # ------------------------------------------------------------------

    def _sections(self) -> list[dict[str, Any]]:
        return list(self._api.get_field(self._component, _SECTIONS))

    def _stored(self, formula: str | None) -> str | None:
        """``formula`` as a cell keeps it, with component ids."""
        if formula is None or self._api.project is None:
            return formula
        return build_component_symbol_map(self._api.project.data).to_storage(formula)

    # ------------------------------------------------------------------
    # Loading & Refreshing
    # ------------------------------------------------------------------

    def load_component(
        self,
        component: dict[str, Any],
        *,
        preserve_selection: bool = False,
    ) -> None:
        prev_idx = self._section_index if preserve_selection else 0
        self._component = component
        self._loading = True
        try:
            self._load_general()
            self._populate_sections()
            secs = self._sections()
            target_idx = min(max(prev_idx, 0), len(secs) - 1) if secs else -1
            if target_idx >= 0:
                self.sections_table.selectRow(target_idx)
        finally:
            self._loading = False

        if target_idx >= 0:
            self._load_section(target_idx)
        else:
            self._section_index = -1
        self._update_section_actions()

    def _load_general(self) -> None:
        if not isValid(self.general_table):
            return
        name = str(self._component.get("name") or self._component.get("id") or "")
        ctype = str(self._component.get("type") or _POD_TYPE)
        self._set_property_value(self.general_table, "name", name, editable=True)
        self._set_property_value(self.general_table, "type", ctype, editable=False)
        self.bind_item_fields(self.body_table, self._component, (SYMMETRY, LOFT_METHOD), self._api)

    def _populate_sections(self) -> None:
        sections = self._sections()
        self.sections_table.setHorizontalHeaderLabels(section_list_headers())
        self.sections_table.setRowCount(len(sections))
        for row, sec in enumerate(sections):
            for col, text in enumerate(section_list_row(row, sec)):
                self.sections_table.setItem(row, col, section_list_item(col, text))
        self._fit_table_height(self.sections_table, len(sections))

    def _load_section(self, index: int) -> None:
        sections = self._sections()
        if not 0 <= index < len(sections):
            self._section_index = -1
            return

        self._loading = True
        try:
            self._section_index = index
            self._load_section_transform(index)
            self._load_section_properties(index, sections)
        finally:
            self._loading = False

    def _load_section_transform(self, index: int) -> None:
        for row, columns in enumerate((POSITION, ROTATION)):
            for col, column in enumerate(columns):
                formula = self._stored(
                    self._api.cell_formula(self._component, _SECTIONS, index, column.key)
                )
                value = self._api.get_cell(self._component, _SECTIONS, index, column.key)
                set_table_spinbox(
                    self.transform_table,
                    row,
                    col,
                    formula if formula is not None else value,
                    step=column.step if column.step is not None else 1.0,
                    decimals=column.decimals,
                    quantity=column.quantity,
                    suffix="°" if column.quantity == "angle" else "mm",
                    raw_callback=True,
                    api=self._api,
                    label=f"Section {column.label}",
                    on_changed=lambda raw, c=column, r=row, k=col: self._on_transform_changed(
                        c, r, k, raw
                    ),
                )

    def _end_conditions(self, index: int, count: int) -> tuple[ParameterField, ...]:
        """The condition of the loft's end at section ``index``, and its weight."""
        if count < 2 or index not in (0, count - 1):
            return ()
        condition, weight = END_CONDITIONS[0:2] if index == 0 else END_CONDITIONS[2:4]
        if self._api.get_field(self._component, condition.key) == "point_tangent":
            return (condition, weight)
        return (condition,)

    def _load_section_properties(self, index: int, sections: list[dict[str, Any]]) -> None:
        columns = profile_columns(sections[index])
        is_end = len(sections) >= 2 and index in (0, len(sections) - 1)
        is_point = sections[index]["profile"].get("type") == "point"
        row_fields = (*columns, FILLET) if is_end and not is_point else columns
        end_fields = self._end_conditions(index, len(sections)) if is_point else ()
        self._configure_property_table(
            self.section_properties_table, [(f.key, f.label) for f in (*row_fields, *end_fields)]
        )
        self.bind_row_fields(
            self.section_properties_table,
            self._component,
            _SECTIONS,
            index,
            row_fields,
            self._api,
        )
        if end_fields:
            self.bind_item_fields(
                self.section_properties_table, self._component, end_fields, self._api
            )

    def _update_section_actions(self) -> None:
        secs = self._sections()
        idx = self._section_index
        has = 0 <= idx < len(secs)
        self.add_section_button.setEnabled(True)
        self.duplicate_section_button.setEnabled(has)
        self.move_section_up_button.setEnabled(has and idx > 0)
        self.move_section_down_button.setEnabled(has and idx < len(secs) - 1)
        self.delete_section_button.setEnabled(has and len(secs) > 2)

    def _publish_section_selection(self) -> None:
        comp_id = self._component.get("id")
        if isinstance(comp_id, str) and self._section_index >= 0:
            self._api.set_section_selection((comp_id, 0, self._section_index))
        else:
            self._api.set_section_selection(None)

    # ------------------------------------------------------------------
    # Edit Handlers
    # ------------------------------------------------------------------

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

    def _on_section_selected(self, row: int, _col: int, *_prev: int) -> None:
        if self._loading:
            return
        if row >= 0:
            self._load_section(row)
        else:
            self._section_index = -1
        self._update_section_actions()
        self._publish_section_selection()

    def _edit_rows(self, edit: Callable[[], int]) -> None:
        """Make one row edit of the sections; select the section it gives."""
        try:
            selected = edit()
        except ValueError as exc:
            self._api.show_status(str(exc), "error")
            return
        # The editor has reloaded with the project's content; select the section.
        self._select_section(selected)

    def _select_section(self, index: int) -> None:
        self._loading = True
        try:
            self.sections_table.selectRow(index)
        finally:
            self._loading = False
        self._load_section(index)
        self._update_section_actions()
        self._publish_section_selection()

    def _add_section(self) -> None:
        count = len(self._sections())
        at = self._section_index + 1 if 0 <= self._section_index < count else count
        self._edit_rows(lambda: self._api.add_row(self._component, _SECTIONS, at))

    def _duplicate_section(self) -> None:
        idx = self._section_index
        self._edit_rows(lambda: self._api.duplicate_row(self._component, _SECTIONS, idx))

    def _move_section(self, delta: int) -> None:
        src = self._section_index
        dst = src + delta

        def move() -> int:
            self._api.move_row(self._component, _SECTIONS, src, dst)
            return dst

        self._edit_rows(move)

    def _delete_section(self) -> None:
        idx = self._section_index

        def remove() -> int:
            self._api.remove_row(self._component, _SECTIONS, idx)
            return min(idx, len(self._sections()) - 1)

        self._edit_rows(remove)

    def _on_transform_changed(self, column: ParameterField, row: int, col: int, raw: Any) -> None:
        if self._loading or self._section_index < 0:
            return
        widget = self.transform_table.cellWidget(row, col)
        cell = widget if isinstance(widget, ExpressionPropertyCell) else None
        parsed = evaluate_table_cell_input(
            raw, self._api, cell=cell, label=f"Section {column.label}"
        )
        if parsed is None:
            return
        value, formula = parsed
        set_cell_from_cell(
            self._api,
            self._component,
            _SECTIONS,
            self._section_index,
            column.key,
            value,
            formula,
            cell=cell,
        )
