"""A project's data goes from the version it was saved in to the current one, step by step."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from setuav_studio.api import ProjectUpgradeStep, StudioAPI
from setuav_studio.project import (
    ProjectDocument,
    ProjectOpenError,
    ProjectSaveError,
    create_project,
    open_project,
    save_project,
)
from tests._common import read_archive, write_archive

_PLUGIN = "com.acme.tools"


def _saved(path: Path, **data: Any) -> Path:
    save_project(create_project(path))
    write_archive(path, {**read_archive(path), **data})
    return path


def _open(path: Path, *steps: ProjectUpgradeStep) -> tuple[StudioAPI, ProjectDocument]:
    api = StudioAPI()
    api.register_project_upgrades(_PLUGIN, steps)
    api._host.set_project(open_project(path))
    assert api.project is not None
    return api, api.project


def _rename(old: str, new: str) -> ProjectUpgradeStep:
    """A step that relies on the version: it fails on data without ``old``."""

    def step(data: dict[str, Any]) -> bool:
        data[new] = data.pop(old)
        return True

    return step


_STEPS = (_rename("a", "b"), _rename("b", "c"), _rename("c", "d"))


@pytest.mark.parametrize(
    ("saved", "key"), [({}, "a"), ({_PLUGIN: 1}, "b"), ({_PLUGIN: 2}, "c"), ({_PLUGIN: 3}, "d")]
)
def test_only_the_steps_the_project_is_behind_by_run(
    tmp_path: Path, saved: dict[str, int], key: str
) -> None:
    path = _saved(tmp_path / "plane.suav", data_versions=saved, **{key: 5})

    api, project = _open(path, *_STEPS)

    assert project.data["d"] == 5
    assert project.data["data_versions"][_PLUGIN] == 3
    assert project.modified == (key != "d")
    assert read_archive(path)[key] == 5, "the file changes when it is saved"

    save_project(project, api=api)
    _api, again = _open(path, *_STEPS)
    assert again.data["d"] == 5
    assert not again.modified


def test_a_project_without_a_version_that_needs_no_change_is_not_modified(tmp_path: Path) -> None:
    path = _saved(tmp_path / "plane.suav", data_versions={})

    _api, project = _open(path, lambda _data: False)

    assert not project.modified


def test_data_of_a_later_version_opens_read_only_and_untouched(tmp_path: Path) -> None:
    path = _saved(tmp_path / "plane.suav", data_versions={_PLUGIN: 4}, a=5)

    api, project = _open(path, *_STEPS)

    assert project.read_only
    assert project.data["a"] == 5
    assert project.data["data_versions"][_PLUGIN] == 4
    assert "newer plugin com.acme.tools" in (project.format_warning or "")
    with pytest.raises(ProjectSaveError, match="read-only"):
        save_project(project, api=api)


def test_the_data_of_a_plugin_that_is_missing_waits_for_it(tmp_path: Path) -> None:
    path = _saved(tmp_path / "plane.suav", data_versions={_PLUGIN: 1}, b=5)
    api = StudioAPI()
    api._host.set_project(open_project(path))
    project = api.project
    assert project is not None
    save_project(project, api=api)
    assert (project.data["b"], project.data["data_versions"][_PLUGIN]) == (5, 1)
    api._host.mark_project_saved()

    api.register_project_upgrades(_PLUGIN, _STEPS)

    assert project.data["d"] == 5
    assert project.modified


def test_the_edits_made_before_a_step_ran_are_not_undone_after_it(tmp_path: Path) -> None:
    path = _saved(tmp_path / "plane.suav", a=5)
    api = StudioAPI()
    api._host.set_project(open_project(path))
    project = api.project
    assert project is not None
    api.edit_project("Change", lambda: project.data.update(a=6))

    api.register_project_upgrades(_PLUGIN, _STEPS)

    assert not api.can_undo
    assert (project.data["d"], project.modified) == (6, True)


@pytest.mark.parametrize("versions", [[1], {_PLUGIN: "1"}, {_PLUGIN: -1}, {_PLUGIN: True}])
def test_a_file_whose_versions_are_no_numbers_does_not_open(tmp_path: Path, versions: Any) -> None:
    path = _saved(tmp_path / "plane.suav", data_versions=versions)

    with pytest.raises(ProjectOpenError, match="data versions"):
        open_project(path)
