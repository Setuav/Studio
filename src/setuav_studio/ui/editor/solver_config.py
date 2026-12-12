"""Properties panel editor for a selected Analysis Configuration styled as a property table."""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api import StudioEvents
from setuav_studio.model.expression import set_expression
from setuav_studio.solver.base import SolverConfig
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.style.theme import group_title_style
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.table import PropertyTableMixin

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from setuav_studio.api import ParameterField, StudioAPI
    from setuav_studio.solver.results import SolverResult, SummaryItem


class SolverConfigPropertyEditor(PropertyTableMixin, QWidget):
    """Property editor for SolverConfig objects matching application UI standards."""

    # Every row shows: the panel scrolls, not the tables inside it.
    table_max_visible_rows = None

    def __init__(
        self,
        api: StudioAPI,
        config_item: dict[str, Any] | SolverConfig,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._api = api
        if isinstance(config_item, dict):
            self._config_id = str(config_item["config_id"])
            self._result_id: str | None = config_item.get("result_id")
        else:
            self._config_id = config_item.config_id
            self._result_id = None

        self._loading = False
        self._cached_result: SolverResult | None = None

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
        self._create_parameters_section()
        self._create_results_section()
        self._content_layout.addStretch()
        self._load_data()
        if self._api is not None:
            self._api.on_project_content_changed(self._on_project_content_changed)
            self._api.subscribe(str(StudioEvents.UNITS_CHANGED), self._on_project_content_changed)

    def _on_project_content_changed(self, _project: Any = None) -> None:
        if not self._loading:
            self._load_data()

    def _create_section(
        self,
        title: str,
        icon_name: str | None = None,
        action_widget: QWidget | None = None,
    ) -> QVBoxLayout:
        section = QWidget()
        section.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Maximum,
        )
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        header = SectionTitle(title)

        if action_widget is not None:
            header.add_action(action_widget)

        layout.addWidget(header)
        self._content_layout.addWidget(section)
        return layout

    def _create_general_section(self) -> None:
        layout = self._create_section("General", "fa6s.gears")
        self.general_table = self._property_table(
            [
                ("name", "Name"),
                ("solver_id", "Type"),
            ]
        )
        self.general_table.cellChanged.connect(self._on_general_cell_changed)
        layout.addWidget(self.general_table)

    def _create_parameters_section(self) -> None:
        layout = self._create_section("Analysis Parameters", "fa6s.sliders")
        self._parameter_groups = self._group_holder(layout)
        # The table of each parameter group, by group title ("" when ungrouped).
        self.parameter_tables: dict[str, QTableWidget] = {}
        self._parameter_layout: list[tuple[str, list[str]]] = []

    def _create_results_section(self) -> None:
        layout = self._create_section("Results Summary", "fa6s.square-poll-vertical")
        self._result_groups = self._group_holder(layout)
        # The table of each summary group, by group title ("" when ungrouped).
        self.result_tables: dict[str, QTableWidget] = {}
        self._result_layout: list[tuple[str, list[str]]] = []

        btn_bar = QWidget()
        btn_layout = QHBoxLayout(btn_bar)
        btn_layout.setContentsMargins(0, 4, 0, 0)
        btn_layout.setSpacing(6)

        self._open_chart_btn = QPushButton("View Plot")
        self._open_chart_btn.setIcon(get_icon("fa6s.chart-line"))
        self._open_chart_btn.clicked.connect(self._on_open_chart_clicked)
        btn_layout.addWidget(self._open_chart_btn)

        self._open_table_btn = QPushButton("View Table")
        self._open_table_btn.setIcon(get_icon("fa6s.table"))
        self._open_table_btn.clicked.connect(self._on_open_table_clicked)
        btn_layout.addWidget(self._open_table_btn)

        self._export_btn = QPushButton("Export All")
        self._export_btn.setIcon(get_icon("fa6s.file-export"))
        self._export_btn.clicked.connect(self._on_export_results_clicked)
        btn_layout.addWidget(self._export_btn)

        layout.addWidget(btn_bar)
        parent_widget = layout.parentWidget()
        self._results_section_widget = parent_widget if parent_widget is not None else btn_bar

    @staticmethod
    def _group_holder(layout: QVBoxLayout) -> QVBoxLayout:
        holder = QWidget()
        holder_layout = QVBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.setSpacing(0)
        layout.addWidget(holder)
        return holder_layout

    def _show_groups(
        self,
        holder: QVBoxLayout,
        tables: dict[str, QTableWidget],
        groups: list[tuple[str, list[tuple[str, str]]]],
        on_cell_changed: Callable[[QTableWidget, int, int], None] | None = None,
    ) -> None:
        """One table per group of (key, label) rows, under the group's title.

        Titles show only when there is more than one group; an untitled group
        among titled ones reads "Other". Callers rebuild only when the groups
        or their keys change, so values refresh in place.
        """
        while (item := holder.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        tables.clear()
        titled = len(groups) > 1
        for title, rows in groups:
            if titled:
                holder.addWidget(SectionTitle(title or "Other", title_style=group_title_style()))
            table = self._property_table(rows)
            if on_cell_changed is not None:
                table.cellChanged.connect(
                    lambda row, column, t=table: on_cell_changed(t, row, column)
                )
            holder.addWidget(table)
            tables[title] = table

    def _has_live_config(self) -> bool:
        return (
            self._api.project is not None
            and bool(self._config_id)
            and self._api.project.get_solver_config(self._config_id) is not None
        )

    def _get_config(self) -> SolverConfig | None:
        if self._api.project is not None and self._config_id:
            live = self._api.project.get_solver_config(self._config_id)
            if live is not None:
                return SolverConfig.from_dict(live.to_dict())
        if self._result_id:
            res = self._api.get_solver_result(self._result_id)
            if res is not None:
                return SolverConfig.from_dict(res.config.to_dict())
        return None

    def _load_data(self) -> None:
        config = self._get_config()
        if config is None:
            return
        is_live = self._has_live_config()

        self._loading = True
        try:
            # 1. General Details
            self._set_property_value(self.general_table, "name", config.name, editable=is_live)
            self._set_property_value(
                self.general_table, "solver_id", self._solver_label(config), editable=False
            )

            # 2. Analysis Parameters
            fields = self._parameter_fields(config)
            if fields:
                bound_fields = (
                    fields if is_live else [dataclasses.replace(f, readonly=True) for f in fields]
                )
                field_groups: dict[str, list[ParameterField]] = {}
                for f in bound_fields:
                    field_groups.setdefault(f.group, []).append(f)
                layout = [(g, [f.key for f in fs]) for g, fs in field_groups.items()]
                if layout != self._parameter_layout:
                    self._show_groups(
                        self._parameter_groups,
                        self.parameter_tables,
                        [(g, [(f.key, f.label) for f in fs]) for g, fs in field_groups.items()],
                        self._on_parameter_cell_changed,
                    )
                    self._parameter_layout = layout
                for group, group_fields in field_groups.items():
                    self.bind_parametric_properties(
                        self.parameter_tables[group],
                        config.parameters,
                        group_fields,
                        on_changed=self._on_schema_parameter_changed,
                        api=self._api,
                    )
            else:
                if self._parameter_layout != [("", ["empty"])]:
                    self._show_groups(
                        self._parameter_groups,
                        self.parameter_tables,
                        [("", [("empty", "No Parameters")])],
                    )
                    self._parameter_layout = [("", ["empty"])]
                self._set_property_value(self.parameter_tables[""], "empty", "—", editable=False)

            # 3. Results Summary
            project = self._api.project
            matching = project.results_of_config(config.config_id) if project is not None else []
            result = matching[-1] if matching else None
            self._cached_result = result
            if result is not None and result.summary:
                summary_groups: dict[str, list[SummaryItem]] = {}
                for item in result.summary.values():
                    summary_groups.setdefault(item.group, []).append(item)
                layout = [(g, [i.key for i in items]) for g, items in summary_groups.items()]
                if layout != self._result_layout:
                    self._show_groups(
                        self._result_groups,
                        self.result_tables,
                        [
                            (g, [(i.key, i.label) for i in items])
                            for g, items in summary_groups.items()
                        ],
                    )
                    self._result_layout = layout
                for group, items in summary_groups.items():
                    for item in items:
                        self._set_property_value(
                            self.result_tables[group], item.key, item.display_text(), editable=False
                        )
                self._results_section_widget.setVisible(True)
            else:
                self._results_section_widget.setVisible(False)
        finally:
            self._loading = False

    def _on_open_chart_clicked(self) -> None:
        if self._cached_result and self._cached_result.plots:
            first_plot_id = next(iter(self._cached_result.plots))
            self._api.set_selection(
                {
                    "kind": "analysis_plot",
                    "result_id": self._cached_result.id,
                    "plot_id": first_plot_id,
                }
            )

    def _on_open_table_clicked(self) -> None:
        if self._cached_result and self._cached_result.tables:
            first_table_id = next(iter(self._cached_result.tables))
            self._api.set_selection(
                {
                    "kind": "analysis_table",
                    "result_id": self._cached_result.id,
                    "table_id": first_table_id,
                }
            )

    def _on_export_results_clicked(self) -> None:
        if not self._cached_result:
            return
        target_dir = QFileDialog.getExistingDirectory(self, "Export Results Directory")
        if target_dir:
            exported = self._cached_result.export_csv(target_dir, use_display_units=True)
            self._api.show_status(f"Exported {len(exported)} files to {target_dir}", "success")

    def _on_general_cell_changed(self, row: int, column: int) -> None:
        if self._loading or column != 1 or not self._has_live_config():
            return
        key = self._property_key(self.general_table, row)
        val_text = self._property_text(self.general_table, row)
        config = self._get_config()
        if config is None:
            return

        if key == "name":
            clean_name = val_text.strip()
            if not clean_name:
                self._load_data()
            elif clean_name != config.name:
                config.name = clean_name
                self._api.add_solver_config(config)

    def _solver_label(self, config: SolverConfig) -> str:
        solver_cls = self._api.get_solver_class(config.solver_id)
        return solver_cls.LABEL if solver_cls is not None and solver_cls.LABEL else config.solver_id

    def _parameter_fields(self, config: SolverConfig) -> Sequence[ParameterField]:
        solver_cls = self._api.get_solver_class(config.solver_id)
        return solver_cls.PARAMETER_FIELDS if solver_cls is not None else ()

    def _on_parameter_cell_changed(self, table: QTableWidget, row: int, column: int) -> None:
        """Commit a user edit of a plain-text parameter item.

        Numeric, choice and color parameters commit through their cell widget;
        read-only parameters are displayed only and never written back.
        """
        if self._loading or column != 1 or table.cellWidget(row, column) is not None:
            return
        config = self._get_config()
        item = table.item(row, column)
        if config is None or item is None:
            return
        key = self._property_key(table, row)
        field = next((f for f in self._parameter_fields(config) if f.key == key), None)
        if field is None or field.readonly:
            return
        self._on_schema_parameter_changed(key, item.text(), None)

    def _on_schema_parameter_changed(self, key: str, new_val: Any, expression: str | None) -> None:
        if self._loading or not self._has_live_config():
            return
        config = self._get_config()
        if config is None:
            return
        config.parameters[key] = new_val
        set_expression(config.parameters, key, expression)
        self._api.add_solver_config(config)
