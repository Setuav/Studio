"""Projects as values for scripts: opened, copied, changed, analysed and saved."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest

from setuav_studio import (
    Formula,
    Length,
    Mass,
    Number,
    Pressure,
    Project,
    Velocity,
    analyses,
    run_all,
)
from setuav_studio.analyses import AerodynamicsOperatingPoint, AlphaSweep
from setuav_studio.components import LiftingSurface
from setuav_studio.operations import OperationError
from setuav_studio.script import Result
from setuav_studio.solver import SolverConfig, SolverResult
from setuav_studio.solver.results import SummaryItem
from setuav_studio.units import MEASURES, QUANTITIES
from tests._common import TEST_PROJECT_PATH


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


def test_fields_constants_and_formulas_are_set_and_read_by_their_names(project: Project) -> None:
    wing = project.main_wing
    project.half = Length(0.6, "m")
    wing.span = Formula("2 * half")
    project.half = 650
    assert (project.half, wing.span) == (650, 1300)
    assert "span = 1300.0 mm  =2 * half" in repr(wing)
    project.session.run("project.undo")
    assert wing.span == 1200

    # A cell of a table is a field of its row.
    wing.sections[0].tip_chord = Length(14, "cm")
    assert (wing.sections[-1].tip_chord, wing.tip_chord, len(wing.sections)) == (140, 140, 1)
    with pytest.raises(IndexError, match="has 1 rows"):
        _ = wing.sections[1]

    project.taper = Number(0.6)
    assert project.taper == 0.6
    del project.taper
    with pytest.raises(AttributeError, match="has no 'taper'"):
        _ = project.taper

    # A component by its id, and what the project itself has.
    assert project["#main-wing"].position_x == wing.position_x
    scope = project.document.get_scope(project.session.api)
    assert project.mass == pytest.approx(scope["total_mass"])


def test_a_value_carries_its_unit_and_is_set_in_that_of_its_field(project: Project) -> None:
    project.main_wing.span = 1200
    span = project.main_wing.span
    assert (span, span.unit, span.to("m")) == (1200, "mm", 1.2)
    assert (repr(span), str(span)) == ("Length(1200.0, 'mm')", "1200.0")
    project.main_wing.span = Length(1.4, "m")
    assert project.main_wing.span == 1400
    project.main_wing.span = 1.5 * Length(1, "m")
    assert project.main_wing.span == 1500
    assert project.mass.to("kg") == pytest.approx(project.mass / 1000)

    before = project.document.snapshot().data
    with pytest.raises(OperationError, match="Span takes Length, not Mass"):
        project.main_wing.span = Mass(3, "kg")
    with pytest.raises(OperationError, match="TE Thickness takes a plain number, not Length"):
        project.main_wing.te_thickness = Length(3, "mm")
    with pytest.raises(ValueError, match="Length has no unit 'kg'; it has mm, cm"):
        Length(3, "kg")
    with pytest.raises(OperationError, match="takes a number, not '2"):
        project.main_wing.span = "2 * half"
    assert project.document.data == before


def test_every_quantity_has_a_measure_that_survives_a_copy() -> None:
    assert set(MEASURES) == set(QUANTITIES)
    for quantity, measure in MEASURES.items():
        for unit in QUANTITIES[quantity].units.values():
            value = measure(2.0, unit.symbol)
            assert value.to(unit.id) == pytest.approx(2.0)
            assert (deepcopy(value), type(deepcopy(value))) == (value, measure)
    # A length in the unit of an altitude, which is in m.
    assert Length(120, "m").within("altitude", "Altitude") == 120


def test_a_component_is_added_and_deleted_by_its_name(project: Project) -> None:
    before = project.document.snapshot().data
    project.top_fin = LiftingSurface(span=300, root_chord=150, attach_to=project.fuselage)
    fin = project.top_fin
    assert (fin.span, fin.root_chord) == (300, 150)
    component = project.document.get_component("top-fin")
    assert component is not None
    assert (component["name"], component["attach_to"]) == ("Top Fin", "fuselage")
    project.session.run("project.undo")
    assert project.document.data == before, "adding it is one step"

    project.session.run("project.redo")
    del project.top_fin
    assert project.document.data == before

    # Nothing of one that is refused stays.
    with pytest.raises(AttributeError, match="did you mean span"):
        project.top_fin = LiftingSurface(spam=300)
    with pytest.raises(OperationError, match="above 0"):
        project.top_fin = LiftingSurface(span=-300)
    with pytest.raises(AttributeError, match="already has main_wing"):
        project.main_wing = LiftingSurface()
    with pytest.raises(AttributeError, match="cannot have the name 'TopFin'"):
        project.TopFin = LiftingSurface()
    assert project.document.data == before
    with pytest.raises(ImportError):
        from setuav_studio.components import LiftingSurfaces  # noqa: F401


def test_a_name_that_names_nothing_is_an_error_also_when_set(project: Project) -> None:
    before = project.document.snapshot().data
    with pytest.raises(AttributeError, match="did you mean span"):
        _ = project.main_wing.spn
    with pytest.raises(AttributeError, match="did you mean span"):
        project.main_wing.spn = 3
    with pytest.raises(AttributeError, match="did you mean main_wing"):
        _ = project.man_wing
    with pytest.raises(AttributeError, match=r"has no 'budget'\. A new constant is"):
        project.budget = 3
    with pytest.raises(AttributeError, match="has no 'budget'"):
        del project.budget
    with pytest.raises(AttributeError, match="set one of its fields"):
        project.main_wing = 3
    with pytest.raises(AttributeError, match="is not set"):
        project.mass = 3
    with pytest.raises(OperationError, match="above 0"):
        project.main_wing.span = -1
    assert project.document.data == before


def test_a_run_gives_its_result_and_leaves_the_project_as_it_was(project: Project) -> None:
    before = project.document.snapshot().data
    result = project.run(AerodynamicsOperatingPoint(alpha=2.0))
    assert result.cl == result.summary["cl"].value
    assert result.error is None and list(result.tables)
    assert project.document.data == before
    with pytest.raises(AttributeError, match="has no 'lift_drag'"):
        _ = result.lift_drag

    # One of the project's own runs with its settings.
    session = project.session
    solver = AerodynamicsOperatingPoint.solver_id
    name = session.run("analysis.add", solver=solver, name="Cruise")["name"]
    session.run("analysis.set", analysis=name, values={"alpha": 2.0})
    assert project.run(name).cl == pytest.approx(result.cl)
    assert session.run("analysis.get", analysis=name)["result"] == "none"


def test_analyses_are_named_by_the_end_of_their_ids(project: Project) -> None:
    assert {"LevelFlight", "AlphaSweep", "PropulsionOperatingPoint"} <= set(dir(analyses))
    assert "OperatingPoint" not in dir(analyses) and "Slice" not in dir(analyses)
    with pytest.raises(AttributeError, match="'AlphaSwep' is not one of Aerodynamics"):
        _ = analyses.AlphaSwep
    with pytest.raises(AttributeError, match="AlphaSweep has no field 'alfa_step'; did you mean"):
        AlphaSweep(alfa_step=2.0)
    with pytest.raises(OperationError, match="No analysis named 'Cruise'"):
        project.run("Cruise")
    with pytest.raises(OperationError, match="takes a number"):
        project.run(AerodynamicsOperatingPoint(alpha="2"))


def test_a_result_gives_its_quantities_as_measures() -> None:
    summary = {
        "speed": SummaryItem("speed", 36.0, unit="km/h", quantity_id="velocity"),
        "pressure": SummaryItem("pressure", 90.0, quantity_id="pressure"),
        "endurance": SummaryItem("endurance", 42.0, unit="min"),
        "feasible": SummaryItem("feasible", True),
    }
    result = Result(SolverResult(solver_id="x", config=SolverConfig("x"), summary=summary))
    assert (result.speed, result.speed.to("km/h")) == (Velocity(10, "m/s"), pytest.approx(36))
    assert (result.speed + 1, result.pressure) == (11, Pressure(90, "Pa"))
    assert (type(result.endurance), result.feasible) == (float, True)
    assert repr(result).splitlines()[0] == "speed = 10.0 m/s"


def test_runs_at_the_same_time_give_what_one_run_does_and_say_why_they_fail(
    project: Project,
) -> None:
    point = AerodynamicsOperatingPoint()
    wider = project.copy()
    wider.main_wing.span = project.main_wing.span + 200
    first, second = run_all([project, wider], point)
    (late,) = run_all([project], point, timeout=1e-6)
    assert first.cl == pytest.approx(project.run(point).cl)
    assert second.cl_over_cd > first.cl_over_cd
    assert "did not end within" in str(late.error)
    with pytest.raises(OperationError, match="did not end within"):
        _ = late.cl
