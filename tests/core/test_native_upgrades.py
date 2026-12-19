"""Project upgrades the core itself defines."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from setuav_studio.api import NameTakenError, StudioAPI
from setuav_studio.project import create_project, open_project, save_project


def test_opening_a_project_drops_unused_parameter_relations_and_driver_groups(
    tmp_path: Path,
) -> None:
    path = tmp_path / "project.json"
    save_project(create_project(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["parameter_relations"] = [{"id": "wing-sizing"}]
    data["driver_groups"] = [{"id": "wing-drivers"}]
    path.write_text(json.dumps(data), encoding="utf-8")

    api = StudioAPI()
    api._host.set_project(open_project(path))

    project = api.project
    assert project is not None
    assert "parameter_relations" not in project.data
    assert "driver_groups" not in project.data
    assert project.modified


def test_opening_a_project_makes_its_constraints_records(tmp_path: Path) -> None:
    path = tmp_path / "project.json"
    save_project(create_project(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["components"] = [{"id": "c_1", "name": "Wing"}]
    data["constraints"] = [
        {
            "id": "c_1",
            "name": "Light",
            "expression": "total_mass < 2000",
            "severity": "error",
            "enabled": True,
            "description": "",
        }
    ]
    path.write_text(json.dumps(data), encoding="utf-8")

    api = StudioAPI()
    api._host.set_project(open_project(path))

    project = api.project
    assert project is not None
    assert "constraints" not in project.data
    assert project.records == [
        {
            "id": "c_1_2",
            "type": "org.setuav.core:constraint",
            "name": "Light",
            "parameters": {
                "expression": "total_mass < 2000",
                "severity": "error",
                "enabled": True,
                "description": "",
            },
        }
    ], "its id stays unless a component has it"
    assert project.modified
    record = project.records[0]
    api.set_field(record, "severity", "warning")
    with pytest.raises(ValueError, match="one of"):
        api.set_field(record, "severity", "fatal")
    api.rename_record("c_1_2", "Lighter")
    assert record["name"] == "Lighter"


def test_a_project_has_any_number_of_constraints(tmp_path: Path) -> None:
    api = StudioAPI()
    api._host.set_project(create_project(tmp_path / "project.json"))

    first = api.add_record("org.setuav.core:constraint", name="A")
    second = api.add_record("org.setuav.core:constraint", name="B")

    assert first["id"] != second["id"]
    with pytest.raises(NameTakenError):
        api.rename_record(second["id"], "A")
