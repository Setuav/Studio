"""Standalone NeuralFoil analysis tool."""

from __future__ import annotations

import math
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCharts import QLineSeries, QValueAxis
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from plugins.geometry.engine.airfoil import (
    PRESET_AIRFOILS,
    airfoil_label,
    database_airfoil_names,
    parse_airfoil_dat,
    preset_airfoil_spec,
    resolve_airfoil_input,
)
from plugins.geometry.ui.editors.lifting_surface.airfoil_popup import pick_airfoil
from setuav_studio.api import StudioAPI
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.style.carbon import GAP
from setuav_studio.ui.style.theme import chart_color, set_text_style
from setuav_studio.ui.widget import StudioChartWidget
from setuav_studio.ui.widget.button import set_button_role, set_native_button
from setuav_studio.ui.widget.progress import ProgressBar
from setuav_studio.ui.widget.spinbox import NumericSpinBox
from setuav_studio.ui.widget.window_frame import apply_window_frame, set_dialog_body

from ..engine.aerosandbox_engine import AeroSandboxEngine
from ..engine.airfoil_engine import AirfoilAnalysisEngine

if TYPE_CHECKING:
    from setuav_studio.task.types import CancellationToken


class SingleChartWidget(StudioChartWidget):
    """Sub-chart widget providing themed QtCharts plotting capabilities."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(
            title=title,
            parent=parent,
            legend_visible=False,
            animated=False,
        )

    def _create_axis(self, title: str = "") -> QValueAxis:
        return self.create_axis(title=title)

    @staticmethod
    def _padded_range(values: Sequence[float]) -> tuple[float, float]:
        lo = float(min(values))
        hi = float(max(values))
        span = hi - lo
        pad = max(span * 0.05, 1e-6)
        if span <= 1e-12:
            pad = max(abs(lo) * 0.05, 1e-3)

        lower = lo - pad
        upper = hi + pad
        if lo >= 0.0:
            lower = max(0.0, lower)
        elif hi <= 0.0:
            upper = min(0.0, upper)
        return lower, upper

    def plot_single(
        self,
        x_vals: Sequence[float],
        y_vals: Sequence[float],
        name: str,
        color_role: str,
        x_title: str = "",
        y_title: str = "",
    ) -> None:
        self.clear()
        points = [
            (float(x), float(y))
            for x, y in zip(x_vals, y_vals, strict=True)
            if math.isfinite(x) and math.isfinite(y)
        ]
        if not points:
            return
        self.chart.legend().setVisible(False)

        series = QLineSeries()
        series.setName(name)
        series.setProperty("themeColorRole", color_role)

        pen = QPen(QColor(chart_color(color_role)), 2.5)
        series.setPen(pen)

        for x, y in points:
            series.append(QPointF(x, y))

        self.chart.addSeries(series)

        axis_x = self._create_axis(x_title)
        axis_x.setRange(*self._padded_range([x for x, _ in points]))

        axis_y = self._create_axis(y_title)
        axis_y.setRange(*self._padded_range([y for _, y in points]))

        self.chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
        self.chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
        series.attachAxis(axis_x)
        series.attachAxis(axis_y)


@dataclass(frozen=True)
class AirfoilAnalysisRequest:
    airfoil_spec: object
    alpha_min: float
    alpha_max: float
    alpha_steps: int
    reynolds: float
    mach: float
    n_crit: float
    model_size: str


def analyze_airfoil_request(request: AirfoilAnalysisRequest) -> dict[str, Any]:
    """The polar rows of ``request``; runs in a Studio background task."""
    import numpy as native_np

    alphas = native_np.linspace(
        request.alpha_min,
        request.alpha_max,
        request.alpha_steps,
    )
    airfoil = AeroSandboxEngine()._resolve_airfoil(request.airfoil_spec)

    engine = AirfoilAnalysisEngine()
    cache_hits_before = engine.cache.stats()["hits"]
    polar = engine.analyze_airfoil(
        airfoil=airfoil,
        reynolds=request.reynolds,
        alphas=alphas,
        mach=request.mach,
        n_crit=request.n_crit,
        model_size=request.model_size,
    )
    cache_hit = engine.cache.stats()["hits"] > cache_hits_before
    engine_name = f"NeuralFoil ({polar.model_size})"

    rows: list[dict[str, float]] = []
    for point in polar.points:
        alpha = point.alpha
        cl = point.cl
        cd = point.cd
        cm = point.cm
        if not all(math.isfinite(value) for value in (alpha, cl, cd)):
            continue
        rows.append(
            {
                "alpha": alpha,
                "cl": cl,
                "cd": cd,
                "cm": cm,
                "ld": cl / cd if abs(cd) > 1e-12 else math.nan,
                "top_xtr": point.top_transition if point.top_transition is not None else math.nan,
                "bot_xtr": point.bottom_transition
                if point.bottom_transition is not None
                else math.nan,
            }
        )

    if not rows:
        raise RuntimeError(f"{engine_name} did not return any converged points.")

    return {
        "engine": engine_name,
        "airfoil": airfoil_label(request.airfoil_spec),
        "cache_hit": cache_hit,
        "rows": rows,
    }


class AirfoilAnalysisToolWindow(QDialog):
    """Analyze a standalone airfoil without modifying project geometry."""

    def __init__(
        self,
        api: StudioAPI,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("aerodynamics.airfoil_analysis_tool")
        self.setWindowTitle(self.tr("Airfoil Analysis"))
        apply_window_frame(self)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(1080, 720)
        self._api = api
        self._running = False
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        set_dialog_body(layout)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setChildrenCollapsible(False)
        layout.addWidget(splitter, 1)

        controls = QWidget(splitter)
        controls_layout = QVBoxLayout(controls)
        controls_layout.setContentsMargins(2, 2, 6, 2)
        controls_layout.setSpacing(8)

        profile_group = QGroupBox(self.tr("Airfoil"), controls)
        profile_form = QFormLayout(profile_group)
        self.airfoil_combo = QComboBox(profile_group)
        self.airfoil_combo.setEditable(True)
        self._populate_airfoils()
        completer = QCompleter(list(database_airfoil_names()), self.airfoil_combo)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.airfoil_combo.setCompleter(completer)
        profile_form.addRow(self.tr("Profile"), self.airfoil_combo)
        profile_actions = QHBoxLayout()
        profile_actions.setContentsMargins(0, 0, 0, 0)
        profile_actions.setSpacing(GAP)
        self.browse_button = QPushButton(self.tr(" Select…"), profile_group)
        set_native_button(self.browse_button, "catalog")
        self.browse_button.setToolTip(self.tr("Browse and search the airfoil database"))
        self.browse_button.clicked.connect(self._browse_airfoils)
        profile_actions.addWidget(self.browse_button, 1)
        self.import_button = QPushButton(self.tr(" Import .dat"), profile_group)
        set_native_button(self.import_button, "folder--open")
        self.import_button.clicked.connect(self._import_airfoil)
        profile_actions.addWidget(self.import_button, 1)
        profile_form.addRow("", profile_actions)
        controls_layout.addWidget(profile_group)

        solver_group = QGroupBox(self.tr("Solver"), controls)
        solver_form = QFormLayout(solver_group)
        solver_form.addRow(self.tr("Engine"), QLabel(self.tr("NeuralFoil"), solver_group))
        self.model_combo = QComboBox(solver_group)
        for model_size in ("small", "medium", "large", "xlarge"):
            self.model_combo.addItem(model_size, model_size)
        self.model_combo.setCurrentText("large")
        solver_form.addRow(self.tr("Model"), self.model_combo)
        controls_layout.addWidget(solver_group)

        condition_group = QGroupBox(self.tr("Analysis Range"), controls)
        condition_form = QFormLayout(condition_group)
        self.alpha_min_spin = self._float_spin(-30.0, 30.0, -8.0, " °")
        self.alpha_max_spin = self._float_spin(-30.0, 30.0, 18.0, " °")
        self.alpha_steps_spin = QSpinBox(condition_group)
        self.alpha_steps_spin.setRange(3, 181)
        self.alpha_steps_spin.setValue(27)
        self.reynolds_spin = self._float_spin(1_000.0, 100_000_000.0, 500_000.0)
        self.reynolds_spin.setDecimals(0)
        self.reynolds_spin.setSingleStep(50_000.0)
        self.mach_spin = self._float_spin(0.0, 0.95, 0.05)
        self.mach_spin.setDecimals(3)
        self.ncrit_spin = self._float_spin(1.0, 14.0, 9.0)
        condition_form.addRow(self.tr("α minimum"), self.alpha_min_spin)
        condition_form.addRow(self.tr("α maximum"), self.alpha_max_spin)
        condition_form.addRow(self.tr("Points"), self.alpha_steps_spin)
        condition_form.addRow(self.tr("Reynolds"), self.reynolds_spin)
        condition_form.addRow(self.tr("Mach"), self.mach_spin)
        condition_form.addRow(self.tr("Ncrit"), self.ncrit_spin)
        controls_layout.addWidget(condition_group)
        controls_layout.addStretch(1)

        self.run_button = QPushButton(self.tr(" Run Analysis"), controls)
        set_button_role(self.run_button, "primary", "play")
        self.run_button.setDefault(True)
        self.run_button.clicked.connect(self._run_analysis)
        controls_layout.addWidget(self.run_button)

        self.progress = ProgressBar(self.tr("Running analysis…"), parent=controls)
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        controls_layout.addWidget(self.progress)

        results_tabs = QTabWidget(splitter)
        curves_page = QWidget(results_tabs)
        curves_layout = QGridLayout(curves_page)
        curves_layout.setContentsMargins(2, 2, 2, 2)
        curves_layout.setSpacing(4)
        self.cl_chart = SingleChartWidget(self.tr("Lift Curve"), curves_page)
        self.polar_chart = SingleChartWidget(self.tr("Drag Polar"), curves_page)
        self.cm_chart = SingleChartWidget(self.tr("Pitching Moment"), curves_page)
        self.ld_chart = SingleChartWidget(self.tr("Aerodynamic Efficiency"), curves_page)
        curves_layout.addWidget(self.cl_chart, 0, 0)
        curves_layout.addWidget(self.polar_chart, 0, 1)
        curves_layout.addWidget(self.cm_chart, 1, 0)
        curves_layout.addWidget(self.ld_chart, 1, 1)
        results_tabs.addTab(curves_page, self.tr("Curves"))

        self.results_table = QTableWidget(0, 7, results_tabs)
        self.results_table.setHorizontalHeaderLabels(
            [
                self.tr("α (°)"),
                self.tr("CL"),
                self.tr("CD"),
                self.tr("CM"),
                self.tr("L/D"),
                self.tr("Top Xtr"),
                self.tr("Bottom Xtr"),
            ]
        )
        self.results_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results_table.setAlternatingRowColors(True)
        self.results_table.verticalHeader().setVisible(False)
        self.results_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.results_table.horizontalHeader().setStretchLastSection(True)
        results_tabs.addTab(self.results_table, self.tr("Data"))

        splitter.addWidget(controls)
        splitter.addWidget(results_tabs)
        splitter.setSizes([290, 790])

        bottom = QHBoxLayout()
        self.status_label = QLabel(self.tr("Ready"), self)
        set_text_style(self.status_label, color="text-helper")
        bottom.addWidget(self.status_label, 1)
        close_button = QPushButton(self.tr("Close"), self)
        close_button.clicked.connect(self.close)
        bottom.addWidget(close_button)
        layout.addLayout(bottom)

    @staticmethod
    def _float_spin(
        minimum: float,
        maximum: float,
        value: float,
        suffix: str = "",
    ) -> NumericSpinBox:
        spin = NumericSpinBox()
        spin.setRange(minimum, maximum)
        spin.setDecimals(2)
        spin.setValue(value)
        spin.setSuffix(suffix)
        return spin

    def _populate_airfoils(self) -> None:
        preferred = ("NACA 2412", "NACA 0012", "NACA 4412")
        others = (name for name in PRESET_AIRFOILS if name not in preferred)
        for name in (*preferred, *others):
            self.airfoil_combo.addItem(name, preset_airfoil_spec(name))
        self.airfoil_combo.setCurrentText("NACA 2412")

    def _browse_airfoils(self) -> None:
        chosen = pick_airfoil(
            self.airfoil_combo.currentText(),
            self.browse_button,
            self.tr("Select Airfoil"),
            self,
        )
        if chosen is None:
            return
        label = airfoil_label(chosen)
        matched = self.airfoil_combo.findText(label, Qt.MatchFlag.MatchFixedString)
        if matched >= 0:
            self.airfoil_combo.setItemData(matched, chosen)
            self.airfoil_combo.setCurrentIndex(matched)
        else:
            self.airfoil_combo.addItem(label, chosen)
            self.airfoil_combo.setCurrentIndex(self.airfoil_combo.count() - 1)

    def _import_airfoil(self) -> None:
        file_path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            self.tr("Import Airfoil Coordinates"),
            "",
            self.tr("Airfoil Files (*.dat *.txt *.cor *.af);;All Files (*)"),
        )
        if not file_path:
            return
        path = Path(file_path)
        try:
            name, points = parse_airfoil_dat(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError) as error:
            MessageDialog.critical(self, self.tr("Airfoil Import"), str(error))
            return
        label = name or path.stem
        spec = {
            "type": "coordinates",
            "name": label,
            "points": [list(point) for point in points],
        }
        self.airfoil_combo.addItem(label, spec)
        self.airfoil_combo.setCurrentIndex(self.airfoil_combo.count() - 1)

    def _selected_airfoil_spec(self) -> object:
        text = self.airfoil_combo.currentText().strip()
        index = self.airfoil_combo.currentIndex()
        if index >= 0 and self.airfoil_combo.itemText(index).strip() == text:
            data = self.airfoil_combo.itemData(index)
            if data is not None:
                return deepcopy(data)
        matched = self.airfoil_combo.findText(text, Qt.MatchFlag.MatchFixedString)
        if matched >= 0:
            data = self.airfoil_combo.itemData(matched)
            if data is not None:
                return deepcopy(data)
        try:
            return resolve_airfoil_input(text)
        except ValueError:
            return text

    def _run_analysis(self) -> None:
        if self._running:
            return
        alpha_min = float(self.alpha_min_spin.value())
        alpha_max = float(self.alpha_max_spin.value())
        if alpha_max <= alpha_min:
            MessageDialog.warning(
                self,
                self.tr("Invalid Range"),
                self.tr("Maximum angle of attack must be greater than the minimum."),
            )
            return

        request = AirfoilAnalysisRequest(
            airfoil_spec=self._selected_airfoil_spec(),
            alpha_min=alpha_min,
            alpha_max=alpha_max,
            alpha_steps=int(self.alpha_steps_spin.value()),
            reynolds=float(self.reynolds_spin.value()),
            mach=float(self.mach_spin.value()),
            n_crit=float(self.ncrit_spin.value()),
            model_size=str(self.model_combo.currentData()),
        )
        self.run_button.setEnabled(False)
        self.progress.setVisible(True)
        self.status_label.setText(self.tr("Analysis running…"))

        self._running = True

        def _run_request(token: CancellationToken) -> dict[str, Any]:
            token.check_cancelled()
            result = analyze_airfoil_request(request)
            token.check_cancelled()
            return result

        self._api.tasks.submit(
            self.tr("Airfoil analysis"),
            _run_request,
            on_finished=self._analysis_completed,
            on_error=self._analysis_failed,
            on_cancelled=self._analysis_cancelled,
        )

    def _analysis_completed(self, result: dict[str, Any]) -> None:
        self._analysis_finished()
        rows = result["rows"]
        self._populate_results(rows)
        self.status_label.setText(
            " · ".join(
                [
                    result["airfoil"],
                    result["engine"],
                    self.tr("%n point(s)", "", len(rows)),
                    *([self.tr("cached")] if result["cache_hit"] else []),
                ]
            )
        )
        self._api.show_status(self.tr("Airfoil analysis complete"), "success", 3000)

    def _analysis_failed(self, error: Exception) -> None:
        self._analysis_finished()
        message = str(error)
        self.status_label.setText(self.tr("Analysis failed: {error}").format(error=message))
        self._api.show_status(
            self.tr("Airfoil analysis failed: {error}").format(error=message), "error", 5000
        )
        MessageDialog.critical(self, self.tr("Airfoil Analysis"), message)

    def _analysis_cancelled(self) -> None:
        self._analysis_finished()
        self.status_label.setText(self.tr("Analysis cancelled."))
        self._api.show_status(self.tr("Airfoil analysis cancelled"), "warning", 3000)

    def _analysis_finished(self) -> None:
        self._running = False
        self.run_button.setEnabled(True)
        self.progress.setVisible(False)

    def _populate_results(self, rows: list[dict[str, float]]) -> None:
        alpha = [row["alpha"] for row in rows]
        cl = [row["cl"] for row in rows]
        cd = [row["cd"] for row in rows]
        cm = [row["cm"] for row in rows]
        ld = [row["ld"] for row in rows]
        self.cl_chart.plot_single(alpha, cl, self.tr("CL"), "blue", "α (°)", "CL")
        self.polar_chart.plot_single(cd, cl, self.tr("Polar"), "green", "CD", "CL")
        self.cm_chart.plot_single(alpha, cm, self.tr("CM"), "orange", "α (°)", "CM")
        self.ld_chart.plot_single(alpha, ld, self.tr("L/D"), "magenta", "α (°)", "L/D")

        self.results_table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            values = (
                row["alpha"],
                row["cl"],
                row["cd"],
                row["cm"],
                row["ld"],
                row["top_xtr"],
                row["bot_xtr"],
            )
            for column, value in enumerate(values):
                text = "—" if not math.isfinite(value) else f"{value:.5g}"
                self.results_table.setItem(
                    row_index,
                    column,
                    QTableWidgetItem(text),
                )

    def reject(self) -> None:
        """Close the window, however it is asked for, unless an analysis runs."""
        if self._running:
            self.status_label.setText(self.tr("Wait for the running analysis to finish."))
            return
        super().reject()
