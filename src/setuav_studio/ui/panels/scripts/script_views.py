"""The open scripts, each in a tab of the view area."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QFileSystemWatcher, QObject

from setuav_studio.api.events import StudioEvents
from setuav_studio.project.scripts import is_mine, name_of
from setuav_studio.script.folder import scripts_folder

from .script_panel import ScriptPanel

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.shell.view_area import ViewArea


class ScriptViews(QObject):
    """Opens the selected script in a tab, or brings its tab forward, and follows what
    other programs change in My Scripts."""

    def __init__(self, api: StudioAPI, area: ViewArea, save_project: Callable[[], object]) -> None:
        super().__init__(area)
        self._api = api
        self._area = area
        self._save_project = save_project
        self._panels: dict[str, ScriptPanel] = {}
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self._on_folder_changed)
        self._watcher.fileChanged.connect(self._on_folder_changed)
        area.view_closed.connect(self._on_view_closed)
        api.on_selection_changed(self._on_selection_changed)
        api.on_project_changed(lambda _project: self._close_own())
        api.on_project_content_changed(lambda _project: self._sync())
        api.subscribe(StudioEvents.SCRIPT_RUN_ASKED, self.run)
        api.subscribe(StudioEvents.SCRIPT_RUN_CHANGED, self._drop_closed)
        self._watch()

    def open(self, script: str) -> ScriptPanel:
        """The tab of ``script``, brought forward."""
        panel = self._panels.get(script)
        if panel is None:
            panel = ScriptPanel(self._api, script, self._save_project)
            self._panels[script] = panel
            self._watch()
        if not self._area.show_view(_key(script)):
            panel.reload()
            self._area.add_view(_key(script), name_of(script), panel)
        return panel

    def run(self, script: str) -> None:
        """Open ``script`` and run it."""
        self.open(script).run()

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
        self._watch()

    def _watch(self) -> None:
        """Watch the folder of My Scripts and the files open here."""
        folder = scripts_folder()
        files = [self._api.script_file(script) for script in self._panels if is_mine(script)]
        wanted = {str(path) for path in (folder, *files) if path is not None and path.exists()}
        watched = {*self._watcher.directories(), *self._watcher.files()}
        if dropped := [path for path in watched if path not in wanted]:
            self._watcher.removePaths(dropped)
        if added := [path for path in wanted if path not in watched]:
            self._watcher.addPaths(added)

    def _on_folder_changed(self, path: str) -> None:
        if Path(path) == scripts_folder():
            # Files were added, removed or renamed: the tree lists them.
            self._api.notify_project_content_changed()
        else:
            self._sync()


def _key(script: str) -> str:
    return f"script:{script}"


__all__ = ["ScriptViews"]
