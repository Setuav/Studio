"""Properties panel editors of an output and of one of its results."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QScrollArea,
    QTableWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api.events import StudioEvents
from setuav_studio.ui.language import named, shown, shown_value
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.style.theme import group_title_style
from setuav_studio.ui.widget.section import SectionTitle, add_section
from setuav_studio.ui.widget.table import PropertyTableMixin

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.solver.results import SolverResult, SummaryItem


class _OutputEditorBase(PropertyTableMixin, QWidget):
    # Every row shows: the panel scrolls, not the tables inside it.
    table_max_visible_rows = None

    def __init__(self, api: StudioAPI, selection: dict[str, Any]) -> None:
        super().__init__()
        self._api = api
        self._output_id = str(selection.get("output_id") or "")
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

    def _step_label(self, result: SolverResult) -> str:
        solver = self._api.get_solver_class(result.solver_id)
        label = (solver.LABEL if solver is not None else "") or result.solver_id
        return shown(label, self._api._plugin_of(result))


class OutputPropertyEditor(_OutputEditorBase):
    """An output: its name and the steps it holds."""

    def __init__(self, api: StudioAPI, selection: dict[str, Any]) -> None:
        super().__init__(api, selection)
        self._loading = False
        self.general_table = self._property_table([("name", self.tr("Name"))])
        self.general_table.cellChanged.connect(self._on_general_cell_changed)
        add_section(self._content_layout, self.tr("General")).addWidget(self.general_table)
        self._steps_layout = add_section(self._content_layout, self.tr("Steps"))
        self.steps_table = self._property_table([])
        self._steps_layout.addWidget(self.steps_table)
        self._content_layout.addStretch()
        self._load_data()
        api.on_project_content_changed(self._on_project_content_changed)

    def _on_project_content_changed(self, _project: Any = None) -> None:
        if not self._loading:
            self._load_data()

    def _load_data(self) -> None:
        output = self._api.outputs().get(self._output_id)
        if output is None:
            return
        self._loading = True
        try:
            self._set_property_value(
                self.general_table, "name", str(output.get("name") or ""), editable=True
            )
            results = self._api.output_results(self._output_id)
            table = self._property_table([(r.id, self._step_label(r)) for r in results])
            self._steps_layout.replaceWidget(self.steps_table, table)
            self.steps_table.deleteLater()
            self.steps_table = table
            for result in results:
                self._set_property_value(table, result.id, result.timestamp, editable=False)
        finally:
            self._loading = False

    def _on_general_cell_changed(self, row: int, column: int) -> None:
        if self._loading or self._property_key(self.general_table, row) != "name":
            return
        item = self.general_table.item(row, column)
        try:
            self._api.rename_output(self._output_id, item.text() if item is not None else "")
        except (KeyError, ValueError) as exc:
            self._api.show_status(str(exc.args[0] if exc.args else exc), "warning", 3000)
            self._load_data()


class OutputResultPropertyEditor(_OutputEditorBase):
    """A result of an output: its summary and its files, each saved where the
    user picks."""

    def __init__(self, api: StudioAPI, selection: dict[str, Any]) -> None:
        super().__init__(api, selection)
        self._result_id = str(selection.get("result_id") or "")
        result = api.get_solver_result(self._result_id)
        if result is None:
            return
        self._plugin = api._plugin_of(result)
        general = self._property_table([("step", self.tr("Step")), ("made", self.tr("Made"))])
        self._set_property_value(general, "step", self._step_label(result), editable=False)
        self._set_property_value(general, "made", result.timestamp, editable=False)
        add_section(self._content_layout, self.tr("General")).addWidget(general)
        self._summary_cells: list[tuple[QTableWidget, SummaryItem]] = []
        self._add_summary(result)
        self._show_summary()
        api.subscribe(StudioEvents.UNITS_CHANGED, self._show_summary)
        self._add_files(result)
        self._content_layout.addStretch()

    def _show_summary(self, _payload: object = None) -> None:
        """Write the summary's values in the units of the settings."""
        for table, item in self._summary_cells:
            self._set_property_value(
                table, item.key, shown_value(item, self._plugin), editable=False
            )

    def _add_summary(self, result: SolverResult) -> None:
        if not result.summary:
            return
        layout = add_section(self._content_layout, self.tr("Summary"))
        groups: dict[str, list[SummaryItem]] = {}
        for item in result.summary.values():
            groups.setdefault(item.group, []).append(named(item, self._plugin))
        for title, items in groups.items():
            if len(groups) > 1:
                name = shown(title, self._plugin) or self.tr("Other")
                layout.addWidget(SectionTitle(name, title_style=group_title_style()))
            table = self._property_table([(i.key, i.label) for i in items])
            self._summary_cells += [(table, item) for item in items]
            layout.addWidget(table)

    def _add_files(self, result: SolverResult) -> None:
        if not result.artifacts:
            return
        layout = add_section(self._content_layout, self.tr("Files"))
        table = self._property_table(
            [(label, shown(label, self._plugin)) for label in result.artifacts]
        )
        for label, path in result.artifacts.items():
            self._set_property_value(table, label, path, editable=False)
        layout.addWidget(table)
        # Each row ends in its own save button, over the file name the cell shows.
        for row, label in enumerate(result.artifacts):
            button = QToolButton()
            button.setIcon(get_icon("save"))
            button.setToolTip(self.tr("Save {label} As…").format(label=shown(label, self._plugin)))
            button.setAutoRaise(True)
            button.setFixedSize(20, 20)
            button.clicked.connect(lambda _checked=False, a=label: self.save_as(a))
            cell = QWidget()
            cell_layout = QHBoxLayout(cell)
            cell_layout.setContentsMargins(0, 0, 2, 0)
            cell_layout.addStretch()
            cell_layout.addWidget(button)
            table.setCellWidget(row, 1, cell)

    def save_as(self, artifact: str) -> None:
        """Ask where to save the file or folder ``artifact``, and save it there."""
        result = self._api.get_solver_result(self._result_id)
        if result is None:
            return
        source = self._api.output_folder(self._result_id) / result.artifacts[artifact]
        name = shown(artifact, self._plugin)
        if source.is_dir():
            parent = QFileDialog.getExistingDirectory(
                self, self.tr("Save {name} Into").format(name=name)
            )
            if not parent:
                return
            destination = Path(parent) / source.name
        else:
            chosen, _filter = QFileDialog.getSaveFileName(
                self,
                self.tr("Save {name} As").format(name=name),
                source.name,
                f"*{source.suffix}",
            )
            if not chosen:
                return
            destination = Path(chosen)
        try:
            self._api.save_output_file(self._result_id, artifact, destination)
        except OSError as error:
            self._api.show_status(
                self.tr("Cannot save {name}: {error}").format(name=name, error=error),
                "error",
            )
            return
        self._api.show_status(
            self.tr("Saved {name} to {folder}").format(name=name, folder=destination),
            "success",
            3000,
        )


__all__ = ["OutputPropertyEditor", "OutputResultPropertyEditor"]
