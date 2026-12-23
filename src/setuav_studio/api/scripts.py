"""Scripts: the project's own and the user's, and running one on the open project."""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from setuav_studio.project.scripts import (
    is_mine,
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
    from setuav_studio.script.launch import Ended
    from setuav_studio.task import TaskHandle

logger = logging.getLogger(__name__)


class ScriptsAPI(EditingAPI):
    """The scripts, by their ids: ``project/spans.py`` is the project's own, kept in its
    file, and ``mine/report.py`` a file of the user's My Scripts folder.

    Like a file, a script is changed outside undo. One runs at a time.
    """

    def __init__(self) -> None:
        super().__init__()
        self._script_run: tuple[str, TaskHandle[Any]] | None = None
        # The project's scripts written in this Studio since it was opened.
        self._written: tuple[Any, set[str]] = (None, set())

    def scripts(self) -> list[str]:
        """The ids of the scripts: the project's, then the user's by name."""
        from setuav_studio.script.folder import scripts_folder

        own = scripts_of(self._project.data) if self._project is not None else {}
        mine = sorted(path.name for path in scripts_folder().glob("*.py") if path.is_file())
        return [*map(script_id, own), *(script_id(name, mine=True) for name in mine)]

    def script_file(self, script: str) -> Path | None:
        """The file of ``script``, one of My Scripts; None of the project's."""
        from setuav_studio.script.folder import scripts_folder

        return scripts_folder() / name_of(script) if is_mine(script) else None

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
        if not is_mine(script):
            self._dirty_outside_undo = True
            self._sync_modified_state()

    def _write_script(self, script: str, text: str) -> None:
        file = self.script_file(script)
        if file is not None:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, encoding="utf-8", newline="\n")
            return
        project = self._require_project()
        project.data.setdefault("scripts", {})[name_of(script)] = {"text": text}
        if self._written[0] is not project:
            self._written = (project, set())
        self._written[1].add(script)

    def is_known_script(self, script: str) -> bool:
        """Whether ``script`` is the user's: one of My Scripts, written in this Studio
        since the project was opened, or run on this computer as it is."""
        from setuav_studio.script.folder import is_known

        written = self._written[0] is self._project and script in self._written[1]
        return is_mine(script) or written or is_known(self.script_text(script))

    def add_script(self, name: str, text: str = "", *, mine: bool = False) -> str:
        """Add the script ``name``, to the project or to My Scripts; return its id.

        @throws ValueError The name is no file's.
        @throws NameTakenError There is a script of that name.
        """
        script = self._free_script(name, mine)
        self._write_script(script, text)
        self._scripts_changed()
        return script

    def free_script_name(self, name: str, *, mine: bool = False) -> str:
        """``name``, or ``name_2.py``, ``name_3.py``... when there is a script of that name."""
        there = {each.casefold() for each in self.scripts()}
        stem = name.removesuffix(".py")
        number, found = 1, f"{stem}.py"
        while script_id(found, mine=mine).casefold() in there:
            number += 1
            found = f"{stem}_{number}.py"
        return found

    def _free_script(self, name: str, mine: bool) -> str:
        stem = name.strip().removesuffix(".py").rstrip()
        if not stem or stem.startswith(".") or any(each in stem for each in '/\\:*?"<>|'):
            raise ValueError(f"{name!r} is no name of a script")
        script = script_id(f"{stem}.py", mine=mine)
        if script.casefold() in {each.casefold() for each in self.scripts()}:
            raise NameTakenError(f"There is a script {stem}.py already")
        return script

    def rename_script(self, script: str, name: str) -> str:
        """Rename ``script``, with what it saved in the project; return its new id.

        @throws KeyError There is no such script.
        @throws ValueError The name is no file's.
        @throws NameTakenError There is a script of that name.
        """
        return self._move_script(script, self._free_script(name, is_mine(script)))

    def move_script(self, script: str) -> str:
        """Move ``script`` from the project to My Scripts, or from there to the project,
        with what it saved; return its new id.

        @throws KeyError There is no such script.
        @throws NameTakenError There is a script of its name.
        """
        return self._move_script(script, self._free_script(name_of(script), not is_mine(script)))

    def _move_script(self, script: str, to: str) -> str:
        self._write_script(to, self.script_text(script))
        result = self._require_project().get_solver_result(result_id(script))
        if result is not None:
            moved = script_result(to, result.tables, result.plots)
            moved.fingerprint = result.fingerprint
            self._require_project().add_solver_result(moved)
        self._drop_script(script)
        self._scripts_changed()
        return to

    def remove_script(self, script: str) -> None:
        """Remove ``script`` and what it saved in the project, of which there may be some
        when the script is not there."""
        self._drop_script(script)
        self._scripts_changed()

    def _drop_script(self, script: str) -> None:
        file = self.script_file(script)
        data = self._require_project().data
        if file is not None:
            file.unlink(missing_ok=True)
        else:
            scripts_of(data).pop(name_of(script), None)
        data.get("script_results", {}).pop(result_id(script), None)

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
        on_end: Callable[[Ended | None], None],
    ) -> None:
        """Run ``script`` in the background on a copy of the project as it is now; until
        it ends the project is not edited. The files it names without a folder are
        beside the project's.

        ``on_output`` gets what it prints as it comes, and ``on_end`` how it ended, None
        when it was stopped. What it changed becomes one undoable step of the project,
        and nothing when it failed or was stopped.

        @throws KeyError There is no such script.
        @throws ValueError A script runs already.
        """
        from setuav_studio.script.execution import Failure
        from setuav_studio.script.folder import make_known
        from setuav_studio.script.launch import Ended, asked_of, run_apart

        project = self._require_project()
        if self._script_run is not None:
            raise ValueError(f"{name_of(self._script_run[0])} is running")
        text = self.script_text(script)
        make_known(text)
        name = name_of(script)
        beside = Path.home() if project.untitled else project.path.parent
        file = self.script_file(script) or beside / name

        def end(ended: Ended | None) -> None:
            self._script_run = None
            self._locked_by = None
            if ended is not None and self._project is project:
                self._take_script_changes(name, ended)
            self.publish(StudioEvents.SCRIPT_RUN_CHANGED, None)
            on_end(ended)

        run = partial(run_apart, asked_of(project, script, text, file), beside)
        self._script_run = (
            script,
            self.tasks.submit(
                f"Script {name}",
                lambda token: run(lambda text: token.report_progress(0, 0, text), token),
                on_progress=lambda progress: on_output(progress.message),
                on_finished=end,
                on_error=lambda error: end(Ended(Failure(f"{type(error).__name__}: {error}"))),
                on_cancelled=lambda: end(None),
            ),
        )
        self._locked_by = name
        self.publish(StudioEvents.SCRIPT_RUN_CHANGED, script)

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
        made = {
            result["id"]: result
            for output in outputs_of(project.data).values()
            for result in result_dicts(output)
            if result["id"] not in there
        }
        for result in made.values():
            project.output_files.keep(SolverResult.from_dict(result))


__all__ = ["ScriptsAPI"]
