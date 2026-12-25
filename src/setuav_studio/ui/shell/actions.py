from __future__ import annotations

from typing import TYPE_CHECKING

import shiboken6
from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QDialog, QMenu

from setuav_studio.api import ActionContribution
from setuav_studio.ui.dialog.about import AboutDialog
from setuav_studio.ui.dialog.plugin_manager import PluginManagerDialog
from setuav_studio.ui.dialog.scripts import ManageScriptsDialog, RunScriptDialog
from setuav_studio.ui.language import ENGLISH, QT_TRANSLATE_NOOP, language, shown
from setuav_studio.ui.settings.settings_pages import SettingsDialog, StudioSettings
from setuav_studio.ui.shell.command_palette import CommandPaletteDialog
from setuav_studio.ui.shell.project_controller import keep_typed_text
from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.icons import get_icon

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.plugin import PluginManager
    from setuav_studio.ui.shell.window import MainWindow

translate = QCoreApplication.translate


# The menu of the tools, which plugins name by its English title.
_TOOLS = QT_TRANSLATE_NOOP("Studio", "Tools")


class ActionManager:
    """Manages shell menus, standard actions, themes, and dynamic plugin actions."""

    def __init__(self, window: MainWindow, api: StudioAPI) -> None:
        self._window = window
        self._api = api
        self._host = api._host
        self.menus: dict[str, QMenu] = {}
        self.command_actions: dict[str, QAction] = {}
        self.panel_actions: dict[str, QAction] = {}
        self.plugin_manager: PluginManager | None = None
        self._plugin_manager_dialog: PluginManagerDialog | None = None
        self._command_palette_dialog: CommandPaletteDialog | None = None

        self._setup_menus()

    def _setup_menus(self) -> None:
        menu_bar = self._window.menuBar()

        # File Menu
        self.file_menu = menu_bar.addMenu(translate("ActionManager", "&File"))
        self.menus["file"] = self.file_menu

        self.new_project_action = self.file_menu.addAction(
            get_icon("file_new"), translate("ActionManager", "New Project…")
        )
        self.new_project_action.setShortcut(QKeySequence.StandardKey.New)
        self.new_project_action.triggered.connect(self._window.project_controller.new_project)

        self.open_action = self.file_menu.addAction(
            get_icon("document"), translate("ActionManager", "Open Project…")
        )
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.triggered.connect(self._window.project_controller.open_project_dialog)

        self.recent_menu = QMenu(translate("ActionManager", "Open Recent"), self.file_menu)
        self.recent_menu.setIcon(get_icon("recently-viewed"))
        self.file_menu.addMenu(self.recent_menu)
        self.menus["file/open recent"] = self.recent_menu
        self.file_menu.addSeparator()

        self.save_action = self.file_menu.addAction(
            get_icon("save"), translate("ActionManager", "Save")
        )
        self.save_action.setShortcut(QKeySequence.StandardKey.Save)
        self.save_action.triggered.connect(self._window.project_controller.save_project)

        self.save_as_action = self.file_menu.addAction(
            get_icon("save_as"), translate("ActionManager", "Save As…")
        )
        self.save_as_action.setShortcut(QKeySequence.StandardKey.SaveAs)
        self.save_as_action.triggered.connect(self._window.project_controller.save_project_as)

        self.file_menu.addSeparator()
        self.exit_action = self.file_menu.addAction(
            get_icon("exit"), translate("ActionManager", "Exit")
        )
        self.exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self.exit_action.triggered.connect(self._window.close)

        # Edit Menu
        self.edit_menu = menu_bar.addMenu(translate("ActionManager", "&Edit"))
        self.menus["edit"] = self.edit_menu
        self.undo_action = self.edit_menu.addAction(
            get_icon("undo"), translate("ActionManager", "Undo")
        )
        self.undo_action.setShortcut(QKeySequence.StandardKey.Undo)
        self.undo_action.triggered.connect(self.undo)
        self.undo_action.setEnabled(False)

        self.redo_action = self.edit_menu.addAction(
            get_icon("redo"), translate("ActionManager", "Redo")
        )
        self.redo_action.setShortcuts(QKeySequence.StandardKey.Redo)
        self.redo_action.triggered.connect(self.redo)
        self.redo_action.setEnabled(False)

        self.edit_menu.addSeparator()
        self.settings_action = self.edit_menu.addAction(
            get_icon("settings"), translate("ActionManager", "Settings…")
        )
        self.settings_action.triggered.connect(self.open_settings)

        self.command_actions.update(
            {
                "core.project.new": self.new_project_action,
                "core.project.open": self.open_action,
                "core.project.save": self.save_action,
                "core.project.save-as": self.save_as_action,
                "core.edit.undo": self.undo_action,
                "core.edit.redo": self.redo_action,
                "core.settings.open": self.settings_action,
            }
        )

        # View Menu
        self.view_menu = menu_bar.addMenu(translate("ActionManager", "&View"))
        self.menus["view"] = self.view_menu

        self.command_palette_action = QAction(
            get_icon("command_palette"),
            translate("ActionManager", "Command Palette…"),
            self._window,
        )
        self.command_palette_action.setShortcut("Ctrl+Shift+P")
        self.command_palette_action.triggered.connect(self.open_command_palette)
        self._f1_shortcut = QShortcut(QKeySequence("F1"), self._window)
        self._f1_shortcut.activated.connect(self.open_command_palette)
        self.command_actions["core.command_palette.open"] = self.command_palette_action

        self.populate_view_menu()

        # Tools Menu
        self.tools_menu = menu_bar.addMenu(translate("ActionManager", "&Tools"))
        self.menus["tools"] = self.tools_menu
        self.tools_menu.addAction(self.command_palette_action)
        self.task_manager_action = self.tools_menu.addAction(
            get_icon("task_manager"),
            translate("ActionManager", "Task Manager…"),
            self.open_task_manager,
        )
        self.task_manager_action.setShortcut("Ctrl+T")
        self.command_actions["core.tasks.manage"] = self.task_manager_action
        self.plugin_manager_action = self.tools_menu.addAction(
            get_icon("plugin_manager"),
            translate("ActionManager", "Plugin Manager…"),
            self.open_plugin_manager,
        )
        self.plugin_manager_action.setShortcut("Ctrl+P")
        self.plugin_manager_action.setEnabled(False)
        self.command_actions["core.plugins.manage"] = self.plugin_manager_action
        self.tools_menu.addSeparator()
        self.run_script_action = self.tools_menu.addAction(
            get_icon("play"), translate("ActionManager", "Run Script…"), self.open_run_script
        )
        self.command_actions["core.scripts.run"] = self.run_script_action
        self.manage_scripts_action = self.tools_menu.addAction(
            get_icon("script"),
            translate("ActionManager", "Manage Scripts…"),
            self.open_manage_scripts,
        )
        self.command_actions["core.scripts.manage"] = self.manage_scripts_action

        # Help Menu
        self.help_menu = menu_bar.addMenu(translate("ActionManager", "&Help"))
        self.menus["help"] = self.help_menu
        self.updates_action = self.help_menu.addAction(
            get_icon("renew"),
            translate("ActionManager", "Check for Updates…"),
            self.check_for_updates,
        )
        self.command_actions["core.help.updates"] = self.updates_action
        self.about_action = self.help_menu.addAction(
            get_icon("information"), translate("ActionManager", "About")
        )
        self.about_action.triggered.connect(self.open_about)
        self.command_actions["core.help.about"] = self.about_action

        self._host.undo_stack.changed.connect(self.sync_undo_actions)

        self.update_recent_menu()
        self.update_actions()

    def update_all_icons(self) -> None:
        self.new_project_action.setIcon(get_icon("file_new"))
        self.open_action.setIcon(get_icon("document"))
        self.recent_menu.setIcon(get_icon("recently-viewed"))
        self.save_action.setIcon(get_icon("save"))
        self.save_as_action.setIcon(get_icon("save_as"))
        self.exit_action.setIcon(get_icon("exit"))
        self.undo_action.setIcon(get_icon("undo"))
        self.redo_action.setIcon(get_icon("redo"))
        self.settings_action.setIcon(get_icon("settings"))
        self.command_palette_action.setIcon(get_icon("command_palette"))
        self.task_manager_action.setIcon(get_icon("task_manager"))
        self.plugin_manager_action.setIcon(get_icon("plugin_manager"))
        self.run_script_action.setIcon(get_icon("play"))
        self.manage_scripts_action.setIcon(get_icon("script"))
        self.updates_action.setIcon(get_icon("renew"))
        self.about_action.setIcon(get_icon("information"))
        self._window.status_manager.log_button.setIcon(get_icon("log"))
        self._window.status_manager.tasks_button.setIcon(get_icon("task_manager"))
        self._window.status_manager.command_palette_button.setIcon(get_icon("command_palette"))
        self._window.status_manager.problems_badge.refresh_icons()
        self._window.toolbar_manager.update_toolbar_contribution_icons()

    def populate_view_menu(self) -> None:
        self.view_menu.clear()
        for old_theme_menu in self.view_menu.findChildren(QMenu):
            old_theme_menu.deleteLater()  # clear() leaves submenus

        for cid in (*self._window._view_panels, *self._window._panels):
            action = self.panel_actions.get(cid)
            if action is not None:
                self.sync_panel_action(cid)
                self.view_menu.addAction(action)

        self.view_menu.addSeparator()
        theme_menu = self.view_menu.addMenu(translate("ActionManager", "Theme"))
        theme_menu.setIcon(get_icon("color-palette"))
        current = carbon.current_theme()
        for theme, name in carbon.theme_names().items():
            theme_action = theme_menu.addAction(name)
            theme_action.setCheckable(True)
            theme_action.setChecked(theme == current)
            theme_action.triggered.connect(
                lambda _checked=False, value=theme: self.switch_theme(value)
            )

        self.view_menu.addSeparator()
        reset_layout_action = self.view_menu.addAction(
            get_icon("reset"), translate("ActionManager", "Reset Layout")
        )
        reset_layout_action.triggered.connect(self._window.layout_manager.reset_layout)

    def switch_theme(self, theme: str) -> None:
        """Show Studio in the Carbon ``theme`` now and remember it."""
        from dataclasses import replace

        from setuav_studio.ui.style.theme import apply_theme

        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, theme)
            self.update_all_icons()
        settings = StudioSettings.load()
        if settings.theme != theme:
            replace(settings, theme=theme).save()
        self.populate_view_menu()

    def update_view_menu(self) -> None:
        self.populate_view_menu()

    def update_panel_action_icon(self, panel_id: str) -> None:
        action = self.panel_actions.get(panel_id)
        if action is not None:
            action.setIcon(get_icon("checkbox--checked" if action.isChecked() else "checkbox"))

    def sync_panel_action(self, panel_id: str) -> None:
        action = self.panel_actions.get(panel_id)
        if action is None or not shiboken6.isValid(action):
            return
        if panel_id in self._window._view_panels:
            shown = self._window.view_area.has_view(panel_id)
        elif panel_id in self._window._panels:
            shown = not self._window._panels[panel_id][1].isHidden()
        else:
            return
        was_blocked = action.blockSignals(True)
        try:
            action.setChecked(shown)
        finally:
            action.blockSignals(was_blocked)
        self.update_panel_action_icon(panel_id)

    def update_actions(self) -> None:
        has_project = self._window.project_controller.project is not None
        self.save_action.setEnabled(has_project)
        self.save_as_action.setEnabled(has_project)
        self._window.toolbar_manager.update_toolbar_states()

    def undo(self) -> None:
        """Undo the last edit: the text being typed in a field, when there is some."""
        keep_typed_text()
        self._api.undo()

    def redo(self) -> None:
        keep_typed_text()
        self._api.redo()

    def sync_undo_actions(self) -> None:
        """Enable and name Undo and Redo after the steps they take."""
        stack = self._host.undo_stack
        idle = self._api.running_script is None
        if shiboken6.isValid(self.undo_action):
            self.undo_action.setEnabled(stack.can_undo and idle)
            self.undo_action.setText(
                translate("ActionManager", "Undo {step}").format(step=step)
                if (step := stack.undo_text) and language() == ENGLISH
                else translate("ActionManager", "Undo")
            )
        if shiboken6.isValid(self.redo_action):
            self.redo_action.setEnabled(stack.can_redo and idle)
            self.redo_action.setText(
                translate("ActionManager", "Redo {step}").format(step=step)
                if (step := stack.redo_text) and language() == ENGLISH
                else translate("ActionManager", "Redo")
            )

    def update_recent_menu(self) -> None:
        if not shiboken6.isValid(self.recent_menu):
            return
        self.recent_menu.clear()
        recent = self._window.project_controller.recent_projects()
        if not recent:
            empty_action = self.recent_menu.addAction(
                translate("ActionManager", "No Recent Projects")
            )
            empty_action.setEnabled(False)
            return
        for path in recent:
            action = self.recent_menu.addAction(path)
            action.triggered.connect(
                lambda _checked=False, val=path: self._window.project_controller.open_project(val)
            )
        self.recent_menu.addSeparator()
        clear_action = self.recent_menu.addAction(
            translate("ActionManager", "Clear Recent Projects")
        )
        clear_action.triggered.connect(self._window.project_controller.clear_recent_projects)

    def open_settings(self) -> None:
        previous = StudioSettings.load()
        dialog = SettingsDialog(
            previous,
            self._window,
            pages=self._api.ui._host.settings_pages(),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        values.save()
        if values.theme != carbon.current_theme():
            self.switch_theme(values.theme)
        dialog.apply_plugin_pages()
        dialog.apply_units()
        self._window.project_controller.trim_recent_projects(values.recent_project_limit)
        self.update_recent_menu()

    def open_command_palette(self) -> None:
        if self._command_palette_dialog is None:
            self._command_palette_dialog = CommandPaletteDialog(self._window, self._api)
        self._command_palette_dialog.populate_and_show(self)

    def check_for_updates(self) -> None:
        self._window.update_notifier.check()

    def open_about(self) -> None:
        AboutDialog(self._window).exec()

    def open_task_manager(self) -> None:
        self._window.status_manager.open_task_manager_window()

    def open_run_script(self) -> None:
        """Run one of the registered scripts, chosen from their table."""
        dialog = RunScriptDialog(self._api, self._window)
        script = dialog.script() if dialog.exec() == QDialog.DialogCode.Accepted else None
        dialog.deleteLater()
        if script is not None:
            self._window.script_views.run(script)

    def open_manage_scripts(self) -> None:
        """Show the registered scripts, and open the one to edit."""
        dialog = ManageScriptsDialog(self._api, self._window)
        script = dialog.script() if dialog.exec() == QDialog.DialogCode.Accepted else None
        dialog.deleteLater()
        # Without a project nothing else tells of one that was removed.
        self._window.script_views.sync()
        if script is not None:
            self._window.script_views.edit(script)

    def bind_plugin_manager(self, manager: PluginManager) -> None:
        self.plugin_manager = manager
        self.plugin_manager_action.setEnabled(True)

    def open_plugin_manager(self) -> None:
        self.install_plugins()

    def install_plugins(self, *requirements: str) -> None:
        """Show the Plugin Manager, installing ``requirements`` in it if any are given."""
        if self.plugin_manager is None:
            return
        if self._plugin_manager_dialog is None:
            self._plugin_manager_dialog = PluginManagerDialog(self.plugin_manager, self._window)
        self._plugin_manager_dialog.refresh(self._window.update_notifier.newer_plugins())
        if requirements and not self._plugin_manager_dialog.busy:
            self._plugin_manager_dialog.install(*requirements)
        self._plugin_manager_dialog.exec()
        self._window.update_notifier.refresh()

    def register_action(self, contribution: ActionContribution) -> None:
        parts = [p.strip().replace("&", "") for p in contribution.menu.split("/") if p.strip()]
        if not parts:
            parts = [_TOOLS]

        path_key = parts[0].lower()
        current_menu = self._live_menu(path_key)
        if current_menu is None:
            current_menu = self._window.menuBar().addMenu(f"&{shown(parts[0])}")
            self.menus[path_key] = current_menu
        for name in parts[1:]:
            path_key = f"{path_key}/{name.lower()}"
            menu = self._live_menu(path_key)
            if menu is None:
                menu = QMenu(f"&{shown(name)}", current_menu)
                current_menu.addMenu(menu)
                self.menus[path_key] = menu
            current_menu = menu

        icon = get_icon(contribution.icon) if contribution.icon else None
        if icon is not None and not icon.isNull():
            action = current_menu.addAction(icon, contribution.title)
        else:
            action = current_menu.addAction(contribution.title)

        if contribution.shortcut:
            action.setShortcut(QKeySequence(contribution.shortcut))

        cb = contribution.callback
        action.triggered.connect(lambda _checked=False, callback=cb: callback())

    def _live_menu(self, path_key: str) -> QMenu | None:
        menu = self.menus.get(path_key)
        return menu if menu is not None and shiboken6.isValid(menu) else None

    def unregister_action(self, menu_path: str, title: str) -> None:

        parts = [p.strip().replace("&", "") for p in menu_path.split("/") if p.strip()]
        if not parts:
            parts = [_TOOLS]
        path_key = ""
        for name in parts:
            path_key = f"{path_key}/{name.lower()}" if path_key else name.lower()
        menu = self.menus.get(path_key)
        if menu is None or not shiboken6.isValid(menu):
            return
        for action in menu.actions():
            if action.text() == title:
                menu.removeAction(action)
                break

        for index in range(len(parts), 1, -1):
            child_key = "/".join(part.lower() for part in parts[:index])
            child = self.menus.get(child_key)
            if child is None or not shiboken6.isValid(child) or child.actions():
                break
            parent_key = "/".join(part.lower() for part in parts[: index - 1])
            parent = self.menus.get(parent_key)
            if parent is not None and shiboken6.isValid(parent):
                parent.removeAction(child.menuAction())
            self.menus.pop(child_key, None)
            child.deleteLater()


__all__ = ["ActionManager"]
