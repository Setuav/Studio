"""Projects as values for scripts: opened, copied, changed, analysed and saved."""

from __future__ import annotations

from pathlib import Path

import pytest

from setuav_studio import Project, run_all
from setuav_studio.operations import OperationError
from tests._common import TEST_PROJECT_PATH

_POLAR = "aerodynamics.operating_point"


@pytest.fixture
def project() -> Project:
    return Project.open(TEST_PROJECT_PATH)


def test_a_copy_changes_and_saves_on_its_own(project: Project, tmp_path: Path) -> None:
    span = project.main_wing.span
    before = project.document.snapshot().data
    copy = project.copy()
    copy.main_wing.span = span + 100
    assert (project.main_wing.span, copy.main_wing.span) == (span, span + 100)
    assert project.document.data == before

    with pytest.raises(OperationError, match="no file yet"):
        copy.save()
    copy.save(tmp_path / "wider.suav")
    copy.save()
    assert Project.open(tmp_path / "wider.suav").main_wing.span == span + 100


def test_fields_formulas_parameters_and_operations_by_their_names(project: Project) -> None:
    wing = project.main_wing
    project.do("parameter.set", name="half", value=600)
    wing.span = "= 2 * half"
    project.half = 650
    assert (project.half, wing.span) == (650, 1300)
    assert "= 2 * half" in repr(wing)
    project.undo()
    assert wing.span == 1200

    # What formulas read that is no field, and a field of a group.
    assert wing.mac == pytest.approx(project.do("field.get", field="main_wing.mac")["value"])
    assert project["main_wing"].x == wing.position_x
    assert project.mass == pytest.approx(
        project.document.get_scope(project.session.api)["total_mass"]
    )


def test_a_name_that_names_nothing_is_an_error_also_when_set(project: Project) -> None:
    before = project.document.snapshot().data
    with pytest.raises(AttributeError, match="did you mean span"):
        _ = project.main_wing.spn
    with pytest.raises(AttributeError, match="did you mean span"):
        project.main_wing.spn = 3
    with pytest.raises(AttributeError, match="did you mean main_wing"):
        _ = project.man_wing
    with pytest.raises(AttributeError, match="has no 'budget'"):
        project.budget = 3
    with pytest.raises(AttributeError, match="is not set"):
        project.mass = 3
    with pytest.raises(AttributeError, match=r"component\.add"):
        project.add(type="point_mass")
    with pytest.raises(OperationError, match="above 0"):
        project.main_wing.span = -1
    assert project.document.data == before


def test_a_run_gives_its_result_and_leaves_the_project_as_it_was(project: Project) -> None:
    before = project.document.snapshot().data
    result = project.run(_POLAR, alpha=2.0)
    assert result.cl == result.summary["cl"].value
    assert result.error is None and list(result.tables)
    assert project.document.data == before
    with pytest.raises(AttributeError, match="has no 'lift_drag'"):
        _ = result.lift_drag

    # One of the project's own runs with its settings.
    name = project.do("analysis.add", solver=_POLAR, name="Cruise")["name"]
    project.do("analysis.set", analysis=name, values={"alpha": 2.0})
    assert project.run(name).cl == pytest.approx(result.cl)
    assert project.run(name, alpha=4.0).cl > result.cl
    assert project.do("analysis.get", analysis=name)["result"] == "none"


def test_an_analysis_is_named_by_its_last_words(project: Project) -> None:
    with pytest.raises(OperationError, match="more than one analysis: org"):
        project.run("operating_point")
    with pytest.raises(OperationError, match=r"did you mean org\.setuav\.aerodynamics"):
        project.run("alpha_swep")
    with pytest.raises(OperationError, match="did you mean alpha"):
        project.run(_POLAR, alfa=2.0)


def test_runs_at_the_same_time_give_what_one_run_does_and_say_why_they_fail(
    project: Project,
) -> None:
    wider = project.copy()
    wider.main_wing.span = project.main_wing.span + 200
    first, second, late = run_all(
        [project.job(_POLAR), wider.job(_POLAR), project.job(_POLAR, timeout=1e-6)]
    )
    assert first.cl == pytest.approx(project.run(_POLAR).cl)
    assert second.cl_over_cd > first.cl_over_cd
    assert "did not end within" in str(late.error)
    with pytest.raises(OperationError, match="did not end within"):
        _ = late.cl
