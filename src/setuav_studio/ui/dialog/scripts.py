"""The scripts registered with Studio, in a table: to run one, and to manage them."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.project.scripts import NEW_SCRIPT, name_of
from setuav_studio.script.registry import description_of, scripts_folder
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.dialog.save_file import ask_save_file
from setuav_studio.ui.language import edit_refusal
from setuav_studio.ui.style.theme import set_text_style
from setuav_studio.ui.widget.window_frame import (
    apply_window_frame,
    set_dialog_body,
    size_tool_dialog,
)

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

translate = QCoreApplication.translate

_LOCATION_WIDTH = 260
# The first line is the description the table shows.
_NEW_TOOL = f'"""What the script does."""\n\n{NEW_SCRIPT}'


def ask_script_file(parent: QWidget | None, title: str, name: str) -> Path | None:
    """The Python file the user chooses to write, ``name`` in the folder of scripts unless
    they say otherwise."""
    return ask_save_file(parent, title, str(scripts_folder() / name), _python_files(), ".py")


def _python_files() -> str:
    return translate("scripts", "Python Scripts (*.py)")


class _ScriptsDialog(QDialog):
    """A table of the registered scripts, over a footer that closes it."""

    def __init__(self, api: StudioAPI, title: str, parent: QWidget | None) -> None:
        super().__init__(parent)
        self._api = api
        self.setWindowTitle(title)
        apply_window_frame(self)
        size_tool_dialog(self)
        self.table = QTreeWidget(self)
        self.table.setHeaderLabels([self.tr("Name"), self.tr("Description"), self.tr("Location")])
        self.table.setRootIsDecorated(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        header = self.table.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.resizeSection(2, _LOCATION_WIDTH)
        self.note = QLabel(self)
        set_text_style(self.note, color="text-secondary")
        self.footer = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        self.footer.rejected.connect(self.reject)
        self.table.itemSelectionChanged.connect(self._sync)

    def _lay_out(self, *beside: QPushButton) -> None:
        """Lay the dialog out, with the buttons ``beside`` the table, and fill it."""
        row = QHBoxLayout()
        row.addWidget(self.table)
        if beside:
            column = QVBoxLayout()
            for button in beside:
                column.addWidget(button)
            column.addStretch()
            row.addLayout(column)
        layout = QVBoxLayout(self)
        set_dialog_body(layout)
        layout.addLayout(row, 1)
        layout.addWidget(self.note)
        layout.addWidget(self.footer)
        self._fill()

    def script(self) -> str | None:
        """The id of the selected script."""
        items = self.table.selectedItems()
        return items[0].data(0, Qt.ItemDataRole.UserRole) if items else None

    def _fill(self, selected: str | None = None) -> None:
        self.table.clear()
        for script in self._api.registered_scripts():
            file = self._api.script_file(script)
            assert file is not None
            there = self._api.has_script(script)
            description = description_of(file) if there else self.tr("The file is not there")
            item = QTreeWidgetItem([Path(name_of(script)).stem, description, str(file)])
            item.setData(0, Qt.ItemDataRole.UserRole, script)
            item.setToolTip(1, description)
            item.setToolTip(2, str(file))
            self.table.addTopLevelItem(item)
            if script == selected or self.table.topLevelItemCount() == 1:
                self.table.setCurrentItem(item)
        self._sync()

    def _sync(self) -> None:
        """Enable what the selected script can do."""
        raise NotImplementedError


class RunScriptDialog(_ScriptsDialog):
    """Choose the registered script to run on the open project; accepted with it."""

    def __init__(self, api: StudioAPI, parent: QWidget | None = None) -> None:
        super().__init__(api, translate("RunScriptDialog", "Run Script"), parent)
        self.run_button = QPushButton(self.tr("Run"), self)
        self.run_button.setDefault(True)
        self.footer.addButton(self.run_button, QDialogButtonBox.ButtonRole.AcceptRole)
        self.footer.accepted.connect(self.accept)
        self.table.itemDoubleClicked.connect(lambda _item, _column: self.run_button.click())
        self._lay_out()

    def _sync(self) -> None:
        script = self.script()
        there = script is not None and self._api.has_script(script)
        self.run_button.setEnabled(there and self._api.can_edit_project)
        empty = self.tr("No script is registered; add one in Tools → Manage Scripts…")
        self.note.setText(edit_refusal(self._api) if self.table.topLevelItemCount() else empty)
        self.note.setVisible(bool(self.note.text()))


class ManageScriptsDialog(_ScriptsDialog):
    """Register scripts with Studio and forget them; accepted with the one to edit."""

    def __init__(self, api: StudioAPI, parent: QWidget | None = None) -> None:
        super().__init__(api, translate("ManageScriptsDialog", "Manage Scripts"), parent)
        self.new_button = QPushButton(self.tr("New…"), self)
        self.add_button = QPushButton(self.tr("Add…"), self)
        self.add_button.setToolTip(
            self.tr("Put a script of yours on the list; its file stays where it is")
        )
        self.edit_button = QPushButton(self.tr("Edit"), self)
        self.remove_button = QPushButton(self.tr("Remove"), self)
        self.remove_button.setToolTip(self.tr("Take the script off the list; its file stays"))
        self.new_button.clicked.connect(self._new)
        self.add_button.clicked.connect(self._add)
        self.edit_button.clicked.connect(self.accept)
        self.remove_button.clicked.connect(self._remove)
        self.table.itemDoubleClicked.connect(lambda _item, _column: self.edit_button.click())
        self.note.setText(self.tr("These scripts run on any project, with Tools → Run Script…"))
        self._lay_out(self.new_button, self.add_button, self.edit_button, self.remove_button)

    def _sync(self) -> None:
        script = self.script()
        there = script is not None and self._api.has_script(script)
        self.edit_button.setEnabled(there)
        self.remove_button.setEnabled(script is not None)

    def _new(self) -> None:
        """Write a new script, and open it."""
        file = ask_script_file(self, self.tr("New Script"), "script.py")
        if file is not None and self._register(self.tr("New Script"), file, _NEW_TOOL):
            self.edit_button.click()

    def _add(self) -> None:
        file, _ = QFileDialog.getOpenFileName(
            self, self.tr("Add Script"), str(scripts_folder()), _python_files()
        )
        if file:
            self._register(self.tr("Add Script"), Path(file))

    def _register(self, title: str, file: Path, text: str | None = None) -> bool:
        try:
            script = self._api.register_script(file, text)
        except (OSError, ValueError) as error:
            MessageDialog.warning(self, title, str(error))
            return False
        self._fill(script)
        return True

    def _remove(self) -> None:
        script = self.script()
        if script is not None:
            self._api.unregister_script(script)
            self._fill()


__all__ = ["ManageScriptsDialog", "RunScriptDialog"]
