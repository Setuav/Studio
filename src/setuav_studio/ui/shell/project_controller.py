from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import shiboken6
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog

from setuav_studio.api.events import StudioEvents
from setuav_studio.project import (
    ProjectDocument,
    ProjectOpenError,
    ProjectSaveError,
    create_project,
    open_project,
    save_project,
)
from setuav_studio.project.validation import validate_project
from setuav_studio.settings import load_settings, remove_settings, save_settings
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.settings.settings_pages import StudioSettings

from .recovery import RecoveryFile, left_over, read_recovery
from .validation import (
    _append_entity_changes,
    _items_by_id,
    apply_runtime_validation,
)

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

    from .window import MainWindow

logger = logging.getLogger(__name__)

_RECOVERY_INTERVAL_MS = 2 * 60 * 1000


class ProjectController:
    """Manages project file operations, document lifecycle, and unsaved changes."""

    def __init__(self, window: MainWindow, api: StudioAPI) -> None:
        self._window = window
        self._api = api
        self._host = api._host
        self.project: ProjectDocument | None = None
        # Whether the status bar shows that the open project lacks plugins.
        self._showing_degraded = False
        api.subscribe(StudioEvents.PLUGINS_CHANGED, self._on_plugins_changed)
        self._recovery = RecoveryFile()
        self._recovery_timer = QTimer(window)
        self._recovery_timer.timeout.connect(self.update_recovery)
        self._recovery_timer.start(_RECOVERY_INTERVAL_MS)

    def new_project(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(
            self._window,
            "New Setuav Project",
            "Untitled.suav",
            "Setuav Project (*.suav)",
        )
        if not path or not self.confirm_project_close():
            return False
        if not Path(path).suffix:
            path = f"{path}.suav"

        try:
            doc = create_project(path)
            save_project(doc)
        except ProjectSaveError as exc:
            MessageDialog.critical(self._window, "Cannot Create Project", str(exc))
            return False
        return self.activate_project(doc, confirm_close=False)

    def open_project_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self._window,
            "Open Setuav Project",
            "",
            "Setuav Project (*.suav);;All Files (*)",
        )
        if path:
            self.open_project(path)

    def open_project(self, path: str) -> bool:
        try:
            doc = open_project(path, recompute=False)
        except ProjectOpenError as exc:
            MessageDialog.critical(self._window, "Cannot Open Project", str(exc))
            return False
        return self.activate_project(doc)

    def new_untitled_project(self) -> bool:
        doc = create_project("Untitled.suav")
        doc.modified = False
        doc.untitled = True
        return self.activate_project(doc, confirm_close=False)

    def open_last_project(self) -> bool:
        recent = self.recent_projects()
        if recent:
            return bool(self.open_project(recent[0]))
        return False

    def update_recovery(self) -> None:
        """Keep the project's unsaved changes for after a crash; drop what was kept
        when it has none."""
        project = self.project
        if project is not None and project.modified and not project.read_only:
            self._recovery.keep(project)
        else:
            self._recovery.clear()

    def offer_recovery(self) -> bool:
        """Offer to go on with the unsaved project of a Studio that crashed; return
        whether one was opened."""
        recover = MessageDialog.StandardButton.Yes
        delete = MessageDialog.StandardButton.Discard
        later = MessageDialog.StandardButton.Cancel
        for path in left_over():
            kept_at = datetime.fromtimestamp(path.stat().st_mtime)
            try:
                project = read_recovery(path)
            except ProjectOpenError as exc:
                unread = path.replace(path.with_suffix(".bad"))
                MessageDialog.critical(
                    self._window, "Cannot Recover Project", f"{exc}\n\nIt is kept as {unread}."
                )
                continue
            answer = MessageDialog.question(
                self._window,
                "Recover Project",
                f"Studio did not close normally. Recover the unsaved changes of "
                f"'{project.name}' from {kept_at:%Y-%m-%d %H:%M}?",
                buttons=recover | delete | later,
                default_button=recover,
                button_labels={recover: "Recover", delete: "Delete", later: "Later"},
            )
            if answer == delete:
                path.unlink()
            elif answer == recover and self.activate_project(project, confirm_close=False):
                self._host.mark_project_changed()
                self.update_recovery()
                path.unlink()
                return True
        return False

    def activate_project(self, project: ProjectDocument, *, confirm_close: bool = True) -> bool:
        if project.untitled:
            project.read_only = False
            validation_issues = []
        else:
            validation_issues = validate_project(project.data)
            settings = StudioSettings.load()
            decision = apply_runtime_validation(
                project,
                validation_issues,
                settings.validation_strictness,
                parent=self._window,
            )
            if decision == "cancel":
                return False

        if confirm_close and not self.confirm_project_close():
            return False

        old_project = self.project
        if old_project is not None and old_project is not project:
            self._api.publish(StudioEvents.PROJECT_CLOSED, old_project)

        self.project = project
        project.plugin_issues = self._host.check_project_requirements(project.data)
        self._host.set_project(project)
        if not project.untitled:
            self.add_recent_project(project.path)
        self.update_window_title()
        self.update_recovery()
        self._window.action_manager.update_actions()

        if project.read_only and validation_issues:
            self._api.show_status(
                f"Project opened read-only: {len(validation_issues)} validation issue(s)",
                "warning",
                8000,
            )
        self._window.status_manager.evaluate_problems(project)
        if project.format_warning:
            self._api.show_status(project.format_warning, "warning", 0)
        elif self._api.expression_diagnostics:
            self._host.show_expression_diagnostics()
        elif project.degraded:
            self._show_degraded(project)
        elif project.untitled:
            self._api.show_status("New project ready", "info", 4000)
        elif not project.read_only:
            self._api.show_status(f"Project opened: {project.name}", "info", 4000)
        self._offer_missing_plugins(project)
        return True

    def _show_degraded(self, project: ProjectDocument) -> None:
        self._api.show_status("Degraded mode — " + "; ".join(project.plugin_issues), "warning", 0)
        self._showing_degraded = True

    def _on_plugins_changed(self, project: ProjectDocument) -> None:
        """Keep the status bar's word on the project's missing plugins current."""
        if project is not self.project:
            return
        if project.degraded:
            self._show_degraded(project)
        elif self._showing_degraded:
            self._showing_degraded = False
            self._api.show_status("The project has the plugins it needs.", "success", 4000)

    def _offer_missing_plugins(self, project: ProjectDocument) -> None:
        """Offer to install the plugins ``project`` needs that Studio has not found."""
        actions = self._window.action_manager
        manager = actions.plugin_manager
        if manager is None:
            return
        requirements = manager.missing_project_plugins(project.data)
        if not requirements:
            return
        install = MessageDialog.StandardButton.Yes
        answer = MessageDialog.question(
            self._window,
            "Install Plugins",
            f"{project.name} uses plugins that are not installed: {', '.join(requirements)}."
            " Install them?",
            default_button=install,
            button_labels={install: "Install"},
        )
        if answer == install:
            actions.install_plugins(*requirements)

    def save_project(self) -> bool:
        if self.project is None:
            return False
        if self.project.untitled:
            return self.save_project_as()
        try:
            save_project(self.project, api=self._api)
        except ProjectSaveError as exc:
            MessageDialog.critical(self._window, "Cannot Save Project", str(exc))
            return False
        self._host.mark_project_saved()
        self.update_recovery()
        self.add_recent_project(self.project.path)
        self.update_window_title()
        self._api.show_status("Project saved", "success", 3000)
        return True

    def save_project_as(self) -> bool:
        if self.project is None:
            return False
        initial_path = str(self.project.path)
        path, _ = QFileDialog.getSaveFileName(
            self._window,
            "Save Setuav Project As",
            initial_path,
            "Setuav Project (*.suav)",
        )
        if not path:
            return False
        if not Path(path).suffix:
            path = f"{path}.suav"
        try:
            save_project(self.project, path, api=self._api)
        except ProjectSaveError as exc:
            MessageDialog.critical(self._window, "Cannot Save Project", str(exc))
            return False
        self.project.untitled = False
        self._host.mark_project_saved()
        self.update_recovery()
        self.add_recent_project(self.project.path)
        self.update_window_title()
        return True

    def collect_unsaved_changes(self) -> list[str]:
        if self.project is None:
            return []

        changes: list[str] = []
        disk_data: dict[str, Any] = {}
        if not self.project.untitled and self.project.path.exists():
            try:
                disk_data = open_project(self.project.path, recompute=False).data
            except ProjectOpenError as exc:
                logger.warning("Saved project could not be read for comparison: %s", exc)
                return changes

        curr_data = self.project.data
        for key, entity_name in (
            ("components", "Component"),
            ("records", "Record"),
            ("parameters", "Parameter"),
            ("solver_configs", "Analysis"),
            ("solver_results", "Analysis Result"),
            ("outputs", "Output"),
            ("scripts", "Script"),
            ("script_results", "Script Result"),
        ):
            _append_entity_changes(
                changes, _items_by_id(disk_data, key), _items_by_id(curr_data, key), entity_name
            )
        return changes

    def confirm_project_close(self) -> bool:
        if self.project is None or not self.project.modified:
            return True

        unsaved_items = self.collect_unsaved_changes()
        proj_name = self.project.name

        if unsaved_items:
            bullet_list = "\n".join(f"  • {item}" for item in unsaved_items[:8])
            if len(unsaved_items) > 8:
                bullet_list += f"\n  • ... and {len(unsaved_items) - 8} more unsaved items"
            prompt_text = (
                f"Project '{proj_name}' contains the following unsaved changes:\n\n"
                f"{bullet_list}\n\n"
                f"Do you want to save your changes before closing?"
            )
        else:
            prompt_text = f"Save changes to project '{proj_name}' before closing?"

        answer = MessageDialog.question(
            self._window,
            "Unsaved Changes",
            prompt_text,
            buttons=(
                MessageDialog.StandardButton.Save
                | MessageDialog.StandardButton.Discard
                | MessageDialog.StandardButton.Cancel
            ),
            default_button=MessageDialog.StandardButton.Save,
            button_labels={MessageDialog.StandardButton.Discard: "Close without Saving"},
        )
        if answer == MessageDialog.StandardButton.Save:
            return self.save_project()
        return answer == MessageDialog.StandardButton.Discard

    def update_window_title(self) -> None:
        if not shiboken6.isValid(self._window):
            return
        if self.project is None:
            self._window.setWindowTitle("Setuav Studio")
            return
        name = self.project.name
        modified = "*" if self.project.modified else ""
        self._window.setWindowTitle(f"{name}{modified} — Setuav Studio")

    def recent_projects(self) -> list[str]:
        value = load_settings().get("recent_projects", [])
        if isinstance(value, str):
            return [value] if value else []
        if not isinstance(value, list):
            return []
        return [path for path in value if isinstance(path, str) and path]

    def add_recent_project(self, path: Path) -> None:
        path_text = str(path)
        recent = [item for item in self.recent_projects() if item != path_text]
        recent.insert(0, path_text)
        limit = StudioSettings.load().recent_project_limit
        save_settings({"recent_projects": recent[:limit]})
        self._window.action_manager.update_recent_menu()

    def clear_recent_projects(self) -> None:
        remove_settings("recent_projects")
        self._window.action_manager.update_recent_menu()

    def trim_recent_projects(self, limit: int) -> None:
        save_settings({"recent_projects": self.recent_projects()[:limit]})


__all__ = ["ProjectController"]
