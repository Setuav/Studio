from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication, QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPalette, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStatusBar,
    QToolButton,
    QWidget,
)

from setuav_studio.api.problem import Problem
from setuav_studio.model.constraint import ConstraintChecker
from setuav_studio.ui.dialog.log import install_log_buffer
from setuav_studio.ui.dialog.problems import ProblemsDialog
from setuav_studio.ui.language import shown
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.style.theme import status_color
from setuav_studio.ui.widget.button import set_native_button
from setuav_studio.ui.widget.progress import ProgressBar

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.project import ProjectDocument
    from setuav_studio.ui.shell.window import MainWindow

translate = QCoreApplication.translate

# The task step before the progress bar, and the bar with its percentage.
PROGRESS_BAR_WIDTH = 140


class ProblemsBadge(QFrame):
    """Clickable status bar badge displaying error.svg and warning.svg icons with live counts."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("studioProblemsBadge")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(self.tr("Problems"))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 6, 2)
        layout.setSpacing(4)

        self.error_icon_label = QLabel(self)
        self.error_icon_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self.error_count_label = QLabel("0", self)
        self.error_count_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self.warning_icon_label = QLabel(self)
        self.warning_icon_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self.warning_count_label = QLabel("0", self)
        self.warning_count_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        layout.addWidget(self.error_icon_label)
        layout.addWidget(self.error_count_label)
        layout.addSpacing(6)
        layout.addWidget(self.warning_icon_label)
        layout.addWidget(self.warning_count_label)

        self.refresh_icons()

    def refresh_icons(self) -> None:
        self.error_icon_label.setPixmap(get_icon("error").pixmap(14, 14))
        self.warning_icon_label.setPixmap(get_icon("warning").pixmap(14, 14))

    def update_counts(self, errors: int, warnings: int) -> None:
        self.error_count_label.setText(str(errors))
        self.warning_count_label.setText(str(warnings))

    def text(self) -> str:
        """Return formatted badge text containing error and warning counts."""
        return self.tr("Errors {errors}  Warnings {warnings}").format(
            errors=self.error_count_label.text(), warnings=self.warning_count_label.text()
        )

    def click(self) -> None:
        self.clicked.emit()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class ElidedStatusLabel(QLabel):
    """Status bar label that automatically elides long messages with an ellipsis (...) to prevent overflow."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text: str = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def setText(self, text: str) -> None:
        self._full_text = text
        self.setToolTip(text if len(text) > 30 else "")
        self._update_elided()

    def text(self) -> str:
        return self._full_text

    def clear(self) -> None:
        self._full_text = ""
        self.setToolTip("")
        super().clear()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_elided()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._update_elided()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._update_elided()

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def _update_elided(self) -> None:
        if not self._full_text:
            super().setText("")
            return
        avail_width = max(self.width() - 4, 0)
        if avail_width > 0:
            fm = self.fontMetrics()
            elided = fm.elidedText(self._full_text, Qt.TextElideMode.ElideRight, avail_width)
            super().setText(elided)
        else:
            super().setText("")


class StatusBarManager:
    """Manages status messages, progress indicator, logs button, task monitor, and problems badge."""

    def __init__(self, window: MainWindow, api: StudioAPI) -> None:
        self._window = window
        self._api = api
        self._host = api._host
        self._log_window: QDialog | None = None
        self._task_manager_window: QDialog | None = None
        self._problems_dialog: QDialog | None = None
        self._status_level = "info"
        self._problems: list[Problem] = []
        self._problems_window: ProblemsDialog | None = None
        self._checker = ConstraintChecker(worded=shown)

        self.status_bar = QStatusBar(self._window)
        self._window.setStatusBar(self.status_bar)
        status_bar = self.status_bar

        # 1. Left side widgets (Badges en solda, ardindan anlik mesaj)
        self.problems_badge = ProblemsBadge(self._window)
        self.problems_badge.clicked.connect(self.open_problems_window)
        status_bar.addWidget(self.problems_badge)

        self.error_icon_label = self.problems_badge.error_icon_label
        self.error_count_label = self.problems_badge.error_count_label
        self.warning_icon_label = self.problems_badge.warning_icon_label
        self.warning_count_label = self.problems_badge.warning_count_label

        self.status_label = ElidedStatusLabel(self._window)
        self.status_label.setObjectName("studioStatusMessage")
        status_bar.addWidget(self.status_label, 1)

        # 2. Right side permanent widgets: Progress, Cancel, Command Palette, Tasks, and Log rightmost
        # The task's current step, then Carbon's inline progress bar with its
        # percentage; both keep their width as the step and value change.
        self.progress_bar = ProgressBar(inline=True, size="small", parent=self._window)
        self.progress_bar.setObjectName("studioStatusProgress")
        self.progress_bar.setFixedWidth(PROGRESS_BAR_WIDTH)
        self.progress_bar.hide()
        status_bar.addPermanentWidget(self.progress_bar)

        # How many more tasks run besides the one shown; opens the Task Manager.
        self.more_tasks_button = QToolButton(self._window)
        self.more_tasks_button.setObjectName("studioStatusMoreTasks")
        self.more_tasks_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.more_tasks_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more_tasks_button.setAutoRaise(True)
        self.more_tasks_button.hide()
        self.more_tasks_button.clicked.connect(self.open_task_manager_window)
        status_bar.addPermanentWidget(self.more_tasks_button)

        # Carbon's close glyph as a ghost icon button: cancels the shown task.
        self.cancel_button = QToolButton(self._window)
        self.cancel_button.setObjectName("studioStatusCancelTask")
        set_native_button(self.cancel_button, "close")
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.setAutoRaise(True)
        self.cancel_button.setFixedSize(22, 22)
        self.cancel_button.hide()
        self.cancel_button.clicked.connect(self._on_cancel_task_clicked)
        status_bar.addPermanentWidget(self.cancel_button)

        # Something can be updated; hidden until then.
        self.updates_button = QToolButton(self._window)
        self.updates_button.setObjectName("studioStatusUpdatesButton")
        self.updates_button.setText(translate("StatusBarManager", "Update available"))
        self.updates_button.setIcon(get_icon("renew"))
        self.updates_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.updates_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.updates_button.setAutoRaise(True)
        self.updates_button.hide()
        self.updates_button.clicked.connect(lambda: self._window.update_notifier.open())
        status_bar.addPermanentWidget(self.updates_button)

        self.command_palette_button = QToolButton(self._window)
        self.command_palette_button.setObjectName("studioStatusCommandPaletteButton")
        self.command_palette_button.setIcon(get_icon("command_palette"))
        self.command_palette_button.setToolTip(
            translate("StatusBarManager", "Command Palette (Ctrl+Shift+P)")
        )
        self.command_palette_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.command_palette_button.setAutoRaise(True)
        self.command_palette_button.setFixedSize(22, 22)
        self.command_palette_button.clicked.connect(self.open_command_palette_window)
        status_bar.addPermanentWidget(self.command_palette_button)

        self.tasks_button = QToolButton(self._window)
        self.tasks_button.setObjectName("studioStatusTasksButton")
        self.tasks_button.setIcon(get_icon("task_manager"))
        self.tasks_button.setToolTip(translate("StatusBarManager", "Task Manager"))
        self.tasks_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tasks_button.setAutoRaise(True)
        self.tasks_button.setFixedSize(22, 22)
        self.tasks_button.clicked.connect(self.open_task_manager_window)
        status_bar.addPermanentWidget(self.tasks_button)

        self.log_button = QToolButton(self._window)
        self.log_button.setObjectName("studioStatusLogButton")
        self.log_button.setIcon(get_icon("log"))
        self.log_button.setToolTip(translate("StatusBarManager", "Application logs"))
        self.log_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.log_button.setAutoRaise(True)
        self.log_button.setFixedSize(22, 22)
        self.log_button.clicked.connect(self.open_log_window)
        status_bar.addPermanentWidget(self.log_button)

        self._status_timer = QTimer(self._window)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self.clear_status_message)

        self._host.bind_progress_handler(self.show_progress)
        self._host.bind_status_handler(self.show_status_message)
        self._host.bind_problems_handler(self.evaluate_problems)
        self._api.show_status(translate("StatusBarManager", "Ready"), "info", 0)
        install_log_buffer()

        self._shown_task_id: str | None = None
        self._connect_task_manager()

    def _connect_task_manager(self) -> None:
        tm = self._api.tasks
        for signal in (
            tm.task_started,
            tm.task_progress,
            tm.task_finished,
            tm.task_cancelled,
            tm.task_error,
            tm.tasks_count_changed,
        ):
            signal.connect(lambda *_args: self._show_tasks())

    def _show_tasks(self) -> None:
        """Show the earliest started running task, with how many more run.

        The shown task stays until it ends, whatever the others report; then
        the next earliest takes its place with its own last progress.
        """
        running = [h for h in self._api.tasks.active_tasks if not h.is_cancelled]
        if not running:
            self._shown_task_id = None
            self.cancel_button.hide()
            self.more_tasks_button.hide()
            self._hide_progress()
            return
        shown = next((h for h in running if h.id == self._shown_task_id), None)
        if shown is None:
            shown = min(
                running,
                key=lambda h: (h.started_at is None, h.started_at or 0.0),
            )
        self._shown_task_id = shown.id
        progress = shown.progress
        # The step is listed in the Task Manager; the status bar shows only the bar.
        if progress is not None and progress.total > 0:
            self.progress_bar.setRange(0, progress.total)
            self.progress_bar.setValue(progress.current)
        else:
            self.progress_bar.setRange(0, 0)
        self.progress_bar.show()
        more = len(running) - 1
        self.more_tasks_button.setText(f"+{more}")
        self.more_tasks_button.setToolTip(
            translate("StatusBarManager", "{count} more running: open the Task Manager").format(
                count=more
            )
        )
        self.more_tasks_button.setVisible(more > 0)
        self.cancel_button.setToolTip(
            translate("StatusBarManager", "Cancel {name}").format(name=shown.name)
        )
        self.cancel_button.show()

    def _on_cancel_task_clicked(self) -> None:
        handle = self._api.tasks.get_task(self._shown_task_id or "")
        if handle is None:
            return
        handle.cancel()
        self.show_status_message(
            translate("StatusBarManager", "Cancelled {name}").format(name=handle.name),
            "warning",
            3000,
        )
        self._show_tasks()

    def show_status_message(
        self, message: str, level: str = "info", timeout_ms: int = 5000
    ) -> None:
        self._status_timer.stop()
        self._status_level = level
        self.status_label.setText(message)
        self.refresh_status_color()
        if timeout_ms > 0:
            self._status_timer.start(timeout_ms)

    def show_progress(self, completed: int, total: int, label: str = "") -> None:
        """Show ``completed`` of ``total`` on the bar; ``label`` is not shown here."""
        if total <= 0 or completed >= total:
            self._hide_progress()
            return
        self.progress_bar.setRange(0, total)
        self.progress_bar.setValue(completed)
        self.progress_bar.show()

    def _hide_progress(self) -> None:
        self.progress_bar.hide()

    def clear_status_message(self) -> None:
        self._status_timer.stop()
        self.status_label.clear()

    def refresh_status_color(self) -> None:
        palette = self.status_label.palette()
        palette.setColor(QPalette.ColorRole.WindowText, status_color(self._status_level))
        self.status_label.setPalette(palette)

    def evaluate_problems(self, project: ProjectDocument | None = None) -> list[Problem]:
        """Evaluate project constraints and system/plugin warnings, updating the status bar badge."""
        proj = project or self._api.project
        problems: list[Problem] = []

        if proj is not None:
            # 1. Evaluate project design rules & constraints
            results = self._checker.check_all(proj.data, api=self._api)
            for r in results:
                sev = r.problem_severity
                if sev is not None:
                    msg = r.message or translate(
                        "StatusBarManager", "Rule violated: {expression}"
                    ).format(expression=r.expression)
                    problems.append(
                        Problem(
                            id=r.id,
                            title=r.name,
                            message=msg,
                            severity=sev,
                            source=translate("StatusBarManager", "Constraint"),
                        )
                    )

            if proj.format_warning:
                problems.append(
                    Problem(
                        id="project_format",
                        title=translate("StatusBarManager", "Newer Project Format"),
                        message=proj.format_warning,
                        severity="warning",
                        source=translate("StatusBarManager", "Project"),
                    )
                )

            # 2. Check plugin issues / degraded mode
            if proj.plugin_issues:
                for idx, issue in enumerate(proj.plugin_issues, start=1):
                    problems.append(
                        Problem(
                            id=f"plugin_issue_{idx}",
                            title=translate("StatusBarManager", "Missing or Incompatible Plugin"),
                            message=issue,
                            severity="warning",
                            source=translate("StatusBarManager", "Plugin"),
                        )
                    )

            # 3. Expression evaluation diagnostics
            for idx, diag in enumerate(proj.expression_diagnostics, start=1):
                loc = (
                    f"{diag['component_id']}.{diag['path']}"
                    if diag.get("component_id")
                    else diag.get("path", "")
                )
                severity = diag.get("severity", "error")
                title = (
                    translate("StatusBarManager", "Expression Warning ({place})")
                    if severity == "warning"
                    else translate("StatusBarManager", "Expression Error ({place})")
                ).format(place=loc)
                problems.append(
                    Problem(
                        id=f"expr_error_{idx}",
                        title=title,
                        message=diag["message"],
                        severity=severity,
                        source=translate("StatusBarManager", "Expression"),
                        target=diag.get("component_id") or None,
                    )
                )

        # 4. Plugin-reported runtime problems (e.g. 3D Print generation failures)
        problems.extend(self._api.plugin_problems())

        self._problems = problems
        self._update_problems_badge()
        if self._problems_window is not None:
            self._problems_window.show_problems(problems)
        return problems

    def _update_problems_badge(self) -> None:
        errors = sum(1 for p in self._problems if p.severity == "error")
        warnings = sum(1 for p in self._problems if p.severity == "warning")

        self.problems_badge.refresh_icons()
        self.problems_badge.update_counts(errors, warnings)

        if not self._problems:
            self.problems_badge.setToolTip(
                translate("StatusBarManager", "No problems or rule violations detected")
            )
        else:
            details = "\n".join(
                f"[{shown(p.source)}] {shown(p.title)}: {shown(p.message)}" for p in self._problems
            )
            self.problems_badge.setToolTip(details)

    def open_problems_window(self) -> None:
        """Open the Problems dialog displaying all current problems line by line."""
        self.evaluate_problems()
        if self._problems_window is None:
            self._problems_window = ProblemsDialog(self._problems, self._window, self._api)
        self._problems_window.show()
        self._problems_window.raise_()
        self._problems_window.activateWindow()

    def show_updates(self, details: str | None) -> None:
        """Show the button of the updates, with ``details`` as its tooltip; hide it for None."""
        self.updates_button.setToolTip(details or "")
        self.updates_button.setVisible(details is not None)

    def open_command_palette_window(self) -> None:
        self._window.action_manager.open_command_palette()

    def open_log_window(self) -> None:
        if self._log_window is None:
            from setuav_studio.ui.dialog.log import LogWindow

            self._log_window = LogWindow(self._window)
        self._log_window.show()
        self._log_window.raise_()
        self._log_window.activateWindow()

    def open_task_manager_window(self) -> None:
        if self._task_manager_window is None:
            from setuav_studio.ui.dialog.task_manager import TaskManagerDialog

            self._task_manager_window = TaskManagerDialog(self._api, self._window)
        self._task_manager_window.show()
        self._task_manager_window.raise_()
        self._task_manager_window.activateWindow()


__all__ = ["ElidedStatusLabel", "ProblemsBadge", "StatusBarManager"]
