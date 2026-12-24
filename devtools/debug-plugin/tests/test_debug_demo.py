"""The demo script, run as Studio runs it."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from setuav_debug import DebugPlugin
from setuav_debug.demo import add_demo_script

from setuav_studio import Length
from setuav_studio.operations import Session
from setuav_studio.project import create_project, save_project
from setuav_studio.script import Project
from setuav_studio.script.launch import Ended
from setuav_studio.testing import activate, studio


def test_the_demo_script_runs_to_its_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MPLBACKEND", "Agg")
    api = studio()
    activate(DebugPlugin(), api)
    add_demo_script(api)
    assert api.scripts() == []

    document = create_project(tmp_path / "demo.suav")
    save_project(document)
    api._host.set_project(document)
    add_demo_script(api)
    (script,) = api.scripts()

    ended, said = _run(api, script)
    assert ended.failure is None, said
    assert "Warning" in said and "Failed" in said and "Making Sample Report" in said
    project: Any = Project(Session(api))
    assert project.crate_flag.height == Length.mm(240)
    assert project.demo_files.total_mass.g == 90
    assert (tmp_path / "demo files" / "Sample Report" / "report.md").is_file()
    (saved,) = document.script_results.values()
    assert (len(saved.tables), len(saved.plots)) == (2, 2)

    ended, _said = _run(api, script)
    assert ended.failure is not None and "already has crate" in str(ended.failure)
    api.undo()
    assert document.data["components"] == [] and api.parameters() == []


def _run(api: Any, script: str) -> tuple[Ended, str]:
    """How ``script`` ended, given 2 when it asks, and what it printed."""
    printed: list[str] = []
    ends: list[Ended | None] = []
    api.run_script(
        script,
        on_output=printed.append,
        on_ask=lambda: api.answer_script("2"),
        on_end=ends.append,
    )
    deadline = time.monotonic() + 40
    while not ends:
        assert time.monotonic() < deadline
        api.tasks.wait_for_done(0.05)
    assert ends[0] is not None
    return ends[0], "".join(printed)
