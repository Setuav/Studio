"""The open scripts, each in a tab of the view area, and those open in VS Code."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer

from setuav_studio.api.events import StudioEvents
from setuav_studio.project.scripts import is_mine, name_of
from setuav_studio.script.folder import scripts_folder
from setuav_studio.script.typings import Typings
from setuav_studio.settings import app_data_dir
from setuav_studio.ui.dialog.message import MessageDialog

from .completion import ScriptCompletion
from .script_panel import ScriptPanel
from .vscode import find_vscode, start_vscode

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.shell.view_area import ViewArea

# A program that writes a file may take it away for a moment.
_READ_AFTER_MS = 100


class ScriptViews(QObject):
    """Opens the selected script in a tab, or brings its tab forward, and follows what
    other programs change in My Scripts.

    A script of the project that is open in VS Code is a file of Studio's own meanwhile;
    the file and the project have the same text, whichever is changed.
    """

    def __init__(self, api: StudioAPI, area: ViewArea, save_project: Callable[[], object]) -> None:
        super().__init__(area)
        self._api = api
        self._area = area
        self._save_project = save_project
        self._panels: dict[str, ScriptPanel] = {}
        self._completion = ScriptCompletion(api, self)
        # The files of the project's scripts that are open in VS Code.
        self._shared: dict[str, Path] = {}
        self._listed = api.scripts()
        self._watcher = QFileSystemWatcher(self)
        self._read_later = QTimer(self)
        self._read_later.setSingleShot(True)
        self._read_later.setInterval(_READ_AFTER_MS)
        self._read_later.timeout.connect(self._read_changes)
        self._watcher.directoryChanged.connect(lambda _path: self._read_later.start())
        self._watcher.fileChanged.connect(lambda _path: self._read_later.start())
        area.view_closed.connect(self._on_view_closed)
        api.on_selection_changed(self._on_selection_changed)
        api.on_project_changed(lambda _project: self._close_own())
        api.on_project_content_changed(lambda _project: self._sync())
        api.subscribe(StudioEvents.SCRIPT_RUN_ASKED, self.run)
        api.subscribe(StudioEvents.SCRIPT_VSCODE_ASKED, self.open_in_vscode)
        api.subscribe(StudioEvents.SCRIPT_RUN_CHANGED, self._drop_closed)
        self._watch()

    def open(self, script: str) -> ScriptPanel:
        """The tab of ``script``, brought forward."""
        panel = self._panels.get(script)
        if panel is None:
            panel = ScriptPanel(self._api, script, self._save_project, self._completion)
            panel.kept.connect(self._write_shared)
            self._panels[script] = panel
            self._completion.prepare(script)
            self._watch()
        if not self._area.show_view(_key(script)):
            panel.reload()
            self._area.add_view(_key(script), name_of(script), panel)
        return panel

    def run(self, script: str) -> None:
        """Open ``script`` and run it."""
        self.open(script).run()

    def open_in_vscode(self, script: str) -> None:
        """Open ``script`` in VS Code, in a folder with the stubs it completes from."""
        command = find_vscode()
        if command is None:
            MessageDialog.warning(
                self._area,
                "Open in VS Code",
                "VS Code was not found. Install it, with its command 'code' on the path.",
            )
            return
        file = self._api.script_file(script) or self._shared.get(script) or self._share(script)
        text = self._api.script_text(script)
        stubs = Typings(self._api).files(text, project=not is_mine(script))
        Typings.write(stubs, file.parent / "typings" / "setuav_studio")
        start_vscode(command, file.parent, file)
        self._watch()

    def _share(self, script: str) -> Path:
        """Give the project's ``script`` a file for VS Code."""
        project = self._api.project
        assert project is not None
        place = hashlib.sha256(str(project.path).encode("utf-8")).hexdigest()[:16]
        file = app_data_dir() / "scripts" / place / name_of(script)
        file.parent.mkdir(parents=True, exist_ok=True)
        self._shared[script] = file
        # One left there was saved after the project was closed here.
        if file.exists() and file.read_text(encoding="utf-8") != self._api.script_text(script):
            yes, no = MessageDialog.StandardButton.Yes, MessageDialog.StandardButton.No
            answer = MessageDialog.question(
                self._area,
                "Open in VS Code",
                f"{name_of(script)} was saved in VS Code after the project was closed.\n\n"
                "Take that text into the project, or keep the project's?",
                yes | no,
                yes,
                button_labels={yes: "Take It", no: "Keep the Project's"},
            )
            if answer == yes:
                self._read_shared()
        self._write_shared(script)
        return file

    def _write_shared(self, script: str) -> None:
        """Give the file of a script in VS Code the text it has here."""
        file = self._shared.get(script)
        if file is None:
            return
        text = self._api.script_text(script)
        if not file.exists() or file.read_text(encoding="utf-8") != text:
            file.write_text(text, encoding="utf-8", newline="\n")

    def _read_shared(self) -> None:
        """Take what was saved in VS Code into the project."""
        for script, file in self._shared.items():
            if script in self._api.scripts() and file.exists():
                self._api.set_script_text(script, file.read_text(encoding="utf-8"))

    def release(self) -> None:
        """Keep what is typed, and end the sharing with VS Code: a file that is there later
        was saved there since."""
        for panel in self._panels.values():
            panel.close_script()
        for file in self._shared.values():
            file.unlink(missing_ok=True)
        self._shared.clear()
        self._watch()

    def _on_selection_changed(self, selection: Any | None) -> None:
        if isinstance(selection, dict) and selection.get("kind") == "script":
            script = str(selection["id"])
            if script in self._api.scripts():
                self.open(script)

    def _on_view_closed(self, _key: str, widget: QObject) -> None:
        if isinstance(widget, ScriptPanel):
            widget.close_script()
            self._drop_closed()

    def _drop_closed(self, _script: object = None) -> None:
        """Delete the panels without a tab. That of a script that runs waits for its end,
        so that opening it again shows what it printed."""
        for script, panel in list(self._panels.items()):
            if not self._area.has_view(_key(script)) and script != self._api.running_script:
                del self._panels[script]
                panel.deleteLater()

    def _close_own(self) -> None:
        """Close the scripts of the project that was open."""
        self.release()
        for script in [each for each in self._panels if not is_mine(each)]:
            self._area.close_view(_key(script))

    def _sync(self) -> None:
        """Close the tabs of scripts that are gone, and show the others as they are kept."""
        scripts = self._api.scripts()
        for script, panel in list(self._panels.items()):
            if script in scripts:
                panel.reload()
            else:
                self._area.close_view(_key(script))
        for script in [each for each in self._shared if each not in scripts]:
            self._shared.pop(script).unlink(missing_ok=True)
        self._listed = scripts
        self._watch()

    def _watch(self) -> None:
        """Watch the folder of My Scripts and the files open here or in VS Code."""
        files = [self._api.script_file(script) for script in self._panels if is_mine(script)]
        paths = (scripts_folder(), *files, *self._shared.values())
        wanted = {str(path) for path in paths if path is not None and path.exists()}
        watched = {*self._watcher.directories(), *self._watcher.files()}
        if dropped := [path for path in watched if path not in wanted]:
            self._watcher.removePaths(dropped)
        if added := [path for path in wanted if path not in watched]:
            self._watcher.addPaths(added)

    def _read_changes(self) -> None:
        self._read_shared()
        if self._api.scripts() != self._listed:
            # Files were added, removed or renamed: the tree lists them.
            self._api.notify_project_content_changed()
        self._sync()


def _key(script: str) -> str:
    return f"script:{script}"


__all__ = ["ScriptViews"]
