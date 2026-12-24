"""Analyses run at the same time, each in a process of its own."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import TYPE_CHECKING

from .items import AnalysisItem
from .project import Project
from .results import Result, warn_of

if TYPE_CHECKING:
    from setuav_studio.operations import OperationError

#: One thread each for the numeric libraries of the processes of :func:`run_all`,
#: which otherwise wait for each other's.
_ONE_THREAD = dict.fromkeys(
    ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"), "1"
)


def run_all(
    analyses: Iterable[AnalysisItem],
    *,
    timeout: float | None = None,
    workers: int | None = None,
) -> list[Result]:
    """Run ``analyses``, of one project or of several, at the same time, and return the
    results in their order; each project keeps those of its own. Each runs in a process
    of its own, ``workers`` at once: by default half as many as the computer has logical
    processors.

    One that fails does not stop the others: its result says why. The error output says
    how far they are.
    """
    asked = list(analyses)
    given = []
    for analysis in asked:
        if not isinstance(analysis, AnalysisItem):
            raise TypeError(f"run_all takes analyses of projects, not {analysis!r}")
        project = analysis._project
        place = {"path": str(project.document.path), "design": project.design()}
        given.append(json.dumps({**place, "analysis": analysis._id, "timeout": timeout}))
    running: set[subprocess.Popen[bytes]] = set()
    with tempfile.TemporaryDirectory(prefix="setuav-runs-") as folder:
        workers = workers or max(1, (os.cpu_count() or 2) // 2)
        pool = ThreadPoolExecutor(workers)
        try:
            futures = {
                pool.submit(_run_apart, run, Path(folder) / f"{index}.json", running): index
                for index, run in enumerate(given)
            }
            if len(asked) > 1:
                _say(f"Running {len(asked)} analyses, {min(workers, len(asked))} at once")
            for future in as_completed(futures):
                index = futures[future]
                name = asked[index].name
                which = f"{name} ({index + 1} of {len(asked)})" if len(asked) > 1 else name
                error = future.result().error
                _say(
                    f"{which} done" if error is None else f"{which} failed: {_reason(error, name)}"
                )
            results = [future.result() for future in futures]
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            for process in list(running):
                process.kill()
            raise
        finally:
            pool.shutdown()
    for analysis, result in zip(asked, results, strict=True):
        if result._result is not None:
            analysis._project.session.api.add_solver_result(result._result)
    warn_of([(analysis.name, result) for analysis, result in zip(asked, results, strict=True)])
    return results


def _say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def _reason(error: OperationError, name: str) -> str:
    return str(error).removeprefix(f"{name} failed: ")


def _run_apart(asked: str, file: Path, running: set[subprocess.Popen[bytes]]) -> Result:
    """Run what is ``asked`` in a process that :func:`run_file` answers in, through
    ``file``."""
    from setuav_studio.operations import FAILED, OperationError
    from setuav_studio.plugin import module_command
    from setuav_studio.solver.results import SolverResult

    file.write_text(asked, encoding="utf-8")
    process = subprocess.Popen(
        module_command("setuav_studio.cli.job", "analysis", str(file)),
        env={**os.environ, **_ONE_THREAD},
        # It ends when this process does, which closes the pipe.
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    running.add(process)
    assert process.stdin is not None and process.stderr is not None
    with process.stdin, process.stderr:
        try:
            errors = process.stderr.read()
            process.wait()
        finally:
            running.discard(process)
    if process.returncode != 0:
        said = errors.decode(errors="replace").strip().splitlines()
        reason = said[-1] if said else f"it ended with code {process.returncode}"
        return Result(None, OperationError(FAILED, f"The analysis's process failed: {reason}"))
    given = json.loads(file.read_text(encoding="utf-8"))
    if "error" in given:
        return Result(None, OperationError(**given["error"]))
    return Result(SolverResult.from_dict(given["result"]))


def run_file(file: Path) -> None:
    """Run the analysis of the design :func:`run_all` wrote to ``file``, and write its
    result, or why it failed, there."""
    from setuav_studio.operations import OperationError

    asked = json.loads(file.read_text(encoding="utf-8"))
    project = Project.of(Path(asked["path"]), asked["design"])
    try:
        AnalysisItem(project, asked["analysis"]).run(timeout=asked["timeout"])
        given = {"result": project.document.results_of_config(asked["analysis"])[-1].to_dict()}
    except OperationError as error:
        given = {"error": error.to_dict()}
    file.write_text(json.dumps(given), encoding="utf-8")


__all__ = ["run_all", "run_file"]
