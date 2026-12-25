"""The Plugin Manager: the plugins, their state, and installing, updating and removing them."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from packaging.utils import canonicalize_name
from packaging.version import Version
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.plugin import PluginInfo, PluginManager, PluginSource
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.language import QT_TRANSLATE_NOOP
from setuav_studio.ui.style.carbon import PADDING
from setuav_studio.ui.style.theme import table_header_height, table_row_height
from setuav_studio.ui.widget.button import set_native_button
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.window_frame import (
    apply_window_frame,
    set_dialog_body,
    size_prompt_dialog,
    size_tool_dialog,
)

_SOURCES = {
    PluginSource.BUILT_IN: QT_TRANSLATE_NOOP("PluginManagerDialog", "Built-in"),
    PluginSource.INSTALLED: QT_TRANSLATE_NOOP("PluginManagerDialog", "Installed"),
    PluginSource.ENVIRONMENT: QT_TRANSLATE_NOOP("PluginManagerDialog", "Environment"),
    PluginSource.DEVELOPMENT: QT_TRANSLATE_NOOP("PluginManagerDialog", "Development"),
}
_STATES = {
    "active": QT_TRANSLATE_NOOP("PluginManagerDialog", "Active"),
    "disabled": QT_TRANSLATE_NOOP("PluginManagerDialog", "Disabled"),
    "failed": QT_TRANSLATE_NOOP("PluginManagerDialog", "Failed"),
    "incompatible": QT_TRANSLATE_NOOP("PluginManagerDialog", "Incompatible"),
}


class PluginManagerDialog(QDialog):
    """List the plugins, enable or disable them, and install, update or remove packages.

    Installs, updates and removals run as background tasks; the dialog's
    buttons wait while one runs.
    """

    def __init__(self, manager: PluginManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._manager = manager
        self._busy = False
        self._newer: dict[str, str] = {}
        self.setObjectName("pluginManagerDialog")
        self.setWindowTitle(self.tr("Plugin Manager"))
        apply_window_frame(self)
        size_tool_dialog(self)

        layout = QVBoxLayout(self)
        set_dialog_body(layout)

        plugins_title = SectionTitle(self.tr("Plugins"), self)
        self._rescan = QToolButton(self)
        set_native_button(self._rescan, "renew")
        self._rescan.setAutoRaise(True)
        self._rescan.setToolTip(self.tr("Search for plugins again"))
        self._remove = QToolButton(self)
        set_native_button(self._remove, "trash-can")
        self._remove.setAutoRaise(True)
        self._remove.setToolTip(self.tr("Remove the selected installed plugin"))
        plugins_title.add_action(self._rescan)
        plugins_title.add_action(self._remove)
        layout.addWidget(plugins_title)

        self._plugins = QTreeWidget(self)
        self._plugins.setHeaderLabels(
            [
                self.tr("Enabled"),
                self.tr("Plugin"),
                self.tr("Version"),
                self.tr("Source"),
                self.tr("Status"),
            ]
        )
        self._plugins.setRootIsDecorated(False)
        self._plugins.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        header = self._plugins.header()
        header.setStretchLastSection(False)
        for column in (0, 2, 3, 4):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self._plugins, 1)

        # Plugin projects loaded from their source: one row per folder, hidden
        # while there is none.
        layout.addWidget(SectionTitle(self.tr("Development Folders"), self))
        folders_layout = QHBoxLayout()
        self._development_folders_table = QTableWidget(self)
        table = self._development_folders_table
        table.setColumnCount(2)
        table.setHorizontalHeaderLabels([self.tr("Folder Path"), self.tr("Status")])
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(table_row_height())
        table.horizontalHeader().setFixedHeight(table_header_height())
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        folders_layout.addWidget(table)

        folder_buttons = QVBoxLayout()
        self._add_folder_btn = QPushButton(self.tr("Add Folder…"), self)
        self._remove_folder_btn = QPushButton(self.tr("Remove Folder"), self)
        folder_buttons.addWidget(self._add_folder_btn)
        folder_buttons.addWidget(self._remove_folder_btn)
        folder_buttons.addStretch()
        folders_layout.addLayout(folder_buttons)
        layout.addLayout(folders_layout)

        # Shown only while discovery or activation reported an issue.
        self._issues_title = SectionTitle(self.tr("Issues"), self)
        layout.addWidget(self._issues_title)
        self._issues = QListWidget(self)
        self._issues.setAlternatingRowColors(True)
        layout.addWidget(self._issues)

        # What runs in the background, shown only while something does.
        self._activity = QLabel(self)
        self._activity.setVisible(False)
        layout.addWidget(self._activity)

        # A Carbon footer holds at most three buttons.
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        self._update = QPushButton(self.tr("Update Plugins"), self)
        self._install = QPushButton(self.tr("Install Plugin…"), self)
        actions.addButton(self._update, QDialogButtonBox.ButtonRole.ActionRole)
        actions.addButton(self._install, QDialogButtonBox.ButtonRole.ActionRole)
        actions.rejected.connect(self.reject)
        self._close = actions.button(QDialogButtonBox.StandardButton.Close)
        layout.addWidget(actions)

        self._rescan.clicked.connect(self._discover_plugins)
        self._remove.clicked.connect(self._remove_selected)
        self._install.clicked.connect(self._ask_install)
        self._update.clicked.connect(self._update_plugins)
        self._plugins.itemSelectionChanged.connect(self._refresh_buttons)
        self._add_folder_btn.clicked.connect(self._add_development_folder)
        self._remove_folder_btn.clicked.connect(self._remove_development_folder)

        self._refresh_plugins()

    def refresh(self, newer: Mapping[str, str]) -> None:
        """Show the current state, with the ``newer`` versions known by package name."""
        self._newer = dict(newer)
        self._refresh_plugins()

    @property
    def busy(self) -> bool:
        """Whether an install, update or removal is running."""
        return self._busy

    def install(self, *requirements: str) -> None:
        """Install ``requirements`` in the background, then activate what they bring.

        Does nothing while another change runs.
        """
        if self._busy:
            return

        def install() -> tuple[str, list[str]]:
            names = self._manager.environment.install(*requirements)
            return self.tr("Installed {names}.").format(names=", ".join(names)), names

        self._change(self.tr("Installing {names}…").format(names=", ".join(requirements)), install)

    def reject(self) -> None:
        """Close, unless a change is running: it reports to this dialog when it ends."""
        if not self._busy:
            super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._busy:
            event.ignore()
            return
        super().closeEvent(event)

    def _discover_plugins(self) -> None:
        self._manager.discover()
        self._refresh_plugins()

    def _ask_install(self) -> None:
        dialog = InstallPluginDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.requirement:
            self.install(dialog.requirement)

    def _update_plugins(self) -> None:
        if self._used_by_a_task():
            return
        environment = self._manager.environment
        before = environment.state()

        def update() -> tuple[str, list[str]]:
            environment.update()
            updated = [
                f"{package.name} {package.version}"
                for package in environment.packages()
                if package.requested and package.version != before[package.name].version
            ]
            if not updated:
                return self.tr("The plugins are up to date."), []
            return self.tr("Updated to {names}.").format(names=", ".join(updated)), []

        self._change(self.tr("Updating plugins…"), update)

    def _remove_selected(self) -> None:
        package = self._selected_package()
        if package is None or self._used_by_a_task():
            return
        answer = MessageDialog.question(
            self,
            self.tr("Remove Plugin"),
            self.tr("Remove {package} and the packages only it needs?").format(package=package),
        )
        if answer != MessageDialog.StandardButton.Yes:
            return
        try:
            self._manager.release_package(package)
        except ValueError as exc:
            MessageDialog.critical(self, self.tr("Remove Plugin"), str(exc))
            return

        def remove() -> tuple[str, list[str]]:
            self._manager.environment.remove(package)
            return self.tr("Removed {package}.").format(package=package), []

        self._change(
            self.tr("Removing {package}…").format(package=package),
            remove,
            undo=self._manager.discover,
        )

    def _used_by_a_task(self) -> bool:
        """Whether a task runs, which may use the plugins; the user is told to wait for it."""
        running = [t.name for t in self._manager.api.tasks.active_tasks if not t.is_cancelled]
        if running:
            MessageDialog.information(
                self,
                self.tr("Plugin Manager"),
                self.tr("Change the plugins when this has ended: {tasks}.").format(
                    tasks=", ".join(running)
                ),
            )
        return bool(running)

    def _change(
        self,
        activity: str,
        work: Callable[[], tuple[str, list[str]]],
        *,
        undo: Callable[[], object] | None = None,
    ) -> None:
        """Change the installed packages with ``work`` as a background task, the buttons
        waiting, and load what changed.

        ``work`` returns what to tell the user, and the packages it installed
        again, whose files may differ under the same version. ``undo`` restores
        the plugins when it fails.
        """
        before = self._manager.environment.state()
        known = set(self._manager.load_issues)
        self._set_busy(activity)

        def finished(result: tuple[str, list[str]]) -> None:
            message, again = result
            if not self._manager.load_changes(before, again):
                restart = self.tr("Restart Setuav Studio to load the new versions.")
                message = f"{message} {restart}"
            new_issues = [i for i in self._manager.load_issues if i not in known]
            self._set_busy(None)
            self._refresh_plugins()
            if not new_issues:
                MessageDialog.information(self, self.tr("Plugin Manager"), message)
                return
            details = "\n".join(f"{issue.source}: {issue.message}" for issue in new_issues)
            MessageDialog.warning(
                self,
                self.tr("Plugin Manager"),
                self.tr("{message} Some did not start:\n{details}").format(
                    message=message, details=details
                ),
            )

        def failed(error: Exception) -> None:
            if undo is not None:
                undo()
            self._set_busy(None)
            self._refresh_plugins()
            MessageDialog.critical(self, self.tr("Plugin Manager"), str(error))

        self._manager.api.tasks.submit(
            activity.rstrip("…"),
            lambda _token: work(),
            on_finished=finished,
            on_error=failed,
        )

    def _set_busy(self, activity: str | None) -> None:
        self._busy = activity is not None
        self._activity.setText(activity or "")
        self._activity.setVisible(self._busy)
        self._refresh_buttons()

    def _selected_package(self) -> str | None:
        """The installed package of the selected plugin, None for any other plugin."""
        items = self._plugins.selectedItems()
        if not items:
            return None
        return self._manager.installed_package(items[0].data(1, Qt.ItemDataRole.UserRole))

    def _refresh_buttons(self) -> None:
        idle = not self._busy
        self._install.setEnabled(idle)
        self._update.setEnabled(idle and bool(self._manager.environment.requested()))
        self._remove.setEnabled(idle and self._selected_package() is not None)
        self._rescan.setEnabled(idle)
        self._close.setEnabled(idle)
        self._add_folder_btn.setEnabled(idle)
        self._remove_folder_btn.setEnabled(idle and bool(self._manager.development_folders))
        # The check boxes and the selection wait too.
        self._plugins.setEnabled(idle)

    def _add_development_folder(self) -> None:
        folder_path = QFileDialog.getExistingDirectory(
            self,
            self.tr("Select Plugin Project Folder"),
            "",
            QFileDialog.Option.ShowDirsOnly,
        )
        if folder_path and self._manager.add_development_folder(folder_path):
            self._discover_plugins()

    def _remove_development_folder(self) -> None:
        row = self._development_folders_table.currentRow()
        item = self._development_folders_table.item(row, 0) if row >= 0 else None
        if item is None:
            return
        try:
            removed = self._manager.remove_development_folder(item.text())
        except ValueError as exc:
            MessageDialog.critical(self, self.tr("Remove Folder"), str(exc))
            return
        if removed:
            self._discover_plugins()

    def _refresh_plugins(self) -> None:
        self._plugins.clear()
        for plugin in self._manager.known_plugins:
            info = self._manager.info(plugin.id)
            incompatibility = self._manager.incompatibility(plugin.id)
            status = self._manager.status(plugin.id)
            version = self._version_text(info)
            source = self.tr(_SOURCES[info.source]) if info is not None else "—"
            item = QTreeWidgetItem(["", plugin.id, version, source, self.tr(_STATES[status])])
            reasons = [i.message for i in self._manager.load_issues if i.source == plugin.id]
            if incompatibility or reasons:
                item.setToolTip(4, incompatibility or "\n".join(reasons))
            requires = [str(dep) for dep in getattr(plugin, "requires", ()) or ()]
            if requires:
                item.setToolTip(1, self.tr("Requires {names}").format(names=", ".join(requires)))
            item.setData(1, Qt.ItemDataRole.UserRole, plugin.id)
            self._plugins.addTopLevelItem(item)

            toggle = QCheckBox(self._plugins)
            toggle.setObjectName(f"pluginEnabled_{plugin.id.replace('.', '_').replace(':', '_')}")
            toggle.setAccessibleName(self.tr("Enable {plugin}").format(plugin=plugin.id))
            toggle.setToolTip(self.tr("Enable or disable {plugin}").format(plugin=plugin.id))
            toggle.setChecked(self._manager.is_active(plugin.id))
            toggle.setEnabled(not incompatibility)
            toggle.toggled.connect(
                lambda enabled, plugin_id=plugin.id: self._toggle_plugin(plugin_id, enabled)
            )
            # The check box sits at the cell's 16 px padding, under its header label.
            cell = QWidget(self._plugins)
            cell_layout = QHBoxLayout(cell)
            cell_layout.setContentsMargins(PADDING, 0, 0, 0)
            cell_layout.addWidget(toggle)
            self._plugins.setItemWidget(item, 0, cell)

        folders = self._manager.development_folders
        table = self._development_folders_table
        table.setRowCount(len(folders))
        table.setVisible(bool(folders))
        for row, folder in enumerate(folders):
            path_item = QTableWidgetItem(str(folder))
            path_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            status_item = QTableWidgetItem(
                self.tr("Found") if folder.is_dir() else self.tr("Missing")
            )
            status_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            table.setItem(row, 0, path_item)
            table.setItem(row, 1, status_item)
        _fit_rows(table, len(folders))

        self._issues.clear()
        for issue in self._manager.load_issues:
            self._issues.addItem(f"{issue.source}: {issue.message}")
        has_issues = bool(self._manager.load_issues)
        self._issues_title.setVisible(has_issues)
        self._issues.setVisible(has_issues)
        _fit_rows(self._issues, self._issues.count())
        self._refresh_buttons()

    def _version_text(self, info: PluginInfo | None) -> str:
        if info is None or not info.version:
            return "—"
        newer = self._newer.get(canonicalize_name(info.distribution or ""))
        if (
            info.source is PluginSource.INSTALLED
            and newer is not None
            and Version(newer) > Version(info.version)
        ):
            return self.tr("{version} ({newer} available)").format(
                version=info.version, newer=newer
            )
        return info.version

    def _toggle_plugin(self, plugin_id: str, enabled: bool) -> None:
        try:
            self._manager.set_enabled(plugin_id, enabled)
        except Exception as exc:
            MessageDialog.critical(
                self,
                self.tr("Plugin Manager"),
                self.tr("Could not toggle plugin:\n{error}").format(error=exc),
            )
            checkbox = self.sender()
            if isinstance(checkbox, QCheckBox):
                with QSignalBlocker(checkbox):
                    checkbox.setChecked(not enabled)
            return
        self._refresh_plugins()


class InstallPluginDialog(QDialog):
    """Ask for the plugin to install: a package name, or a wheel file."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Install Plugin"))
        apply_window_frame(self)
        layout = QVBoxLayout(self)
        set_dialog_body(layout)

        layout.addWidget(
            QLabel(self.tr("Package name, with an optional version, or a wheel file:"), self)
        )
        row = QHBoxLayout()
        self._requirement = QLineEdit(self)
        self._requirement.setPlaceholderText("acme-uav-tools>=1.2")
        browse = QPushButton(self.tr("Browse…"), self)
        row.addWidget(self._requirement, 1)
        row.addWidget(browse)
        layout.addLayout(row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok,
            parent=self,
        )
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._ok.setText(self.tr("Install"))
        self._ok.setEnabled(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        browse.clicked.connect(self._browse)
        self._requirement.textChanged.connect(lambda text: self._ok.setEnabled(bool(text.strip())))
        size_prompt_dialog(self)

    @property
    def requirement(self) -> str:
        """What to install, as typed or chosen."""
        return self._requirement.text().strip()

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, self.tr("Install Plugin"), "", self.tr("Python Wheels (*.whl);;All Files (*)")
        )
        if path:
            self._requirement.setText(path)


def _fit_rows(view: QTableWidget | QListWidget, rows: int, maximum_rows: int = 6) -> None:
    """Make ``view`` as tall as its header and ``rows`` rows, up to
    ``maximum_rows``; past that it scrolls."""
    if isinstance(view, QListWidget):
        row_height = view.sizeHintForRow(0) if rows else table_row_height()
        header = 0
    else:
        row_height = view.verticalHeader().defaultSectionSize()
        header = view.horizontalHeader().height()
    frame = 2 * view.frameWidth()
    view.setFixedHeight(header + row_height * max(1, min(rows, maximum_rows)) + frame)
