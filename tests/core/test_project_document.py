"""Unit tests for ProjectDocument lifecycle, persistence, undo/redo, and extension data."""

from __future__ import annotations

import json
import math
from importlib.metadata import version
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest

from setuav_studio.project import (
    ProjectChangedError,
    ProjectDocument,
    ProjectOpenError,
    ProjectSaveError,
    create_project,
    open_project,
    save_project,
)


def _archive(path: Path, data: dict[str, object], **members: str) -> Path:
    with ZipFile(path, "w") as zf:
        zf.writestr("project.json", json.dumps(data))
        for name, text in members.items():
            zf.writestr(name, text)
    return path


def test_create_project_builds_valid_archive(tmp_path: Path) -> None:
    suav_path = tmp_path / "airplane.suav"
    project = create_project(suav_path)

    assert project.modified
    assert project.name == "airplane"
    assert "name" not in project.data
    assert project.data["components"] == []
    assert project.data["plugins"] == []

    # Saving created project creates the file on disk
    save_project(project)
    assert suav_path.exists()
    assert not project.modified

    # Reject unsupported extensions
    with pytest.raises(ProjectSaveError):
        create_project(tmp_path / "test.unsupported")


def test_open_project_suav_archive(tmp_path: Path) -> None:
    archive_path = _archive(tmp_path / "archive.suav", {"format_version": "1.0", "components": []})

    project = open_project(archive_path)
    assert project.path == archive_path
    assert project.name == "archive"
    assert not project.modified


def test_only_a_suav_file_opens_or_saves(tmp_path: Path) -> None:
    data = {"format_version": "1.0", "components": []}
    (tmp_path / "project.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ProjectOpenError, match=r"zipped into a \.suav"):
        open_project(tmp_path / "project.json")
    with pytest.raises(ProjectOpenError, match=r"opens \.suav projects"):
        open_project(tmp_path)

    project = create_project(tmp_path / "plane.suav")
    with pytest.raises(ProjectSaveError, match="is not"):
        save_project(project, tmp_path / "project.json")


def test_open_project_errors(tmp_path: Path) -> None:
    # 1. Non-existent path
    with pytest.raises(ProjectOpenError):
        open_project(tmp_path / "does_not_exist.suav")

    # 2. Archive without project.json
    with ZipFile(tmp_path / "empty.suav", "w") as zf:
        zf.writestr("notes.txt", "")
    with pytest.raises(ProjectOpenError, match=r"no project\.json"):
        open_project(tmp_path / "empty.suav")

    # 3. Corrupt archive
    corrupt = tmp_path / "corrupt.suav"
    corrupt.write_bytes(b"not a valid zip file")
    with pytest.raises(ProjectOpenError):
        open_project(corrupt)


def test_save_rejects_read_only_project(tmp_path: Path) -> None:
    project = ProjectDocument(
        path=tmp_path / "ro.suav",
        data={"name": "read_only"},
        read_only=True,
    )
    with pytest.raises(ProjectSaveError):
        save_project(project)


def test_save_as_keeps_the_archives_other_files(tmp_path: Path) -> None:
    source = _archive(
        tmp_path / "uav.suav",
        {"format_version": "1.0", "components": []},
        **{"assets/airfoil.dat": "airfoil data"},
    )
    project = open_project(source)
    target_archive = tmp_path / "exported.suav"
    save_project(project, target_archive)

    assert project.path == target_archive
    with ZipFile(target_archive, "r") as zf:
        assert json.loads(zf.read("project.json")) == {
            "format_version": "1.1",
            "studio_version": version("setuav-studio"),
            "components": [],
        }
        assert zf.read("assets/airfoil.dat") == b"airfoil data"


def test_an_untitled_project_takes_no_files_from_a_file_at_its_path(tmp_path: Path) -> None:
    stranger = _archive(tmp_path / "Untitled.suav", {}, **{"notes.txt": "not mine"})
    project = create_project(stranger)
    project.untitled = True
    save_project(project, tmp_path / "mine.suav")
    with ZipFile(tmp_path / "mine.suav", "r") as zf:
        assert zf.namelist() == ["project.json"]


def test_extensions_roundtrip(tmp_path: Path) -> None:
    project = create_project(tmp_path / "ext_test.suav")
    project.data["components"] = [
        {
            "id": "wing-1",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "extensions": {"aero_plugin": {"cl_max": 1.4}},
        }
    ]
    project.data["extensions"] = {"mission_plugin": {"waypoints": [1, 2, 3]}}

    save_project(project)
    reloaded = open_project(project.path)
    assert reloaded.data["extensions"] == {"mission_plugin": {"waypoints": [1, 2, 3]}}
    assert reloaded.data["components"][0]["extensions"] == {"aero_plugin": {"cl_max": 1.4}}


def test_component_lookup_helpers() -> None:
    doc = ProjectDocument(
        Path("test.suav"),
        {
            "components": [
                {"id": "c1", "name": "Fuselage"},
                {"id": "c2", "name": "Wing", "attach_to": "c1"},
            ]
        },
    )
    assert doc.get_component("c1") == {"id": "c1", "name": "Fuselage"}
    assert doc.get_component("missing") is None

    # Non-list components fallback
    doc_corrupt = ProjectDocument(Path("test.suav"), {"components": "invalid"})
    assert doc_corrupt.get_component("c1") is None


def test_safe_json_serialization_numpy_and_paths(tmp_path: Path) -> None:
    project = create_project(tmp_path / "numpy_test.suav")
    project.data["parameters"] = {
        "float_val": np.float64(2.71828),
        "int_val": np.int32(100),
        "array_val": np.array([10.0, 20.0, 30.0]),
        "path_val": Path("/tmp/uav"),
        "set_val": {"alpha", "beta"},
    }
    save_project(project)

    reloaded = open_project(project.path)
    params = reloaded.data["parameters"]
    assert math.isclose(params["float_val"], 2.71828, rel_tol=1e-5)
    assert params["int_val"] == 100
    assert params["array_val"] == [10.0, 20.0, 30.0]
    assert params["path_val"] == "/tmp/uav"
    assert set(params["set_val"]) == {"alpha", "beta"}


def test_save_project_validation_prevents_corrupt_hierarchy(tmp_path: Path) -> None:
    project = create_project(tmp_path / "cyclic_test.suav")
    # Attachment cycle: A -> B -> A
    project.data["components"] = [
        {"id": "a", "name": "Comp A", "attach_to": "b"},
        {"id": "b", "name": "Comp B", "attach_to": "a"},
    ]
    with pytest.raises(ProjectSaveError):
        save_project(project)


def test_mass_properties() -> None:
    doc = ProjectDocument(
        Path("test.suav"),
        {
            "components": [
                {
                    "id": "c1",
                    "name": "Main Wing",
                    "type": "org.setuav.core:generic",
                    "mass": 2500.0,
                    "transform": {"position": {"x": 400.0, "y": 0.0, "z": 100.0}},
                    "local_cg_mm": {"x": 100.0, "y": 0.0, "z": 50.0},
                    "inertia_kg_m2": {"ixx": 0.1, "iyy": 0.2, "izz": 0.3},
                }
            ]
        },
    )
    mass_props = doc.mass_properties
    assert mass_props is not None
    assert math.isclose(mass_props.mass_kg, 2.5)
    assert math.isclose(mass_props.cg_body_m[0], 0.5)
    assert math.isclose(mass_props.cg_body_m[1], 0.0)
    assert math.isclose(mass_props.cg_body_m[2], 0.15)
    assert math.isclose(mass_props.inertia_cg_kg_m2.ixx, 0.1)
    assert math.isclose(mass_props.inertia_cg_kg_m2.iyy, 0.2)
    assert math.isclose(mass_props.inertia_cg_kg_m2.izz, 0.3)


def test_save_records_the_format_and_studio_version(tmp_path: Path) -> None:
    project = create_project(tmp_path / "plane.suav")
    project.data.pop("format_version")
    save_project(project)
    with ZipFile(tmp_path / "plane.suav") as archive:
        data = json.loads(archive.read("project.json"))
    assert data["format_version"] == "1.1"
    assert data["studio_version"] == version("setuav-studio")


@pytest.mark.parametrize(
    ("format_version", "message"),
    [
        (None, "no project format version"),
        (1, "no valid project format version"),
        ("2.0", "Update Setuav Studio"),
        ("0.9", "no longer reads"),
    ],
)
def test_open_rejects_a_format_of_another_major(
    tmp_path: Path, format_version: object, message: str
) -> None:
    path = _archive(tmp_path / "plane.suav", {"format_version": format_version, "components": []})
    with pytest.raises(ProjectOpenError, match=message):
        open_project(path)


def test_open_names_the_settings_of_an_older_studio_that_are_no_longer_used(
    tmp_path: Path,
) -> None:
    path = _archive(
        tmp_path / "plane.suav",
        {"$schema": "x", "components": [], "driver_groups": [], "assemblies": []},
    )
    with pytest.raises(ProjectOpenError) as refused:
        open_project(path)
    assert str(refused.value) == (
        "plane.suav has no project format version, so Studio does not open it. "
        "These settings in it are no longer used: assemblies, driver_groups."
    )


def test_open_warns_about_a_newer_minor(tmp_path: Path) -> None:
    path = _archive(
        tmp_path / "plane.suav",
        {"format_version": "1.4", "studio_version": "0.3.0", "components": []},
    )
    project = open_project(path)
    assert project.format_warning is not None
    assert "Setuav Studio 0.3.0" in project.format_warning


def test_open_project_respects_recompute_and_api_arguments(tmp_path: Path) -> None:
    from setuav_studio.api import ComponentTypeContribution, StudioAPI
    from setuav_studio.model.component import Component

    class _WingModel(Component):
        @property
        def custom_metric(self) -> float:
            return 42.0

    path = _archive(
        tmp_path / "plane.suav",
        {
            "format_version": "1.0",
            "components": [
                {"id": "main-wing", "type": "test:wing", "mass": 100.0},
                {
                    "id": "ballast",
                    "type": "test:mass",
                    "mass": 99.0,
                    "_expressions": {"mass": "= main_wing.custom_metric * 2"},
                },
            ],
        },
    )

    # Raw read (used by shell open + unsaved-changes diff) does not mutate or produce false errors.
    raw_doc = open_project(path, recompute=False)
    assert raw_doc.expression_diagnostics == []
    assert raw_doc.data["components"][1]["mass"] == 99.0

    # Opening with plugin API evaluates plugin model properties cleanly with zero diagnostics.
    api = StudioAPI()
    api.register_component_type(ComponentTypeContribution("test:wing", "Wing", model=_WingModel))
    hydrated = open_project(path, api=api)
    assert hydrated.expression_diagnostics == []
    assert hydrated.data["components"][1]["mass"] == 84.0


def test_saving_refuses_to_write_over_a_change_of_another_program(tmp_path: Path) -> None:
    path = tmp_path / "plane.suav"
    save_project(create_project(path))
    ours, theirs = open_project(path), open_project(path)
    save_project(theirs)
    save_project(ours)

    theirs.data["parameters"]["span"] = {"name": "span", "value": 2.0}
    save_project(theirs, path)
    with pytest.raises(ProjectChangedError, match=r"changed plane\.suav"):
        save_project(ours)
    assert "span" in open_project(path).data["parameters"]

    save_project(ours, tmp_path / "ours.suav")
    save_project(ours)
    save_project(theirs, overwrite=True)
