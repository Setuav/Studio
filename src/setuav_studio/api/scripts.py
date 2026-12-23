"""Running scripts on the open project."""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .editing import EditingAPI
from .undo import apply_json_changes

if TYPE_CHECKING:
    from setuav_studio.script.launch import Ended
    from setuav_studio.task import TaskHandle

logger = logging.getLogger(__name__)


class ScriptsAPI(EditingAPI):
    """The run of a script; one runs at a time."""

    def __init__(self) -> None:
        super().__init__()
        self._script_run: tuple[str, TaskHandle[Any]] | None = None

    @property
    def running_script(self) -> str | None:
        """The script that runs, an id such as ``project/spans.py``."""
        return None if self._script_run is None else self._script_run[0]

    def run_script(
        self,
        script: str,
        text: str,
        folder: Path,
        *,
        on_output: Callable[[str], None],
        on_end: Callable[[Ended | None], None],
    ) -> None:
        """Run the script ``script``, whose code is ``text``, in the background on a copy
        of the project as it is now. Its files are in ``folder``, and those it names
        without a folder beside the project.

        ``on_output`` gets what it prints as it comes, and ``on_end`` how it ended, None
        when it was stopped. What it changed becomes one undoable step of the project,
        and nothing when it failed or was stopped.

        @throws ValueError A script runs already.
        """
        from setuav_studio.script.execution import Failure
        from setuav_studio.script.launch import Ended, asked_of, run_apart

        project = self._require_project()
        if self._script_run is not None:
            raise ValueError(f"{self._script_run[0]} is running")
        name = script.partition("/")[2]

        def end(ended: Ended | None) -> None:
            self._script_run = None
            if ended is not None and self._project is project:
                self._take_script_changes(name, ended)
            on_end(ended)

        beside = Path.home() if project.untitled else project.path.parent
        run = partial(run_apart, asked_of(project, script, text, folder), beside)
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
