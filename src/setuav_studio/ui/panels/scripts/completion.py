"""What a script can go on with, found by jedi in the source and in Studio's stubs."""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, Signal

import setuav_studio
from setuav_studio.api.events import StudioEvents
from setuav_studio.project.scripts import is_registered
from setuav_studio.script.typings import Typings
from setuav_studio.settings import app_data_dir

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

logger = logging.getLogger(__name__)

_STUDIO = Path(setuav_studio.__file__).parent
_FIRST = "from setuav_studio import Project\nProject.active()."
# All of jedi's work is on one thread: two at once break its caches.
_WORKER = ThreadPoolExecutor(1, thread_name_prefix="setuav-completion")


class ScriptCompletion(QObject):
    """Answers the latest question of an editor; jedi works on a thread of its own."""

    _found = Signal(int, list)

    def __init__(self, api: StudioAPI, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._api = api
        self._typings: Typings | None = None
        # What the stubs were last written for; None once the project has changed.
        self._written: tuple[bool, dict[str, str], list[tuple[str, ...]]] | None = None
        self._latest = 0
        self._answer: Callable[[list[str]], None] | None = None
        self._found.connect(self._on_found, Qt.ConnectionType.QueuedConnection)
        api.on_project_content_changed(self._on_project_changed)
        api.on_project_changed(self._on_project_changed)
        api.subscribe(StudioEvents.PLUGINS_CHANGED, self._on_plugins_changed)

    def _on_project_changed(self, _project: object) -> None:
        self._written = None

    def _on_plugins_changed(self, _payload: object) -> None:
        self._typings = self._written = None

    def prepare(self, script: str) -> None:
        """Have jedi read the stubs for ``script``, which takes seconds the first time."""
        self.ask(script, _FIRST, 2, len(_FIRST.splitlines()[1]), lambda _names: None)

    def ask(
        self,
        script: str,
        text: str,
        line: int,
        column: int,
        answer: Callable[[list[str]], None],
    ) -> None:
        """Give ``answer`` the names ``script``, now ``text``, can go on with at the
        ``column`` of its ``line``, counted from 1, unless another question comes first."""
        if self._typings is None:
            self._typings = Typings(self._api)
        own = not is_registered(script)
        asked = (own, *self._typings.told_by(text))
        stubs = self._typings.files(text, project=own) if asked != self._written else {}
        self._written = asked
        self._latest += 1
        self._answer = answer
        _WORKER.submit(self._find, self._latest, stubs, text, line, column)

    def _find(self, number: int, stubs: dict[str, str], text: str, line: int, column: int) -> None:
        folder = app_data_dir() / "script-editor" / "completion"
        names: list[str] = []
        try:
            Typings.write(stubs, folder / "setuav_studio-stubs")
            if number == self._latest:
                names = _complete(folder, text, line, column)
        except Exception:
            # Nothing is proposed for the code jedi stumbles on.
            logger.warning("No completion at line %d", line, exc_info=True)
        self._found.emit(number, names)

    def _on_found(self, number: int, names: list[str]) -> None:
        if number == self._latest and self._answer is not None:
            self._answer(names)


def _complete(folder: Path, text: str, line: int, column: int) -> list[str]:
    import jedi

    jedi.settings.cache_directory = str(folder / "cache")
    project = jedi.Project(folder, sys_path=[str(folder), *sys.path], smart_sys_path=False)
    # The environment is this process: jedi would start a Python of the computer's.
    environment = jedi.InterpreterEnvironment()
    script = jedi.Script(text, path=folder / "script.py", project=project, environment=environment)
    return [
        found.name
        for found in script.complete(line, column)
        # The stubs say what scripts use of Studio; its source has more.
        if found.module_path is None or _STUDIO not in found.module_path.parents
    ]


__all__ = ["ScriptCompletion"]
