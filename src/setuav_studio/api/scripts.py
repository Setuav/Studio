"""Scripts: the project's own and those registered with Studio, and running one on the
open project."""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from pathlib import Path
from queue import SimpleQueue
from typing import TYPE_CHECKING, Any

from setuav_studio.project.scripts import (
    is_registered,
    name_of,
    result_id,
    script_id,
    script_result,
    scripts_of,
)

from .editing import EditingAPI
from .errors import NameTakenError
from .events import StudioEvents
from .undo import apply_json_changes

if TYPE_CHECKING:
    from setuav_studio.script.launch import Ended, Exchange
    from setuav_studio.task import TaskHandle, TaskProgress

logger = logging.getLogger(__name__)


class ScriptsAPI(EditingAPI):
    """The scripts, by their ids: ``project/spans.py`` is the project's own, kept in its
    file, and ``registered/report.py`` a file of the user's that is registered with Studio,
    to run on any project.

    Like a file, a script is changed outside undo. One runs at a time.
    """

    def __init__(self) -> None:
        super().__init__()
        self._script_run: tuple[str, TaskHandle[Any], Exchange] | None = None
        # The project's scripts written in this Studio since it was opened.
        self._written: tuple[Any, set[str]] = (None, set())

    def scripts(self) -> list[str]:
        """The ids of the project's scripts, in the order they were added."""
        own = scripts_of(self._project.data) if self._project is not None else {}
        return [script_id(name) for name in own]

    def registered_scripts(self) -> list[str]:
        """The ids of the scripts registered with Studio, by name; the file of one may be
        gone."""
        from setuav_studio.script.registry import registered_files

        names = sorted((file.name for file in registered_files()), key=str.casefold)
        return [script_id(name, registered=True) for name in names]

    def register_script(self, file: Path, text: str | None = None) -> str:
        """Register the script ``file``, which stays where it is, or with ``text`` is
        written there; return its id.

        @throws ValueError It is no Python file.
        @throws NameTakenError Another of its name is registered.
        @throws OSError It cannot be written.
        """
        from setuav_studio.script.registry import registered_files, set_registered_files

        file = file.expanduser().resolve()
        if file.suffix != ".py" or (text is None and not file.is_file()):
            raise ValueError(f"{file.name} is no Python script")
        files = registered_files()
        script = script_id(file.name, registered=True)
        taken = {each.casefold() for each in self.registered_scripts()}
        if file not in files and script.casefold() in taken:
            raise NameTakenError(f"Another {file.name} is registered already")
        if text is not None:
            file.write_text(text, encoding="utf-8", newline="\n")
        if file not in files:
            set_registered_files([*files, file])
            self.notify_project_content_changed()
        return script

    def unregister_script(self, script: str) -> None:
        """Forget the registered ``script``; its file, and what it saved, stay."""
        from setuav_studio.script.registry import registered_files, set_registered_files

        set_registered_files(f for f in registered_files() if f.name != name_of(script))
        self.notify_project_content_changed()

    def script_file(self, script: str) -> Path | None:
        """The file of ``script``, a registered one; None of the project's.

        @throws KeyError It is not registered.
        """
        from setuav_studio.script.registry import registered_files

        if not is_registered(script):
            return None
        file = next((f for f in registered_files() if f.name == name_of(script)), None)
        if file is None:
            raise KeyError(f"{name_of(script)} is not registered")
        return file

    def has_script(self, script: str) -> bool:
        """Whether ``script`` is there: in the project, or registered with its file."""
        if not is_registered(script):
            return script in self.scripts()
        if script not in self.registered_scripts():
            return False
        file = self.script_file(script)
        return file is not None and file.is_file()

    def script_text(self, script: str) -> str:
        """The code of ``script``.

        @throws KeyError There is no such script.
        """
        file = self.script_file(script)
        if file is not None:
            try:
                return file.read_text(encoding="utf-8")
            except FileNotFoundError:
                raise KeyError(f"There is no {script}") from None
        own = scripts_of(self._require_project().data)
        if name_of(script) not in own:
            raise KeyError(f"There is no {script}")
        return own[name_of(script)]["text"]

    def set_script_text(self, script: str, text: str) -> None:
        """Set the code of ``script``; the project's is saved with the project.

        @throws KeyError There is no such script.
        """
        if self.script_text(script) == text:
            return
        self._write_script(script, text)
        if not is_registered(script):
            self._dirty_outside_undo = True
            self._sync_modified_state()

    def _write_script(self, script: str, text: str) -> None:
        file = self.script_file(script)
        if file is not None:
            file.write_text(text, encoding="utf-8", newline="\n")
            return
        project = self._require_project()
        project.data.setdefault("scripts", {})[name_of(script)] = {"text": text}
        if self._written[0] is not project:
            self._written = (project, set())
        self._written[1].add(script)

    def is_known_script(self, script: str) -> bool:
        """Whether ``script`` is the user's: a registered one, written in this Studio since
        the project was opened, or run on this computer as it is."""
        from setuav_studio.script.registry import is_known

        written = self._written[0] is self._project and script in self._written[1]
        return is_registered(script) or written or is_known(self.script_text(script))

    def add_script(self, name: str, text: str = "") -> str:
        """Add the script ``name`` to the project; return its id.

        @throws ValueError The name is no file's.
        @throws NameTakenError There is a script of that name.
        """
        script = self._free_script(name)
        self._write_script(script, text)
        self._scripts_changed()
        return script

    def free_script_name(self, name: str) -> str:
        """``name``, or ``name_2.py``, ``name_3.py``... when the project has one of that name."""
        there = {each.casefold() for each in self.scripts()}
        stem = name.removesuffix(".py")
        number, found = 1, f"{stem}.py"
        while script_id(found).casefold() in there:
            number += 1
            found = f"{stem}_{number}.py"
        return found

    def _free_script(self, name: str) -> str:
        stem = name.strip().removesuffix(".py").rstrip()
        if not stem or stem.startswith(".") or any(each in stem for each in '/\\:*?"<>|'):
            raise ValueError(f"{name!r} is no name of a script")
        script = script_id(f"{stem}.py")
        if script.casefold() in {each.casefold() for each in self.scripts()}:
            raise NameTakenError(f"There is a script {stem}.py already")
        return script

    def rename_script(self, script: str, name: str) -> str:
        """Rename the project's ``script``, with what it saved; return its new id.

        @throws KeyError There is no such script.
        @throws ValueError The name is no file's.
        @throws NameTakenError There is a script of that name.
        """
        if script not in self.scripts():
            raise KeyError(f"The project has no {name_of(script)}")
        to = self._free_script(name)
        self._write_script(to, self.script_text(script))
        project = self._require_project()
        result = project.get_solver_result(result_id(script))
        if result is not None:
            moved = script_result(to, result.tables, result.plots)
            moved.fingerprint = result.fingerprint
            project.add_solver_result(moved)
        self.remove_script(script)
        return to

    def remove_script(self, script: str) -> None:
        """Remove ``script`` from the project, with what it saved there; of a registered
        one that is all the project has."""
        data = self._require_project().data
        if not is_registered(script):
            scripts_of(data).pop(name_of(script), None)
        data.get("script_results", {}).pop(result_id(script), None)
        self._scripts_changed()

    def _scripts_changed(self) -> None:
        self._results_changed_outside_undo()

    @property
    def running_script(self) -> str | None:
        """The id of the script that runs."""
        return None if self._script_run is None else self._script_run[0]

    def run_script(
        self,
        script: str,
        *,
        on_output: Callable[[str], None],
        on_ask: Callable[[], None],
        on_end: Callable[[Ended | None], None],
    ) -> None:
        """Run ``script`` in the background on a copy of the project as it is now; until
        it ends the project is not edited. The files it names without a folder are
        beside the project's.

        ``on_output`` gets what it prints as it comes, ``on_ask`` is called when it waits
        for a line, which :meth:`answer_script` gives it, and ``on_end`` gets how it ended,
        None when it was stopped. What it changed becomes one undoable step of the project,
        and nothing when it failed or was stopped.

        @throws KeyError There is no such script.
        @throws ValueError A script runs already.
        """
        from setuav_studio.script.execution import Failure
        from setuav_studio.script.launch import Ended, asked_of, run_apart
        from setuav_studio.script.registry import make_known

        project = self._require_project()
        if self._script_run is not None:
            raise ValueError(f"{name_of(self._script_run[0])} is running")
        text = self.script_text(script)
        make_known(text)
        # What is made here while the script runs, and later, is beside what it makes:
        # its first result or output is not the change of all of them.
        for made in ("solver_results", "script_results", "outputs"):
            project.data.setdefault(made, {})
        name = name_of(script)
        beside = Path.home() if project.untitled else project.path.parent
        file = self.script_file(script) or beside / name

        def tell(progress: TaskProgress) -> None:
            if progress.message:
                on_output(progress.message)
            if progress.current:
                on_ask()

        def end(ended: Ended | None) -> None:
            self._script_run = None
            self._locked_by = None
            if ended is not None and self._project is project:
                self._take_script_changes(name, ended)
            self.publish(StudioEvents.SCRIPT_RUN_CHANGED, None)
            on_end(ended)

        exchange: Exchange = SimpleQueue()
        run = partial(run_apart, asked_of(project, script, text, file), beside, exchange)
        self._script_run = (
            script,
            self.tasks.submit(
                f"Script {name}",
                # The progress is 1 of 0 when the script waits for a line.
                lambda token: run(
                    lambda text, asks: token.report_progress(int(asks), 0, text), token
                ),
                on_progress=tell,
                on_finished=end,
                on_error=lambda error: end(Ended(Failure(f"{type(error).__name__}: {error}"))),
                on_cancelled=lambda: end(None),
            ),
            exchange,
        )
        self._locked_by = name
        self.publish(StudioEvents.SCRIPT_RUN_CHANGED, script)

    def answer_script(self, line: str) -> None:
        """Give the script that runs the ``line`` it waits for."""
        if self._script_run is not None:
            self._script_run[2].put(line)

    def stop_script(self) -> None:
        """Stop the script that runs; what it changed is dropped."""
        if self._script_run is not None:
            self._script_run[1].cancel()

    def _take_script_changes(self, name: str, ended: Ended) -> None:
        """Make the changes of the script ``name`` in the project, as one edit."""
        from setuav_studio.project.outputs import kept_result_ids, outputs_of, result_dicts
        from setuav_studio.solver.results import SolverResult

        if ended.failure is not None:
            logger.info("Script %s failed: %s\n%s", name, ended.failure, ended.failure.details)
            return
        project = self._require_project()
        there = kept_result_ids(project.data)

        def change() -> None:
            apply_json_changes(project.data, list(ended.changes))
            project.discard_cached_solver_results()

        self.edit_project(f"Run {name}", change)
        # Taken out of the project's file, where the next save drops them, for an undo.
        for dropped in there - kept_result_ids(project.data):
            project.output_files.folder(dropped)
        made = {
            result["id"]: result
            for output in outputs_of(project.data).values()
            for result in result_dicts(output)
            if result["id"] not in there
        }
        for result in made.values():
            project.output_files.keep(SolverResult.from_dict(result))


__all__ = ["ScriptsAPI"]
