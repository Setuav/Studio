"""Segments of the Fuselage Editor: a loft each, through its own sections."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QTableWidgetItem,
    QWidget,
)

from setuav_studio.ui.widget.button import action_button
from setuav_studio.ui.widget.section import add_section

from .host import FuselageEditorHost
from .scale_dialog import open_scale_fuselage_dialog

translate = QCoreApplication.translate

SEGMENTS = "segments"


class SegmentsSectionMixin(FuselageEditorHost):
    """The fuselage's segments: their tags and loft methods, and the row actions."""

    def _create_segments_section(self) -> None:
        layout = add_section(self._content_layout, translate("SegmentsSectionMixin", "Segments"))

        self.segments_table = self._table(
            [
                translate("SegmentsSectionMixin", "Tag"),
                translate("SegmentsSectionMixin", "Sections"),
                translate("SegmentsSectionMixin", "Method"),
            ]
        )
        self.segments_table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.SelectedClicked
        )
        self.segments_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self.segments_table.currentCellChanged.connect(self._on_segment_selected)
        self.segments_table.cellChanged.connect(self._update_segment_cell)
        layout.addWidget(self.segments_table)

        segment_actions = QHBoxLayout()
        segment_actions.setContentsMargins(0, 2, 0, 2)
        segment_actions.setSpacing(2)
        self.add_segment_button = action_button(
            "add", translate("SegmentsSectionMixin", "Add segment"), self._add_segment
        )
        self.duplicate_segment_button = action_button(
            "instance",
            translate("SegmentsSectionMixin", "Duplicate segment"),
            self._duplicate_segment,
        )
        self.move_segment_up_button = action_button(
            "arrow--up",
            translate("SegmentsSectionMixin", "Move segment up"),
            lambda: self._move_segment(-1),
        )
        self.move_segment_down_button = action_button(
            "arrow--down",
            translate("SegmentsSectionMixin", "Move segment down"),
            lambda: self._move_segment(1),
        )
        self.delete_segment_button = action_button(
            "remove", translate("SegmentsSectionMixin", "Delete segment"), self._delete_segment
        )
        self.scale_fuselage_button = action_button(
            "maximize", translate("SegmentsSectionMixin", "Scale fuselage…"), self._scale_fuselage
        )
        for button in (
            self.add_segment_button,
            self.duplicate_segment_button,
            self.move_segment_up_button,
            self.move_segment_down_button,
            self.delete_segment_button,
        ):
            segment_actions.addWidget(button)
        segment_actions.addStretch()
        segment_actions.addWidget(self.scale_fuselage_button)
        layout.addLayout(segment_actions)

    def _segments(self) -> list[dict[str, Any]]:
        return list(self._api.get_field(self._component, SEGMENTS))

    def _populate_segments(self) -> None:
        segments = self._segments()
        self.segments_table.setRowCount(len(segments))
        for row, segment in enumerate(segments):
            values = (
                str(self._api.get_field(self._component, f"{SEGMENTS}[{row}].tag")),
                str(len(segment.get("sections") or [])),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column != 0:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.segments_table.setItem(row, column, item)
            self._set_table_combo(
                self.segments_table,
                row,
                2,
                str(self._api.get_field(self._component, f"{SEGMENTS}[{row}].method")),
                [
                    ("smooth", translate("SegmentsSectionMixin", "Smooth")),
                    ("ruled", translate("SegmentsSectionMixin", "Ruled")),
                ],
                lambda value, index=row: self._set_segment(index, "method", value),
            )
        self._fit_table_height(self.segments_table, len(segments))

    def _show_segments(self, segment: int, section: int = 0) -> None:
        """List the segments; select segment ``segment`` and its section ``section``,
        the nearest ones there are."""
        self._loading = True
        try:
            self._populate_segments()
            count = self.segments_table.rowCount()
            self._segment_index = min(max(segment, 0), count - 1) if count else -1
            if self._segment_index >= 0:
                self.segments_table.selectRow(self._segment_index)
        finally:
            self._loading = False
        self._show_sections(section)
        self._update_segment_actions()

    def _on_segment_selected(self, row: int, _column: int, *_previous: int) -> None:
        if self._loading or row < 0:
            return
        self._segment_index = row
        self._show_sections(0)
        self._update_segment_actions()
        self._publish_section_selection()

    def _update_segment_cell(self, row: int, column: int) -> None:
        if self._loading or column != 0:
            return
        item = self.segments_table.item(row, column)
        if item is not None:
            self._set_segment(row, "tag", item.text().strip())

    def _set_segment(self, index: int, column: str, value: str) -> None:
        if self._loading:
            return
        try:
            self._api.set_field(self._component, f"{SEGMENTS}[{index}].{column}", value)
        except (KeyError, ValueError) as exc:
            self._api.show_status(str(exc.args[0] if exc.args else exc), "error")
            self._show_segments(self._segment_index, self._section_index)

    def _edit_segments(self, edit: Callable[[], int]) -> None:
        """Make one row edit of the segments; select the segment it gives."""
        try:
            selected = edit()
        except ValueError as exc:
            self._api.show_status(str(exc), "error")
            return
        self._show_segments(selected)
        self._publish_section_selection()

    def _add_segment(self) -> None:
        count = len(self._segments())
        at = self._segment_index + 1 if 0 <= self._segment_index < count else count
        self._edit_segments(lambda: self._api.add_row(self._component, SEGMENTS, at))

    def _duplicate_segment(self) -> None:
        index = self._segment_index
        self._edit_segments(lambda: self._api.duplicate_row(self._component, SEGMENTS, index))

    def _move_segment(self, offset: int) -> None:
        source = self._segment_index

        def move() -> int:
            self._api.move_row(self._component, SEGMENTS, source, source + offset)
            return source + offset

        self._edit_segments(move)

    def _delete_segment(self) -> None:
        index = self._segment_index

        def remove() -> int:
            self._api.remove_row(self._component, SEGMENTS, index)
            return index

        self._edit_segments(remove)

    def _scale_fuselage(self) -> None:
        parent = self if isinstance(self, QWidget) else None
        open_scale_fuselage_dialog(self._api, self._component, parent=parent)

    def _update_segment_actions(self) -> None:
        count = len(self._segments())
        index = self._segment_index
        has_segment = 0 <= index < count
        self.add_segment_button.setEnabled(True)
        self.duplicate_segment_button.setEnabled(has_segment)
        self.move_segment_up_button.setEnabled(has_segment and index > 0)
        self.move_segment_down_button.setEnabled(has_segment and index < count - 1)
        self.delete_segment_button.setEnabled(has_segment and count > 1)
        self.scale_fuselage_button.setEnabled(count > 0)
