"""The project operations: create, open, save, check, undo."""

from __future__ import annotations

from pathlib import Path

import pytest

from setuav_studio.api import StudioAPI
from setuav_studio.operations import OperationError, Session


def _session() -> Session:
    return Session(StudioAPI())


def test_a_new_project_is_saved_opened_and_checked(tmp_path: Path) -> None:
    session = _session()
    path = tmp_path / "plane.suav"

    created = session.run("project.new", path=str(path))
    assert (created["name"], created["components"], created["modified"]) == ("plane", 0, False)
    assert not path.exists(), "written when saved"
    saved = session.run("project.save")
    assert saved["modified"] is False and path.is_file()

    other = _session()
    opened = other.run("project.open", path=str(path))
    assert opened["path"] == str(path.resolve())
    assert other.run("project.info")["read_only"] is False
    assert other.run("project.validate") == {"valid": True, "problems": []}


def test_save_as_moves_the_project_to_the_new_path(tmp_path: Path) -> None:
    session = _session()
    session.run("project.new", path=str(tmp_path / "a.suav"))
    session.run("project.save")

    saved = session.run("project.save", path=str(tmp_path / "b.suav"))

    assert saved["path"] == str((tmp_path / "b.suav").resolve())
    assert (tmp_path / "b.suav").is_file()


@pytest.mark.parametrize(
    ("operation", "code"),
    [
        ("project.info", "no_project"),
        ("project.save", "no_project"),
        ("project.undo", "no_project"),
    ],
)
def test_without_a_project_the_operations_say_so(operation: str, code: str) -> None:
    with pytest.raises(OperationError) as caught:
        _session().run(operation)
    assert caught.value.code == code


def test_a_new_project_keeps_existing_files_and_unsaved_work(tmp_path: Path) -> None:
    session = _session()
    existing = tmp_path / "taken.suav"
    existing.write_text("x")

    with pytest.raises(OperationError, match="already exists") as caught:
        session.run("project.new", path=str(existing))
    assert caught.value.code == "conflict"
    session.run("project.new", path=str(tmp_path / "a.suav"))
    project = session.project
    assert project is not None
    session.api.edit_project("Edit", lambda: project.data["parameters"].update(k=1.0))
    with pytest.raises(OperationError, match="unsaved changes"):
        session.run("project.new", path=str(tmp_path / "b.suav"))


def test_undo_and_redo_say_what_they_did(tmp_path: Path) -> None:
    session = _session()
    session.run("project.new", path=str(tmp_path / "a.suav"))
    project = session.project
    assert project is not None
    session.api.edit_project("Set k", lambda: project.data["parameters"].update(k=1.0))

    assert session.run("project.undo") == {"undone": "Set k"}
    assert project.data["parameters"] == {}
    assert session.run("project.redo") == {"redone": "Set k"}
    session.run("project.undo")
    with pytest.raises(OperationError, match="Nothing to undo") as caught:
        session.run("project.undo")
    assert caught.value.code == "conflict"


def test_validate_reports_the_projects_problems(tmp_path: Path) -> None:
    session = _session()
    session.run("project.new", path=str(tmp_path / "a.suav"))
    project = session.project
    assert project is not None
    project.plugin_issues = ["Missing plugin: org.test.gone"]

    report = session.run("project.validate")

    assert report["valid"] is False
    assert report["problems"] == [
        {
            "severity": "error",
            "source": "Plugins",
            "title": "Plugins",
            "message": "Missing plugin: org.test.gone",
            "target": None,
        }
    ]


def test_opening_upgrades_the_project_before_anything_reads_it(tmp_path: Path) -> None:
    path = tmp_path / "old.suav"
    session = _session()
    session.run("project.new", path=str(path))
    project = session.api.project
    assert project is not None
    project.data["old_layout"] = True
    session.run("project.save")

    api = StudioAPI()
    seen: list[bool] = []
    api.register_project_upgrader("test.rename", lambda data: bool(data.pop("old_layout", None)))
    api.register_project_deriver("test.read", lambda doc: seen.append("old_layout" in doc.data))
    Session(api).run("project.open", path=str(path))
    assert seen and not any(seen), "the derivers read only the upgraded layout"
