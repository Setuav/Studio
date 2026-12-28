"""Properties panel editor for a selected Analysis Table dataset."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import (
    QFileDialog,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api import StudioEvents
from setuav_studio.solver.results import SolverResult, TableDefinition
from setuav_studio.ui.language import named, shown
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.widget.button import button_bar
from setuav_studio.ui.widget.section import add_section
from setuav_studio.ui.widget.table import PropertyTableMixin
from setuav_studio.units import QUANTITIES, get_unit_manager

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI


class AnalysisTablePropertyEditor(PropertyTableMixin, QWidget):
    """Property editor for AnalysisTable objects displaying metadata, column units and CSV export."""

    def __init__(
        self,
        api: StudioAPI,
        table_item: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._api = api
        self._result_id = str(table_item.get("result_id") or "")
        self._table_id = str(table_item.get("table_id") or "")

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

        self._create_details_section()
        self._create_columns_section()
        self._create_actions_section()
        self._content_layout.addStretch()

        self._load_data()
        self._api.subscribe(str(StudioEvents.UNITS_CHANGED), self._on_units_changed)

    def _on_units_changed(self, _payload: object = None) -> None:
        self._load_data()

    def _get_result_and_table(self) -> tuple[SolverResult | None, TableDefinition | None]:
        if not self._result_id or not self._table_id:
            return None, None
        res = self._api.get_solver_result(self._result_id)
        if res is None or self._table_id not in res.tables:
            return None, None
        return res, named(res.tables[self._table_id], self._api._plugin_of(res))

    def _create_details_section(self) -> None:
        layout = add_section(self._content_layout, self.tr("General"), spacing=4)
        self.details_table = self._property_table(
            [
                ("table_name", self.tr("Name")),
                ("result_name", self.tr("Result")),
            ]
        )
        layout.addWidget(self.details_table)
        size_layout = add_section(self._content_layout, self.tr("Data"), spacing=4)
        self.size_table = self._property_table(
            [
                ("row_count", self.tr("Rows")),
                ("col_count", self.tr("Columns")),
            ]
        )
        size_layout.addWidget(self.size_table)

    def _create_columns_section(self) -> None:
        layout = add_section(self._content_layout, self.tr("Column Definitions"), spacing=4)
        self.columns_table = self._property_table([])
        layout.addWidget(self.columns_table)

    def _create_actions_section(self) -> None:
        layout = add_section(self._content_layout, self.tr("Actions"), spacing=4)

        self._view_table_btn = QPushButton(self.tr("View Table"))
        self._view_table_btn.setIcon(get_icon("table"))
        self._view_table_btn.setToolTip(self.tr("Open table in Result panel"))
        self._view_table_btn.clicked.connect(self._on_view_table_clicked)

        self._export_csv_btn = QPushButton(self.tr("Export CSV"))
        self._export_csv_btn.setIcon(get_icon("table"))
        self._export_csv_btn.setToolTip(self.tr("Export entire table to RFC 4180 CSV"))
        self._export_csv_btn.clicked.connect(self._on_export_csv_clicked)

        btn_bar = button_bar((self._view_table_btn, self._export_csv_btn))
        layout.addWidget(btn_bar)

    def _load_data(self) -> None:
        res, table = self._get_result_and_table()
        if res is None or table is None:
            return

        # 1. Details
        self._set_property_value(
            self.details_table, "table_name", table.title or table.id, editable=False
        )
        self._set_property_value(
            self.details_table, "result_name", res.name or res.id, editable=False
        )
        self._set_property_value(
            self.size_table,
            "row_count",
            self.tr("%n row(s)", "", table.row_count()),
            editable=False,
        )
        self._set_property_value(
            self.size_table,
            "col_count",
            self.tr("%n column(s)", "", len(table.columns)),
            editable=False,
        )

        # 2. Columns summary
        col_fields = [(c.key, c.header_text(use_display_units=True)) for c in table.columns]
        self._configure_property_table(self.columns_table, col_fields)
        um = get_unit_manager()
        for c in table.columns:
            active_unit = um.get_unit_symbol(c.quantity_id) if c.quantity_id else c.unit
            val_text = self.tr("Unit: {unit}").format(unit=active_unit or "—")
            if c.quantity_id:
                val_text += f" ({shown(QUANTITIES[c.quantity_id].name)})"
            self._set_property_value(self.columns_table, c.key, val_text, editable=False)

    def _on_view_table_clicked(self) -> None:
        res, table = self._get_result_and_table()
        if res is None or table is None:
            return
        self._api.set_selection(
            {
                "kind": "analysis_table",
                "id": f"{res.id}:table:{table.id}",
                "result_id": res.id,
                "table_id": table.id,
                "name": table.title or table.id,
            }
        )

    def _on_export_csv_clicked(self) -> None:
        res, table = self._get_result_and_table()
        if res is None or table is None:
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            self.tr("Export Table Data"),
            f"{table.id}.csv",
            self.tr("CSV Files (*.csv);;All Files (*)"),
        )
        if file_path:
            try:
                res.export_table_csv(table.id, file_path, use_display_units=True)
            except OSError as error:
                self._api.show_status(
                    self.tr("Export failed: {error}").format(error=error), "error"
                )
                return
            self._api.show_status(
                self.tr("Table data exported to {file}").format(file=file_path), "success"
            )
