"""The sections of a pod or a fuselage segment in an editor: a list of sections with
row actions, the selected one's transform and its properties. Every edit goes
through the row API and ``set_field``; the rule is the sections table's
(``components/sections.py``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QTableWidget,
    QVBoxLayout,
)

from plugins.geometry.ui.description import PLUGIN_ID
from setuav_studio.api import ParameterField
from setuav_studio.ui.language import shown
from setuav_studio.ui.style.theme import table_header_height, table_row_height
from setuav_studio.ui.widget.button import action_button
from setuav_studio.ui.widget.section import add_section
from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input, set_table_spinbox
from setuav_studio.ui.widget.table import (
    ExpressionPropertyCell,
    PropertyTableMixin,
    set_field_from_cell,
)

from ...components.sections import FILLET, POSITION, ROTATION, profile_columns
from .fuselage.profile_editor import section_list_headers, section_list_item, section_list_row

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

    _Base = PropertyTableMixin
else:
    _Base = object

translate = QCoreApplication.translate


class SectionRowsMixin(_Base):
    """The section list, transform and properties of an editor; the editor gives the
    members below."""

    _api: StudioAPI
    _component: dict[str, Any]
    _content_layout: QVBoxLayout
    _loading: bool
    _section_index: int

    def _sections_key(self) -> str | None:
        """The key of the sections table the editor shows; None when it shows none."""
        raise NotImplementedError

    def _segment_number(self) -> int:
        """The segment the sections are of, for the section selection."""
        raise NotImplementedError

    def _end_conditions(self, index: int, count: int) -> tuple[ParameterField, ...]:
        """The fields of the loft's end at section ``index`` of ``count``, when a point."""
        raise NotImplementedError

    def _bind_end_conditions(self, fields: tuple[ParameterField, ...]) -> None:
        """Show ``fields`` of ``_end_conditions`` in the properties table."""
        raise NotImplementedError

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _create_section_rows(self) -> None:
        layout = add_section(self._content_layout, translate("SectionRowsMixin", "Sections"))
        self.sections_table = self._table(section_list_headers())
        self.sections_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.sections_table.currentCellChanged.connect(self._on_section_selected)
        layout.addWidget(self.sections_table)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 2, 0, 2)
        actions.setSpacing(2)
        self.add_section_button = action_button(
            "add", translate("SectionRowsMixin", "Add section"), self._add_section
        )
        self.duplicate_section_button = action_button(
            "instance", translate("SectionRowsMixin", "Duplicate section"), self._duplicate_section
        )
        self.move_section_up_button = action_button(
            "arrow--up",
            translate("SectionRowsMixin", "Move section up"),
            lambda: self._move_section(-1),
        )
        self.move_section_down_button = action_button(
            "arrow--down",
            translate("SectionRowsMixin", "Move section down"),
            lambda: self._move_section(1),
        )
        self.delete_section_button = action_button(
            "remove", translate("SectionRowsMixin", "Delete section"), self._delete_section
        )
        for button in (
            self.add_section_button,
            self.duplicate_section_button,
            self.move_section_up_button,
            self.move_section_down_button,
            self.delete_section_button,
        ):
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)

        transform_layout = add_section(
            self._content_layout, translate("SectionRowsMixin", "Section Transform")
        )
        self.transform_table = QTableWidget(2, 3)
        self.transform_table.setHorizontalHeaderLabels(
            [
                translate("SectionRowsMixin", "X"),
                translate("SectionRowsMixin", "Y"),
                translate("SectionRowsMixin", "Z"),
            ]
        )
        self.transform_table.setVerticalHeaderLabels(
            [translate("SectionRowsMixin", "Position"), translate("SectionRowsMixin", "Rotation")]
        )
        self.transform_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.transform_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.transform_table.setTabKeyNavigation(False)
        self.transform_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.transform_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.transform_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.transform_table.horizontalHeader().setFixedHeight(table_header_height())
        self.transform_table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.transform_table.verticalHeader().setDefaultSectionSize(table_row_height())
        self.transform_table.verticalHeader().setMinimumWidth(82)
        self.transform_table.setAlternatingRowColors(True)
        self.transform_table.setFixedHeight(table_header_height() + 2 * table_row_height() + 2)
        transform_layout.addWidget(self.transform_table)

        properties_layout = add_section(
            self._content_layout, translate("SectionRowsMixin", "Section Properties")
        )
        self.section_properties_table = self._property_table([])
        properties_layout.addWidget(self.section_properties_table)

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def _sections(self) -> list[dict[str, Any]]:
        key = self._sections_key()
        if key is None:
            return []
        return list(self._api.get_field(self._component, key))

    def _populate_sections(self) -> None:
        sections = self._sections()
        self.sections_table.setHorizontalHeaderLabels(section_list_headers())
        self.sections_table.setRowCount(len(sections))
        for row, section in enumerate(sections):
            for col, text in enumerate(section_list_row(row, section)):
                self.sections_table.setItem(row, col, section_list_item(col, text))
        self._fit_table_height(self.sections_table, len(sections))

    def _show_sections(self, selected: int) -> None:
        """List the sections and select section ``selected``, the nearest one there is."""
        self._loading = True
        try:
            self._populate_sections()
            count = self.sections_table.rowCount()
            index = min(max(selected, 0), count - 1) if count else -1
            if index >= 0:
                self.sections_table.selectRow(index)
        finally:
            self._loading = False
        if index >= 0:
            self._load_section(index)
        else:
            self._section_index = -1
        self._update_section_actions()

    def _load_section(self, index: int) -> None:
        sections = self._sections()
        key = self._sections_key()
        if key is None or not 0 <= index < len(sections):
            self._section_index = -1
            return
        was_loading = self._loading
        self._loading = True
        try:
            self._section_index = index
            self._load_section_transform(key, index)
            self._load_section_properties(key, index, sections)
        finally:
            self._loading = was_loading

    def _load_section_transform(self, key: str, index: int) -> None:
        for row, columns in enumerate((POSITION, ROTATION)):
            for col, column in enumerate(columns):
                cell = f"{key}[{index}].{column.key}"
                formula = self._api.field_formula(self._component, cell)
                value = self._api.get_field(self._component, cell)
                set_table_spinbox(
                    self.transform_table,
                    row,
                    col,
                    formula if formula is not None else value,
                    step=column.step if column.step is not None else 1.0,
                    decimals=column.decimals,
                    quantity=column.quantity,
                    suffix="°" if column.quantity == "angle" else "mm",
                    property_key=cell,
                    raw_callback=True,
                    api=self._api,
                    label=translate("SectionRowsMixin", "Section {label}").format(
                        label=shown(column.label, PLUGIN_ID)
                    ),
                    on_changed=lambda raw, c=column, r=row, k=col: self._on_transform_changed(
                        c, r, k, raw
                    ),
                )

    def _load_section_properties(
        self, key: str, index: int, sections: list[dict[str, Any]]
    ) -> None:
        columns = profile_columns(sections[index])
        is_end = len(sections) >= 2 and index in (0, len(sections) - 1)
        is_point = sections[index]["profile"].get("type") == "point"
        row_fields = (*columns, FILLET) if is_end and not is_point else columns
        end_fields = self._end_conditions(index, len(sections)) if is_point else ()
        self._show_rows(self.section_properties_table, (*row_fields, *end_fields))
        self.bind_item_fields(
            self.section_properties_table,
            self._component,
            row_fields,
            self._api,
            prefix=f"{key}[{index}].",
        )
        if end_fields:
            self._bind_end_conditions(end_fields)

    def _update_section_actions(self) -> None:
        count = len(self._sections())
        index = self._section_index
        has = 0 <= index < count
        self.add_section_button.setEnabled(self._sections_key() is not None)
        self.duplicate_section_button.setEnabled(has)
        self.move_section_up_button.setEnabled(has and index > 0)
        self.move_section_down_button.setEnabled(has and index < count - 1)
        self.delete_section_button.setEnabled(has and count > 2)

    def _publish_section_selection(self) -> None:
        component_id = self._component.get("id")
        if isinstance(component_id, str) and self._section_index >= 0:
            self._api.set_section_selection(
                (component_id, self._segment_number(), self._section_index)
            )
        else:
            self._api.set_section_selection(None)

    # ------------------------------------------------------------------
    # Edits
    # ------------------------------------------------------------------

    def _on_section_selected(self, row: int, _col: int, *_prev: int) -> None:
        if self._loading:
            return
        if row >= 0:
            self._load_section(row)
        else:
            self._section_index = -1
        self._update_section_actions()
        self._publish_section_selection()

    def _edit_sections(self, edit: Callable[[str], int]) -> None:
        """Make one row edit of the sections; select the section it gives."""
        key = self._sections_key()
        if key is None:
            return
        try:
            selected = edit(key)
        except ValueError as exc:
            self._api.show_status(str(exc), "error")
            return
        self._show_sections(selected)
        self._publish_section_selection()

    def _add_section(self) -> None:
        count = len(self._sections())
        at = self._section_index + 1 if 0 <= self._section_index < count else count
        self._edit_sections(lambda key: self._api.add_row(self._component, key, at))

    def _duplicate_section(self) -> None:
        index = self._section_index
        self._edit_sections(lambda key: self._api.duplicate_row(self._component, key, index))

    def _move_section(self, delta: int) -> None:
        source = self._section_index

        def move(key: str) -> int:
            self._api.move_row(self._component, key, source, source + delta)
            return source + delta

        self._edit_sections(move)

    def _delete_section(self) -> None:
        index = self._section_index

        def remove(key: str) -> int:
            self._api.remove_row(self._component, key, index)
            return index

        self._edit_sections(remove)

    def _on_transform_changed(self, column: ParameterField, row: int, col: int, raw: Any) -> None:
        key = self._sections_key()
        if self._loading or key is None or self._section_index < 0:
            return
        widget = self.transform_table.cellWidget(row, col)
        cell = widget if isinstance(widget, ExpressionPropertyCell) else None
        parsed = evaluate_table_cell_input(
            raw,
            self._api,
            cell=cell,
            label=translate("SectionRowsMixin", "Section {label}").format(
                label=shown(column.label, PLUGIN_ID)
            ),
        )
        if parsed is None:
            return
        value, formula = parsed
        set_field_from_cell(
            self._api,
            self._component,
            f"{key}[{self._section_index}].{column.key}",
            value,
            formula,
            cell,
        )
