"""The probe page that opens from the Debug nodes, the probe log page and the debug
settings page; need Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import (
    QAbstractItemView,
    QFormLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api import StudioEvents
from setuav_studio.settings import save_settings
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.table import ContentFitTableWidget

from .probe import (
    PROBE_FINISHED,
    STEPS_SETTING,
    clear_problems,
    probe_log,
    probe_steps,
    record_probe,
    report_problem,
    run_background_probe,
    run_process_probe,
)

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI


class ProbePage(QWidget):
    """Buttons that each try one thing of the plugin API, and the last outcome."""

    def __init__(
        self, api: StudioAPI, selection: dict[str, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("debugProbePage")
        self._api = api
        component_id = selection.get("component_id")
        layout = QVBoxLayout(self)
        layout.addWidget(SectionTitle("Probes", self))
        probes: list[tuple[str, str, Any]] = [
            ("debugProbeRecord", "Record a Probe", lambda: record_probe(api, "Manual")),
            ("debugProbeBackground", "Run a Background Task", lambda: run_background_probe(api)),
            ("debugProbeProcess", "Run in a Separate Process", lambda: run_process_probe(api)),
            ("debugProbeClearProblems", "Clear Problems", lambda: clear_problems(api)),
        ]
        if component_id:
            probes.insert(
                1,
                (
                    "debugProbeProblem",
                    "Report a Problem",
                    lambda: report_problem(api, str(component_id)),
                ),
            )
        for name, title, callback in probes:
            button = QPushButton(title, self)
            button.setObjectName(name)
            button.clicked.connect(callback)
            layout.addWidget(button)
        self.outcome = QLabel("No probe finished yet.", self)
        self.outcome.setWordWrap(True)
        layout.addWidget(self.outcome)
        layout.addStretch()
        # Studio drops the subscription when the page goes.
        api.subscribe(PROBE_FINISHED, self._on_finished)

    def _on_finished(self, payload: dict[str, str]) -> None:
        self.outcome.setText(f"{payload['probe']}: {payload['detail']}")


class ProbeLogPage(QWidget):
    """The probes recorded in the project, oldest first, kept up to date."""

    _COLUMNS = (("name", "Probe"), ("detail", "Detail"), ("at", "At"))

    def __init__(
        self, api: StudioAPI, _selection: dict[str, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("debugProbeLogPage")
        self._api = api
        layout = QVBoxLayout(self)
        layout.addWidget(SectionTitle("Probe Log", self))
        self.table = ContentFitTableWidget(0, len(self._COLUMNS), self)
        self.table.setObjectName("debugProbeLogTable")
        self.table.setHorizontalHeaderLabels([label for _key, label in self._COLUMNS])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        layout.addWidget(self.table)
        self._fill()
        # Studio drops the subscription when the page goes.
        api.subscribe(StudioEvents.PROJECT_CONTENT_CHANGED, self._on_content_changed)

    def _on_content_changed(self, _payload: Any = None) -> None:
        self._fill()

    def _fill(self) -> None:
        probes = probe_log(self._api.project)
        self.table.setRowCount(len(probes))
        for row, probe in enumerate(probes):
            for column, (key, _label) in enumerate(self._COLUMNS):
                self.table.setItem(row, column, QTableWidgetItem(str(probe.get(key, ""))))
        self.table.schedule_column_fit()


class DebugSettingsPage(QWidget):
    """Settings → Debug: how many steps the background probe takes."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QFormLayout(self)
        self.steps = QSpinBox(self)
        self.steps.setRange(1, 1000)
        self.steps.setValue(probe_steps())
        layout.addRow("Background probe steps", self.steps)


def apply_debug_settings(page: QWidget) -> None:
    if isinstance(page, DebugSettingsPage):
        save_settings({STEPS_SETTING: page.steps.value()})
