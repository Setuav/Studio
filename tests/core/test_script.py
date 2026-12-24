"""Projects as values for scripts: opened, copied, changed, analysed and saved."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

# Before a test draws text with Qt, as in a script's process: the FreeType Matplotlib has
# of its own fails when it is loaded after the system's, which Qt takes.
import matplotlib.ft2font  # noqa: F401
import pytest

from setuav_studio import (
    Angle,
    Chart,
    Column,
    Curve,
    Duration,
    Formula,
    Length,
    Mass,
    Number,
    Pressure,
    Project,
    Table,
    Velocity,
    analyses,
    components,
    plot,
    records,
    run_all,
    save,
)
from setuav_studio.analyses import AerodynamicsOperatingPoint, AlphaSweep, ControlDeflection
from setuav_studio.components import ControlSurface, LiftingSurface, Propulsor
from setuav_studio.operations import OperationError
from setuav_studio.records import Constraint
from setuav_studio.script import Result
from setuav_studio.script.results import warn_of
from setuav_studio.solver import SolverConfig, SolverResult
from setuav_studio.solver.results import SummaryItem, TableColumn, TableDefinition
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
    project.half = Length.m(0.6)
    wing.span = Formula(2 * project.half)
    project.half = 650
    assert (project.half, wing.span) == (650, 1300)
    assert "span = 1300.0 mm  =2 * half" in repr(wing)
    project.session.run("project.undo")
    assert wing.span == 1200
    # Without Formula it is the value as it is now.
    wing.span = 2 * project.half
    project.half = 650
    assert wing.span == 1200

    # A cell of a table is a field of its row, and formulas follow it by its name.
    wing.sections[0].tip_chord = Length.cm(14)
    assert (wing.sections[-1].tip_chord, wing.tip_chord, len(wing.sections)) == (140, 140, 1)
    project.root = Formula(wing.sections[0].tip_chord * 2)
    wing.sections[0].tip_chord = 150
    assert (project.root, str(project.root)) == (300, "300.0 mm")
    with pytest.raises(IndexError, match="has 1 rows"):
        _ = wing.sections[1]

    project.taper = Number(0.6)
    assert project.taper == 0.6
    del project.taper
    with pytest.raises(AttributeError, match="has no 'taper'"):
        _ = project.taper

    scope = project.document.get_scope(project.session.api)
    assert project.mass.g == pytest.approx(scope["total_mass"])
    project.fuel = Formula(project.mass / 10)
    now: Any = project
    assert now.fuel.g == pytest.approx(project.mass.g / 10)


def test_an_airfoil_is_searched_for_and_set(project: Project) -> None:
    from setuav_studio.catalog import airfoils

    found = airfoils.search("sd70")
    assert "sd7037" in [each.id for each in found]
    assert [each.id for each in airfoils.search("wortmann 63-137 airfoil")] == ["fx63137"]
    section = project.main_wing.sections[0]
    section.tip_airfoil = next(each for each in found if each.id == "sd7037")
    assert project.main_wing.sections[0].tip_airfoil["name"] == "sd7037"
    section.root_airfoil = airfoils.search("NACA 4415")[0]
    assert section.root_airfoil == "4415"


def test_rows_are_added_and_removed_as_the_editor_does(project: Project) -> None:
    sections = project.main_wing.sections
    span = project.main_wing.span
    tip = sections.append()
    # The new one goes on from the tip there was.
    assert len(sections) == 2 and tip == sections[1]
    assert tip.root_chord == sections[0].tip_chord
    tip.span = Length.mm(200)
    project.session.run("project.undo")
    project.session.run("project.undo")
    assert (len(sections), project.main_wing.span) == (1, span)

    sections.append().span = Length.mm(150)
    sections.append()
    del sections[-1]
    assert (len(sections), sections[-1].span) == (2, 150)
    with pytest.raises(IndexError, match="has 2 rows"):
        del sections[2]
    del sections[0]
    with pytest.raises(OperationError):
        del sections[0]  # A wing has one at least.
    assert len(sections) == 1


def test_a_value_is_set_in_the_unit_of_its_field_and_nothing_else(project: Project) -> None:
    project.main_wing.span = Length.m(1.4)
    assert project.main_wing.span == 1400
    project.main_wing.span = 1.5 * Length.m(1)
    assert project.main_wing.span.mm == 1500

    before = project.document.snapshot().data
    with pytest.raises(OperationError, match="Span takes Length, not Mass"):
        project.main_wing.span = Mass.kg(3)
    with pytest.raises(OperationError, match="TE Thickness takes a plain number, not Length"):
        project.main_wing.te_thickness = Length.mm(3)
    with pytest.raises(OperationError, match="takes a number, not '2"):
        project.main_wing.span = "2 * half"
    with pytest.raises(OperationError, match="takes values of another project"):
        project.main_wing.span = Formula(2 * project.copy().main_wing.root_chord)
    assert project.document.data == before


def test_choices_are_named_and_a_text_is_none(project: Project) -> None:
    wing = project.main_wing
    wing.section_align = LiftingSurface.section_align.xz
    assert wing.section_align == LiftingSurface.section_align.xz
    drivers = LiftingSurface.planform_drivers
    wing.planform_drivers = [drivers.area, drivers.span, drivers.taper_ratio]
    assert wing.planform_drivers == [drivers.area, drivers.span, drivers.taper_ratio]
    assert "minus_x" in dir(Propulsor.thrust_direction)
    assert [str(choice) for choice in LiftingSurface.mirror][:2] == ["single", "xz"]

    before = project.document.snapshot().data
    for wrong, example in (("normal", "normal"), (LiftingSurface.mirror.single, "xz")):
        written = rf"\(xz, normal\), written as LiftingSurface.section_align.{example}, not"
        with pytest.raises(OperationError, match=written):
            wing.section_align = wrong
    with pytest.raises(OperationError, match=r"written as LiftingSurface.planform_drivers\."):
        wing.planform_drivers = ["span"]
    with pytest.raises(OperationError, match=r"written as Fuselage.segments.method\.\w+, not"):
        project.fuselage.segments[0].method = "wrong"
    with pytest.raises(OperationError, match="Symmetry is not set directly"):
        project.aileron.mirror = "xz"
    with pytest.raises(OperationError, match="Span has no choices"):
        wing.span = LiftingSurface.mirror.xz
    with pytest.raises(AttributeError, match="'xy' is not one of xz, normal"):
        _ = LiftingSurface.section_align.xy
    assert project.document.data == before


@pytest.mark.parametrize("module", [components, records, analyses])
def test_every_choice_of_every_kind_has_a_name_of_its_own(module: object) -> None:
    from setuav_studio.kinds import Choices

    for name in dir(module):
        made = getattr(module, name)
        for key, choices in vars(made).items():
            if isinstance(choices, Choices):
                names = [choice.name for choice in choices]
                assert names and all(each.isidentifier() for each in names), (name, key, names)
                values = [choice.value for choice in choices]
                assert len(set(values)) == len(values), (name, key)


def test_a_component_is_added_and_deleted_by_its_name(project: Project) -> None:
    before = project.document.snapshot().data
    project.top_fin = LiftingSurface(
        span=Length.mm(300), root_chord=150, attach_to=project.fuselage
    )
    fin = project.top_fin
    assert (fin.span, fin.root_chord, fin.name) == (300, 150, "top_fin")
    component = project.document.get_component("top-fin")
    assert component is not None and component["attach_to"] == "fuselage"
    assert [wing.name for wing in project.find(LiftingSurface)][-1] == "top_fin"
    assert fin in project.find(LiftingSurface)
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
    with pytest.raises(TypeError, match="attaches to a component, not 'fuselage'"):
        project.top_fin = LiftingSurface(attach_to="fuselage")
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
    given: Any = project
    with pytest.raises(AttributeError, match="is not set"):
        given.mass = 3
    with pytest.raises(OperationError, match="above 0"):
        given.main_wing.span = -1
    assert project.document.data == before


def test_what_a_project_has_is_listed_for_completion(project: Project) -> None:
    project.half = Length(600)
    project.cruise = AerodynamicsOperatingPoint()
    assert {"main_wing", "half", "cruise", "find", "mass"} <= set(dir(project))
    assert {"span", "sections", "position_x", "name"} <= set(dir(project.main_wing))
    assert {"tip_chord", "span"} <= set(dir(project.main_wing.sections[0]))
    assert {"alpha", "run", "result"} <= set(dir(project.cruise))
    for item in (project, project.main_wing, project.main_wing.sections[0]):
        assert not any("." in name or "[" in name for name in dir(item))


def test_a_constraint_is_a_rule_studio_reports_while_it_does_not_hold(project: Project) -> None:
    limit = Mass(project.mass.g + 100)
    project.weight_limit = Constraint(
        project.mass < limit, severity=Constraint.severity.error, description="Hand launch"
    )
    rule = project.weight_limit
    assert (rule.passed, rule.message, project.problems()) == (True, "", [])
    rule.expression = project.mass < limit - 200
    assert not rule.passed and "exceeds by 100" in rule.message
    (problem,) = project.problems()
    assert (problem.title, problem.source, problem.severity) == (
        "weight_limit",
        "Constraint",
        "error",
    )
    checked = project.session.run("project.validate")
    assert checked["valid"] is False and checked["problems"][0]["message"] == rule.message
    rule.enabled = False
    assert rule.passed and project.problems() == []
    assert project.find(Constraint) == [rule]
    del project.weight_limit

    before = project.document.snapshot().data
    with pytest.raises(TypeError, match="takes a comparison of the project's values"):
        project.weight_limit = Constraint(project.main_wing.span == 3)
    with pytest.raises(ValueError, match="values of another project"):
        project.weight_limit = Constraint(project.copy().mass < limit)
    assert project.document.data == before


def test_what_a_script_adds_is_shown_as_it_is_written(project: Project) -> None:
    project.on_kanat = LiftingSurface(name="Ön Kanat", attach_to=project.fuselage)
    project.kutle_olcutu = Constraint(project.mass < Mass.kg(9), name="Kütle Ölçütü")
    project.dusuk_seyir = AlphaSweep(name="Düşük Seyir")
    project.arka_kanat = LiftingSurface(attach_to=project.fuselage)
    names = [project.on_kanat, project.kutle_olcutu, project.dusuk_seyir, project.arka_kanat]
    assert [item.name for item in names] == [
        "Ön Kanat",
        "Kütle Ölçütü",
        "Düşük Seyir",
        "arka_kanat",
    ]
    before = project.document.snapshot().data
    for made in (LiftingSurface(name="Kuyruk"), AlphaSweep(name="Kuyruk")):
        with pytest.raises(ValueError, match="'Kuyruk' is kuyruk in scripts and formulas, not fin"):
            project.fin = made
    assert project.document.data == before


def test_an_analysis_belongs_to_the_project_and_keeps_its_result(project: Project) -> None:
    project.cruise = AerodynamicsOperatingPoint(alpha=Angle.deg(2), velocity=Velocity.km_h(54))
    cruise = project.cruise
    assert (cruise.name, cruise.alpha.deg, cruise.velocity.m_s) == ("cruise", 2.0, 15.0)
    assert cruise.method == AerodynamicsOperatingPoint.method.aero_buildup
    with pytest.raises(OperationError, match="cruise has no result; run it"):
        _ = cruise.result
    result = cruise.run()
    assert result.cl == project.cruise.result.cl
    assert "cl = " in repr(result) and result.error is None and len(result.tables)
    with pytest.raises(AttributeError, match="has no 'lift_drag'"):
        _ = result.lift_drag
    cruise.alpha = 4
    assert cruise.run().cl > result.cl
    assert project.find(AerodynamicsOperatingPoint) == [cruise]

    before = project.document.snapshot().data
    with pytest.raises(AttributeError, match="cruise has no field 'alfa'; did you mean alpha"):
        cruise.alfa = 3
    with pytest.raises(OperationError, match="takes Angle, not Length"):
        cruise.alpha = Length(3)
    with pytest.raises(OperationError, match="takes a value, not a formula"):
        cruise.alpha = Formula(project.main_wing.sweep * 2)
    with pytest.raises(AttributeError, match="already has cruise"):
        project.cruise = AlphaSweep()
    assert project.document.data == before
    # One made in the user interface has a name of the same kind.
    project.session.run("analysis.add", solver=AlphaSweep.type_id, name="Climb Polar")
    assert project.climb_polar.name == "Climb Polar"
    del project.cruise
    assert project.document.data["solver_results"] == {}


def test_the_center_of_gravity_follows_the_design(project: Project) -> None:
    before = project.cg
    x, y, z = project.session.api.get_aircraft_mass_properties().cg_body_m
    assert before == (Length.m(x), Length.m(y), Length.m(z))
    assert str(before).startswith(f"x = {before.x.mm:.1f} mm, y = ")
    project.lipo_battery.position_x = project.lipo_battery.position_x + Length.mm(50)
    assert project.cg.x > before.x


def test_what_analyses_warn_of_is_said_once() -> None:
    def result(*said: str) -> Result:
        config = SolverConfig("org.test:solver", "Cruise")
        return Result(SolverResult("r", config, warnings=list(said)))

    failed = Result(None, OperationError("failed", "It failed"))
    ran = [("cruise", result("Not balanced.")), ("cruise", result()), ("cruise", failed)]
    ran += [("cruise", result("Not balanced.", "Only a guess."))]
    with pytest.warns(UserWarning) as caught:
        warn_of(ran)
        warn_of(ran[:1])
    assert [str(each.message) for each in caught] == [
        "cruise (1, 4 of 4): Not balanced.",
        "cruise (4 of 4): Only a guess.",
        "cruise: Not balanced.",
    ]


def test_an_optional_field_is_emptied_with_none(project: Project) -> None:
    battery = project.lipo_battery
    battery.pack_mass = None
    computed = battery.mass
    battery.pack_mass = Mass.g(900)
    assert battery.mass == 900 != computed
    battery.pack_mass = None
    assert (battery.pack_mass, battery.mass) == (computed, computed)
    with pytest.raises(OperationError, match="Span takes a number, not None"):
        project.main_wing.span = None


def test_things_are_renamed(project: Project) -> None:
    project.half = Formula(project.fuselage.mass / 2)
    fuselage = project.fuselage
    fuselage.name = "Ana Gövde"
    assert project.ana_govde == fuselage and fuselage.name == "Ana Gövde"
    # A formula goes on following it.
    assert project.half == fuselage.mass / 2
    with pytest.raises(OperationError, match="Another component is named"):
        fuselage.name = "Main Wing"

    project.cruise = AerodynamicsOperatingPoint()
    project.cruise.name = "Fast Cruise"
    assert project.fast_cruise.name == "Fast Cruise"
    project.light = Constraint(project.mass < Mass.kg(9))
    project.light.name = "Light enough"
    assert project.light.name == "Light enough"
    with pytest.raises(AttributeError, match="no field"):
        project.main_wing.sections[0].name = "Root"


def test_a_motor_is_searched_for_and_picked(project: Project) -> None:
    from setuav_studio.catalog import motors, propellers

    found = motors.search("sunnysky x2216")
    assert found and all("X2216" in str(motor) for motor in found)
    light = min(found, key=lambda motor: motor.mass)
    project.puller = Propulsor(motor=light, propeller=propellers.search("apc 10x4.7")[0])
    puller = project.puller
    assert (puller.motor_kv, puller.motor_mass) == (light.kv, light.mass)
    assert puller.propeller_diameter == Length.inch(10)
    assert {"motor", "propeller"} <= set(dir(puller))
    with pytest.raises(OperationError, match="No propeller"):
        puller.propeller = light
    with pytest.raises(AttributeError, match=r"found with motors\.search"):
        _ = motors.x2216
    with pytest.raises(AttributeError, match=r"has no 'weight'; it has .*mass"):
        _ = light.weight


def test_a_plugins_operations_and_catalogs_are_used_by_name(
    project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    from setuav_studio import catalog, operations
    from setuav_studio.api import CatalogContribution, OperationContribution, ParameterField
    from setuav_studio.script import commands

    def text(key: str) -> ParameterField:
        return ParameterField(key=key, field_type=str, default="", allow_formula=False)

    done: list[dict[str, str]] = []
    for api in (project.session.api, (offered := operations.Session.headless()).api):
        for verb, inputs in (("pick", ("record", "path", "entry")), ("weigh", ("part",))):
            api.register_operation(
                OperationContribution(
                    f"tools.{verb}",
                    verb,
                    f"Does {verb}.",
                    lambda _session, given: done.append(given) or len(done),
                    inputs=tuple(map(text, inputs)),
                )
            )
        api.register_catalog(CatalogContribution("bolts", lambda: {"m3": "M3 x 8"}, "tools.pick"))
    monkeypatch.setattr(operations.Session, "headless", lambda: offered)
    commands._groups.cache_clear()
    catalog._catalogs.cache_clear()
    try:
        from setuav_studio.catalog import bolts
        from setuav_studio.operations import tools

        assert (dir(tools), dir(bolts), str(bolts.m3)) == (
            ["pick", "weigh"],
            ["m3", "search"],
            "m3 (M3 x 8)",
        )
        assert tools.weigh(project, part=project.main_wing) == 1
        project.main_wing.sections[0].bolt = bolts.m3
        wing = project.main_wing._name
        assert done == [{"part": wing}, {"record": wing, "path": "sections[0].bolt", "entry": "m3"}]
        assert "Does weigh." in (tools.weigh.__doc__ or "")
        assert [each.id for each in bolts.search("x M3")] == ["m3"] and not bolts.search("m4")
        with pytest.raises(TypeError, match="takes a project first"):
            tools.weigh(project.main_wing)
        with pytest.raises(AttributeError, match="tools has no 'wiegh'; it has pick, weigh"):
            _ = tools.wiegh
        with pytest.raises(AttributeError, match="'m4' is not one of bolts: m3"):
            _ = bolts.m4
        # What Studio's own do, a script does by the project itself.
        with pytest.raises(ImportError):
            from setuav_studio.operations import component  # noqa: F401
    finally:
        commands._groups.cache_clear()
        catalog._catalogs.cache_clear()


def test_an_analysis_of_a_component_takes_it_and_no_name(project: Project) -> None:
    project.roll = ControlDeflection(control_surface=project.aileron)
    assert project.roll.control_surface == project.find(ControlSurface)[0]
    with pytest.raises(OperationError, match=r"takes a component, such as project\.aileron"):
        project.roll.control_surface = "aileron"


def test_analyses_are_named_by_the_end_of_their_ids() -> None:
    assert {"LevelFlight", "AlphaSweep", "PropulsionOperatingPoint"} <= set(dir(analyses))
    assert "OperatingPoint" not in dir(analyses) and "Slice" not in dir(analyses)
    with pytest.raises(AttributeError, match="'AlphaSwep' is not one of Aerodynamics"):
        _ = analyses.AlphaSwep
    with pytest.raises(AttributeError, match="AlphaSweep has no field 'alfa_step'; did you mean"):
        AlphaSweep(alfa_step=2.0)


def test_a_result_gives_its_quantities_as_measures(tmp_path: Path) -> None:
    summary = {
        "speed": SummaryItem("speed", 36.0, unit="km/h", quantity_id="velocity"),
        "pressure": SummaryItem("pressure", 90.0, quantity_id="pressure"),
        "endurance": SummaryItem("endurance", 42.0, unit="min"),
        "feasible": SummaryItem("feasible", True),
    }
    table = TableDefinition(
        "polar",
        "Polar",
        [TableColumn("speed", "Airspeed", "km/h"), TableColumn("cl", "CL")],
        {"speed": [36.0, 72.0], "cl": [0.4, 0.123456789]},
    )
    solved = SolverResult("x", SolverConfig("x"), summary=summary, tables={"polar": table})
    result = Result(solved)
    assert result.speed == Velocity.m_s(10) and result.speed.km_h == pytest.approx(36)
    assert (result.speed + 1, result.pressure) == (11, Pressure.Pa(90))
    assert (result.endurance, result.feasible) == (Duration.h(0.7), True)
    assert repr(result).splitlines()[::2] == ["speed = 10.0 m/s", "endurance = 42.0 min"]

    polar = result.tables.polar
    assert [(row.speed.m_s, row.cl) for row in polar] == [(10, 0.4), (20, 0.123456789)]
    assert (polar.speed.m_s, polar.speed.numbers, polar.cl[0]) == ([10, 20], [36, 72], 0.4)
    assert (dir(polar), polar[-1].cl, max(polar.speed)) == (
        ["cl", "speed", "to_csv"],
        polar.cl[1],
        20,
    )
    with pytest.raises(AttributeError, match="has no 'cd'; it has cl, speed, to_csv"):
        _ = polar.cd
    with pytest.raises(AttributeError, match="has no 'mm'; its units are m_s, km_h"):
        _ = polar.speed.mm
    polar.to_csv(tmp_path / "polar.csv")
    with (tmp_path / "polar.csv").open(encoding="utf-8", newline="") as file:
        assert list(csv.reader(file)) == [
            ["Airspeed [km/h]", "CL"],
            ["36.0", "0.4"],
            ["72.0", "0.123456789"],
        ]


def _spans() -> Table:
    return Table(
        "Spans",
        span=Column("Wing span", [Length.m(1.2), Length.m(1.4), Length.m(1.6)]),
        stall=[Velocity.m_s(9), None, Velocity.km_h(29)],
        mass=Column("Mass", [Mass.kg(1.7), Mass.kg(1.8), Mass.kg(1.9)]),
        flies=[True, True, False],
    )


def test_a_script_makes_tables_of_its_own(tmp_path: Path) -> None:
    table = _spans()
    assert (table.span.numbers, table.span.label) == ([1200, 1400, 1600], "Wing span [mm]")
    assert table[2].stall.km_h == pytest.approx(29)
    assert (table.stall[1], table.stall.label) == (None, "stall [m/s]")
    assert Table("Copy", span=table.span).span.numbers == table.span.numbers
    table.to_csv(tmp_path / "spans.csv")
    assert (tmp_path / "spans.csv").read_text(encoding="utf-8").splitlines()[:2] == [
        "Wing span [mm],stall [m/s],Mass [g],flies",
        "1200.0,9.0,1700.0,True",
    ]
    assert str(table).splitlines() == [
        "Spans",
        "Wing span        stall     Mass   flies",
        "  1200 mm        9 m/s   1700 g    True",
        "  1400 mm            -   1800 g    True",
        "  1600 mm   8.0556 m/s   1900 g   False",
    ]
    assert str(table[2]) == "span = 1600 mm, stall = 8.0556 m/s, mass = 1900 g, flies = False"
    with pytest.raises(ValueError, match="differ in length: a 1, b 2"):
        Table("T", a=[1], b=[1, 2])
    with pytest.raises(ValueError, match="mixed takes Length, not Mass"):
        Table("T", mixed=[Length.m(1), Mass.kg(1)])


def test_a_chart_has_what_studio_draws(tmp_path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import colors, pyplot

    table = _spans()
    chart = Chart(
        "Effect of the span",
        x=table.span,
        curves=[
            Curve(table.stall, label="Stall", color="#ef4444"),
            Curve(table.mass, style=Curve.style.dashed, axis=Curve.axis.right),
        ],
        x_label="Span",
        valid=table.flies,
    )
    plot(chart)
    left, right = pyplot.gcf().axes
    assert (left.get_title(), left.get_xlabel()) == ("Effect of the span", "Span")
    assert (left.get_ylabel(), right.get_ylabel()) == ("stall [m/s]", "Mass [g]")
    legend = left.get_legend()
    assert legend is not None and [t.get_text() for t in legend.get_texts()] == ["Stall", "Mass"]
    assert colors.to_hex(left.lines[0].get_color()) == "#ef4444"
    assert (right.lines[0].get_linestyle(), len(left.patches)) == ("--", 1)
    pyplot.close("all")
    chart.to_png(tmp_path / "span.png")
    assert (tmp_path / "span.png").read_bytes().startswith(b"\x89PNG")

    with pytest.raises(ValueError, match="are not of one table"):
        Chart("Two", x=table.span, curves=[Table("Other", v=[1, 2, 3]).v])
    with pytest.raises(ValueError, match="color is as '#ef4444'"):
        Curve(table.mass, color="red")


def test_what_a_script_saves_is_edited_and_kept_as_an_analysis_result(
    project: Project, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from setuav_studio.script import active

    table = _spans()
    with pytest.raises(RuntimeError, match="No project is active"):
        save(table)
    monkeypatch.setattr(active, "_run", active.Run(project, "project/spans.py"))
    assert Project.active() is project
    chart = Chart("Stall", x=table.span, curves=[table.stall])
    save(chart)
    save(table)
    save(chart)
    save(Table("Spans", other=[1]))
    api = project.session.api
    kept = api.get_solver_result("script:project/spans.py")
    assert kept is not None
    assert (list(kept.tables), list(kept.plots)) == (["Spans", "Spans 2"], ["Stall", "Stall 2"])
    assert {each.table_id for each in kept.plots.values()} == {"Spans"}

    api.set_plot_series(kept.id, "Stall", 0, color="#00ff00")
    project.save(tmp_path / "kept.suav")
    opened = Project.open(tmp_path / "kept.suav").document.get_solver_result(kept.id)
    assert opened is not None and opened.plots["Stall"].series[0].color == "#00ff00"
    assert opened.tables == kept.tables
    for _ in range(5):
        api.undo()
    assert not project.document.script_results
    assert "script_results" not in project.copy().document.data


def test_runs_at_the_same_time_give_what_one_run_does_and_say_why_they_fail(
    project: Project, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    point = AerodynamicsOperatingPoint()
    project.point = point
    wider = project.copy()
    wider.main_wing.span = project.main_wing.span + 200
    bad = project.copy()
    del bad.point
    bad.point = AlphaSweep(alpha_min=Angle.deg(5), alpha_max=Angle.deg(1))
    first, failed, second = run_all([project.point, bad.point, wider.point])
    said = capsys.readouterr().err.splitlines()
    assert said[0].startswith("Running 3 analyses, ")
    assert sorted(said[1:4]) == [
        "point (1 of 3) done",
        "point (2 of 3) failed: The alpha maximum (1) must exceed its minimum (5).",
        "point (3 of 3) done",
    ]
    assert (project.point.result.cl, wider.point.result.cl) == (first.cl, second.cl)
    assert project.session.run("analysis.get", analysis="point")["result"] == "current"
    (late,) = run_all([project.point], timeout=1e-6)
    assert first.cl == pytest.approx(project.point.run().cl)
    assert second.cl_over_cd > first.cl_over_cd
    assert "did not end within" in str(late.error)

    table = Table("Lift", lift=[first.lift, failed.lift, second.lift], cl=[1, failed.cl, 2])
    assert [row.failed for row in table] == [False, True, False]
    assert (str(table[1]), f"{table[1].lift:.1f}") == ("lift = Failed, cl = Failed", "Failed")
    assert table.lift.N == [first.lift.N, "Failed", second.lift.N]
    Chart("Lift", x=table.lift, curves=[table.cl]).to_png(tmp_path / "lift.png")
    for reckon in (
        lambda: failed.lift + first.lift,
        lambda: first.lift < failed.lift,
        lambda: max(table.cl),
        lambda: failed.lift.N,
        lambda: failed.tables,
    ):
        with pytest.raises(OperationError, match="point failed: The alpha maximum"):
            reckon()
    with pytest.raises(TypeError, match="run_all takes analyses of projects"):
        run_all([point])
