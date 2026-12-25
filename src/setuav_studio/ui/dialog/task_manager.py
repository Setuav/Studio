"""Task manager dialog for SetUAV Studio."""

from __future__ import annotations

import datetime
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.task.types import TaskPriority
from setuav_studio.ui.language import QT_TRANSLATE_NOOP, shown
from setuav_studio.ui.style.carbon import PADDING
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.style.theme import status_color
from setuav_studio.ui.widget.button import set_native_button
from setuav_studio.ui.widget.progress import ProgressBar
from setuav_studio.ui.widget.window_frame import (
    apply_window_frame,
    set_dialog_body,
    size_tool_dialog,
)

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.task.manager import TaskManager


# Carbon data tables: text cells left-aligned, numbers right-aligned, all in
# the body text.
_NUMBER_ALIGNMENT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
# The progress column: the cell padding, a track and its percentage.
_PROGRESS_COLUMN_WIDTH = 200
_STATUSES = {
    "success": (QT_TRANSLATE_NOOP("TaskManagerDialog", "Succeeded"), "success"),
    "cancelled": (QT_TRANSLATE_NOOP("TaskManagerDialog", "Cancelled"), "warning"),
    "skipped": (QT_TRANSLATE_NOOP("TaskManagerDialog", "Skipped"), "warning"),
}
_FAILED = (QT_TRANSLATE_NOOP("TaskManagerDialog", "Failed"), "error")
_PRIORITIES = {
    TaskPriority.LOW: QT_TRANSLATE_NOOP("TaskManagerDialog", "Low"),
    TaskPriority.NORMAL: QT_TRANSLATE_NOOP("TaskManagerDialog", "Normal"),
    TaskPriority.HIGH: QT_TRANSLATE_NOOP("TaskManagerDialog", "High"),
    TaskPriority.CRITICAL: QT_TRANSLATE_NOOP("TaskManagerDialog", "Critical"),
}


def _status_icon(level: str) -> QIcon:
    """The status icon Carbon shows beside a status: an error or warning
    sign, or a check mark in the success color."""
    if level == "success":
        return get_icon("success", color=status_color("success"))
    return get_icon(level)


class TaskManagerDialog(QDialog):
    """Dialog displaying active background tasks, live progress, and the tasks
    finished in this session (the history is kept in memory only)."""

    def __init__(self, api: StudioAPI, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._api = api
        self._tm: TaskManager = api.tasks
        self.setObjectName("taskManagerDialog")
        self.setWindowTitle(self.tr("Task Manager"))
        self.setWindowIcon(get_icon("task_manager"))
        apply_window_frame(self)
        size_tool_dialog(self)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)

        layout = QVBoxLayout(self)
        set_dialog_body(layout)

        # Tabs: Active vs History
        self._tabs = QTabWidget()
        self._active_table = self._create_active_table()
        self._history_table = self._create_history_table()

        self._tabs.addTab(self._active_table, self.tr("Active Tasks (0)"))
        self._tabs.addTab(self._history_table, self.tr("Task History"))
        layout.addWidget(self._tabs)

        # Refresh Timer for live duration / progress
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(400)
        self._refresh_timer.timeout.connect(self._refresh_active_tasks)

        # Connect TaskManager events
        self._tm.tasks_count_changed.connect(self._on_task_count_changed)
        self._tm.task_started.connect(self._on_task_event)
        self._tm.task_finished.connect(self._on_task_event)
        self._tm.task_error.connect(self._on_task_event)
        self._tm.task_cancelled.connect(self._on_task_event)

        self._refresh_all()

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        self._refresh_all()
        self._refresh_timer.start()

    def hideEvent(self, event: Any) -> None:
        super().hideEvent(event)
        self._refresh_timer.stop()

    def _create_active_table(self) -> QTableWidget:
        table = QTableWidget(0, 6)
        table.setHorizontalHeaderLabels(
            [
                self.tr("Task Name"),
                self.tr("Priority"),
                self.tr("Step"),
                self.tr("Progress"),
                self.tr("Duration"),
                self.tr("Action"),
            ]
        )
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        # The bar keeps one width whatever the step or value.
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        table.setColumnWidth(3, _PROGRESS_COLUMN_WIDTH)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        return table

    def _create_history_table(self) -> QTableWidget:
        table = QTableWidget(0, 5)
        table.setHorizontalHeaderLabels(
            [
                self.tr("Time"),
                self.tr("Task Name"),
                self.tr("Status"),
                self.tr("Duration"),
                self.tr("Details / Error"),
            ]
        )
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        return table

    def _on_task_count_changed(self, count: int) -> None:
        self._tabs.setTabText(0, self.tr("Active Tasks ({count})").format(count=count))
        self._refresh_all()

    def _on_task_event(self, *_args: object) -> None:
        self._refresh_all()

    def _refresh_all(self) -> None:
        self._refresh_active_tasks()
        self._refresh_history_table()

    def _refresh_active_tasks(self) -> None:
        active = self._tm.active_tasks
        self._active_table.setRowCount(len(active))
        for row, handle in enumerate(active):
            # 0: Name
            self._active_table.setItem(row, 0, QTableWidgetItem(handle.name))

            # 1: Priority
            prio_item = QTableWidgetItem(self.tr(_PRIORITIES[handle.priority]))
            self._active_table.setItem(row, 1, prio_item)

            # 3: Progress: Carbon's inline progress bar and its percentage.
            prog_widget = self._active_table.cellWidget(row, 3)
            if not isinstance(prog_widget, ProgressBar):
                prog_widget = ProgressBar(inline=True, size="small")
                prog_widget.setContentsMargins(PADDING, 0, PADDING, 0)
                self._active_table.setCellWidget(row, 3, prog_widget)

            # 2: Step: what the task is doing now.
            if handle.is_cancelled:
                prog_widget.setRange(0, 0)
                step = self.tr("Cancelling…")
            elif handle.status == "pending":
                prog_widget.setRange(0, 0)
                step = self.tr("Waiting…")
            elif handle.progress is not None and handle.progress.total > 0:
                prog_widget.setRange(0, handle.progress.total)
                prog_widget.setValue(handle.progress.current)
                step = shown(handle.progress.message) or self.tr("Running…")
            else:
                prog_widget.setRange(0, 0)  # indeterminate
                step = self.tr("Running…")
            self._active_table.setItem(row, 2, QTableWidgetItem(step))

            # 4: Duration
            dur_item = QTableWidgetItem(f"{handle.duration_seconds:.1f} s")
            dur_item.setTextAlignment(_NUMBER_ALIGNMENT)
            self._active_table.setItem(row, 4, dur_item)

            # 5: Cancel Button
            cancel_btn = self._active_table.cellWidget(row, 5)
            if not isinstance(cancel_btn, QToolButton):
                cancel_btn = QToolButton()
                set_native_button(cancel_btn, "close")
                cancel_btn.setAutoRaise(True)
                cancel_btn.setToolTip(self.tr("Cancel task"))
                cancel_btn.clicked.connect(self._on_cancel_row_clicked)
                self._active_table.setCellWidget(row, 5, cancel_btn)
            cancel_btn.setProperty("task_id", handle.id)
            cancel_btn.setEnabled(not handle.is_cancelled)

    def _on_cancel_row_clicked(self) -> None:
        sender = self.sender()
        if sender is None:
            return
        task_id = sender.property("task_id")
        if isinstance(task_id, str) and task_id:
            self._tm.cancel(task_id)
            self._refresh_active_tasks()

    def _refresh_history_table(self) -> None:
        recent = self._tm.recent_tasks()
        history = [h for h in recent if h.status not in ("pending", "running")]
        self._history_table.setRowCount(len(history))

        for row, handle in enumerate(history):
            # 0: Time
            t_str = datetime.datetime.fromtimestamp(handle.created_at).strftime("%H:%M:%S")
            time_item = QTableWidgetItem(t_str)
            self._history_table.setItem(row, 0, time_item)

            # 1: Name
            self._history_table.setItem(row, 1, QTableWidgetItem(handle.name))

            # 2: Status: Carbon's status icon and its text.
            st = handle.status
            text, level = _STATUSES.get(st, _FAILED)
            self._history_table.setItem(
                row, 2, QTableWidgetItem(_status_icon(level), self.tr(text))
            )

            # 3: Duration
            dur_item = QTableWidgetItem(f"{handle.duration_seconds:.2f} s")
            dur_item.setTextAlignment(_NUMBER_ALIGNMENT)
            self._history_table.setItem(row, 3, dur_item)

            # 4: Details / Error
            detail = ""
            if handle.error is not None:
                detail = self.tr("Error: {error}").format(error=handle.error)
            elif handle.result is not None:
                detail = self.tr("Completed")
            elif st == "cancelled":
                detail = self.tr("Cancelled by user")
            elif st == "skipped":
                detail = self.tr("Skipped")
            self._history_table.setItem(row, 4, QTableWidgetItem(detail))


__all__ = ["TaskManagerDialog"]
