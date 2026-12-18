"""The probe page that opens from the Debug nodes, and the debug settings page; need Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QFormLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget

from setuav_studio.settings import save_settings
from setuav_studio.ui.widget.section import SectionTitle

from .probe import (
    PROBE_FINISHED,
    STEPS_SETTING,
    clear_problems,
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
