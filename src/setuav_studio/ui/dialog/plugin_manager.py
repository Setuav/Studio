"""Plugin status and lifecycle management dialog."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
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

from setuav_studio.plugin import PluginManager
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.style.carbon import PADDING
from setuav_studio.ui.style.theme import table_header_height, table_row_height
from setuav_studio.ui.widget.button import set_native_button
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.window_frame import (
    apply_window_frame,
    set_dialog_body,
    size_tool_dialog,
)


class PluginManagerDialog(QDialog):
    """Display discovered plugins and safely manage their lifecycle."""

    _CORE_PLUGIN_ID = "org.setuav.studio.core"

    def __init__(self, manager: PluginManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._manager = manager
        self.setObjectName("pluginManagerDialog")
        self.setWindowTitle("Plugin Manager")
        apply_window_frame(self)
        size_tool_dialog(self)

        layout = QVBoxLayout(self)
        set_dialog_body(layout)

        plugins_title = SectionTitle("Plugins", self)
        self._rescan = QToolButton(self)
        set_native_button(self._rescan, "renew")
        self._rescan.setAutoRaise(True)
        self._rescan.setToolTip("Search the plugin folders again")
        plugins_title.add_action(self._rescan)
        layout.addWidget(plugins_title)

        self._plugins = QTreeWidget(self)
        self._plugins.setHeaderLabels(["Enabled", "Plugin", "Requires", "Status"])
        self._plugins.setRootIsDecorated(False)
        self._plugins.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        header = self._plugins.header()
        header.setStretchLastSection(False)
        for column in (0, 2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self._plugins, 1)

        # Extra folders to search: the table holds one row per folder and is
        # hidden while there is none.
        layout.addWidget(SectionTitle("Plugin Folders", self))
        folders_layout = QHBoxLayout()
        self._custom_folders_table = QTableWidget(self)
        self._custom_folders_table.setColumnCount(2)
        self._custom_folders_table.setHorizontalHeaderLabels(["Folder Path", "Status"])
        self._custom_folders_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._custom_folders_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._custom_folders_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._custom_folders_table.verticalHeader().setVisible(False)
        self._custom_folders_table.verticalHeader().setDefaultSectionSize(table_row_height())
        self._custom_folders_table.horizontalHeader().setFixedHeight(table_header_height())
        folders_header = self._custom_folders_table.horizontalHeader()
        folders_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        folders_header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        folders_layout.addWidget(self._custom_folders_table)

        folder_buttons = QVBoxLayout()
        self._add_folder_btn = QPushButton("Add Folder...", self)
        self._remove_folder_btn = QPushButton("Remove Folder", self)
        folder_buttons.addWidget(self._add_folder_btn)
        folder_buttons.addWidget(self._remove_folder_btn)
        folder_buttons.addStretch()
        folders_layout.addLayout(folder_buttons)
        layout.addLayout(folders_layout)

        # Shown only while discovery or activation reported an issue.
        self._issues_title = SectionTitle("Issues", self)
        layout.addWidget(self._issues_title)
        self._issues = QListWidget(self)
        self._issues.setAlternatingRowColors(True)
        layout.addWidget(self._issues)

        # A Carbon footer holds at most three buttons.
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        self._open_folder = QPushButton("Open Plugins Folder", self)
        self._install = QPushButton("Install Archive…", self)
        actions.addButton(self._open_folder, QDialogButtonBox.ButtonRole.ActionRole)
        actions.addButton(self._install, QDialogButtonBox.ButtonRole.ActionRole)
        actions.rejected.connect(self.reject)
        layout.addWidget(actions)

        self._install.clicked.connect(self._install_archive)
        self._open_folder.clicked.connect(self._open_plugins_folder)
        self._rescan.clicked.connect(self._discover_plugins)
        self._add_folder_btn.clicked.connect(self._add_custom_folder)
        self._remove_folder_btn.clicked.connect(self._remove_custom_folder)

        self._refresh_plugins()

    def refresh(self) -> None:
        """Refresh the displayed state without reactivating plugins."""
        self._refresh_plugins()

    def _discover_plugins(self) -> None:
        self._manager.discover()
        self._refresh_plugins()

    def _add_custom_folder(self) -> None:
        folder_path = QFileDialog.getExistingDirectory(
            self,
            "Select Plugin Search Directory",
            "",
            QFileDialog.Option.ShowDirsOnly,
        )
        if not folder_path:
            return
        if self._manager.add_custom_folder(folder_path):
            self._manager.discover()
            self._refresh_plugins()

    def _remove_custom_folder(self) -> None:
        row = self._custom_folders_table.currentRow()
        if row < 0:
            return
        item = self._custom_folders_table.item(row, 0)
        if item is not None:
            folder_path = item.text()
            if self._manager.remove_custom_folder(folder_path):
                self._manager.discover()
                self._refresh_plugins()

    def _install_archive(self) -> None:
        filter_str = (
            "Plugin Archives (*.zip *.tar.gz *.tgz *.tar.bz2 *.tbz2 *.tar.xz *.txz *.tar *.rar);;"
            "ZIP Archives (*.zip);;"
            "TAR Archives (*.tar.gz *.tgz *.tar.bz2 *.tbz2 *.tar.xz *.tar);;"
            "RAR Archives (*.rar);;"
            "All Files (*)"
        )
        archive_path, _ = QFileDialog.getOpenFileName(
            self,
            "Install Plugin Archive",
            "",
            filter_str,
        )
        if not archive_path:
            return

        try:
            installed = self._manager.install_archive(archive_path)
            self._refresh_plugins()
            MessageDialog.information(
                self,
                "Plugin Installed",
                f"Successfully installed plugin archive:\n{installed.name}\n\n"
                f"Directory:\n{installed}",
            )
        except Exception as exc:
            MessageDialog.critical(
                self,
                "Installation Failed",
                f"Could not install plugin archive:\n{exc}",
            )

    def _open_plugins_folder(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from setuav_studio.plugin import get_user_plugins_dir

        user_plugins = get_user_plugins_dir()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(user_plugins)))

    def _refresh_plugins(self) -> None:
        self._plugins.clear()
        for plugin in self._manager.known_plugins:
            active = self._manager.is_active(plugin.id)
            disabled = self._manager.is_disabled(plugin.id)
            raw_requires = getattr(plugin, "requires", ())
            requires_list = [str(dep) for dep in raw_requires] if raw_requires else []
            requires_display = (
                ", ".join(dep.rsplit(".", 1)[-1] for dep in requires_list) if requires_list else "—"
            )
            item = QTreeWidgetItem(
                [
                    "",
                    plugin.id,
                    requires_display,
                    "Active" if active else "Disabled" if disabled else "Inactive",
                ]
            )
            if requires_list:
                item.setToolTip(2, ", ".join(requires_list))
            item.setData(1, Qt.ItemDataRole.UserRole, plugin.id)
            self._plugins.addTopLevelItem(item)

            toggle = QCheckBox(self._plugins)
            toggle.setObjectName(f"pluginEnabled_{plugin.id.replace('.', '_').replace(':', '_')}")
            toggle.setAccessibleName(f"Enable {plugin.id}")
            toggle.setToolTip(f"Enable or disable {plugin.id}")
            toggle.setChecked(active)
            toggle.setEnabled(plugin.id != self._CORE_PLUGIN_ID)
            toggle.toggled.connect(
                lambda enabled, plugin_id=plugin.id: self._toggle_plugin(plugin_id, enabled)
            )
            # The check box sits at the cell's 16 px padding, under its header label.
            cell = QWidget(self._plugins)
            cell_layout = QHBoxLayout(cell)
            cell_layout.setContentsMargins(PADDING, 0, 0, 0)
            cell_layout.addWidget(toggle)
            self._plugins.setItemWidget(item, 0, cell)

        folders = self._manager.custom_folders
        self._custom_folders_table.setRowCount(len(folders))
        self._custom_folders_table.setVisible(bool(folders))
        self._remove_folder_btn.setEnabled(bool(folders))
        for row, folder in enumerate(folders):
            path_item = QTableWidgetItem(str(folder))
            path_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            status_item = QTableWidgetItem("Found" if folder.is_dir() else "Missing")
            status_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self._custom_folders_table.setItem(row, 0, path_item)
            self._custom_folders_table.setItem(row, 1, status_item)
        _fit_rows(self._custom_folders_table, len(folders))

        self._issues.clear()
        for issue in self._manager.load_issues:
            self._issues.addItem(f"{issue.source}: {issue.message}")
        has_issues = bool(self._manager.load_issues)
        self._issues_title.setVisible(has_issues)
        self._issues.setVisible(has_issues)
        _fit_rows(self._issues, self._issues.count())

    def _toggle_plugin(self, plugin_id: str, enabled: bool) -> None:
        if plugin_id == self._CORE_PLUGIN_ID:
            return
        try:
            if enabled and not self._manager.is_active(plugin_id):
                self._manager.activate_plugin(plugin_id)
            elif not enabled and self._manager.is_active(plugin_id):
                self._manager.deactivate(plugin_id)
        except Exception as exc:
            MessageDialog.critical(self, "Plugin Manager", f"Could not toggle plugin:\n{exc}")
            checkbox = self.sender()
            if isinstance(checkbox, QCheckBox):
                with QSignalBlocker(checkbox):
                    checkbox.setChecked(not enabled)
            return
        self._refresh_plugins()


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
