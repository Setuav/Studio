"""Dialog displaying consolidated system problems, plugin warnings, and constraint violations."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api.problem import Problem
from setuav_studio.ui.language import shown
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.widget.window_frame import (
    apply_window_frame,
    set_dialog_body,
    size_tool_dialog,
)

if TYPE_CHECKING:
    from setuav_studio.api.api import StudioAPI


class ProblemsDialog(QDialog):
    """Simple read-only window listing problems as a table, matching LogWindow layout."""

    def __init__(
        self,
        problems: Sequence[Problem],
        parent: QWidget | None = None,
        api: StudioAPI | None = None,
    ) -> None:
        super().__init__(parent)
        self._api = api
        self._problems: list[Problem] = []

        self.setWindowTitle(self.tr("Problems"))
        self.setWindowIcon(get_icon("warning"))
        apply_window_frame(self)
        size_tool_dialog(self)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)

        layout = QVBoxLayout(self)
        set_dialog_body(layout)

        self.problem_table = QTableWidget(0, 4, self)
        self.problem_table.setObjectName("problemsTable")
        self.problem_table.setHorizontalHeaderLabels(
            [self.tr("Severity"), self.tr("Source"), self.tr("Problem"), self.tr("Message")]
        )
        self.problem_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.problem_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.problem_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.problem_table.setWordWrap(True)
        self.problem_table.verticalHeader().setVisible(False)

        header = self.problem_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

        layout.addWidget(self.problem_table)
        self.problem_table.cellClicked.connect(self._on_cell_clicked)

        self._populate_table()
        self.show_problems(problems)

    def show_problems(self, problems: Sequence[Problem]) -> None:
        """List ``problems`` in place of those listed; the selected row stays."""
        if list(problems) == self._problems:
            return
        row = self.problem_table.currentRow()
        self._problems = list(problems)
        self._populate_table()
        self.problem_table.setCurrentCell(row, 0)

    def _on_cell_clicked(self, row: int, _column: int) -> None:
        if self._api is None or not (0 <= row < len(self._problems)):
            return
        target = self._problems[row].target
        if not target:
            return
        project = self._api.project
        component = project.get_component(target) if project is not None else None
        self._api.set_selection(component if component is not None else {"id": target})

    def _populate_table(self) -> None:
        self.problem_table.setRowCount(0)
        if not self._problems:
            self.problem_table.insertRow(0)
            msg_item = QTableWidgetItem(self.tr("No problems or rule violations detected."))
            msg_item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.problem_table.setItem(0, 3, msg_item)
            return

        for row, p in enumerate(self._problems):
            self.problem_table.insertRow(row)
            icon_key = {"error": "error", "warning": "warning", "info": "info"}.get(
                p.severity, "warning"
            )
            sev_text = shown(p.severity.capitalize())

            sev_item = QTableWidgetItem(get_icon(icon_key), sev_text)
            source_item = QTableWidgetItem(shown(p.source))
            title_item = QTableWidgetItem(shown(p.title))
            desc_item = QTableWidgetItem(shown(p.message))

            self.problem_table.setItem(row, 0, sev_item)
            self.problem_table.setItem(row, 1, source_item)
            self.problem_table.setItem(row, 2, title_item)
            self.problem_table.setItem(row, 3, desc_item)
        self.problem_table.resizeRowsToContents()


__all__ = ["ProblemsDialog"]
