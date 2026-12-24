"""Tries what a script can do with the Debug plugin's parts, analyses and files."""

from setuav_studio import (
    Chart,
    Column,
    Curve,
    Formula,
    Length,
    Mass,
    Project,
    Table,
    plot,
    run_all,
    save,
)
from setuav_studio.analyses import MockGenerator
from setuav_studio.catalog import markers
from setuav_studio.components import Box, Cylinder
from setuav_studio.operations import debug
from setuav_studio.records import Constraint, Marker

project = Project.active()
count = int(input("How many crate heights to try [4]: ") or 4)

project.crate_height = Length.mm(120)
project.crate = Box(length=Length.mm(300), height=Formula(project.crate_height))
project.crate_flag = Marker(attach_to=project.crate, height=Formula(2 * project.crate_height))
project.pole = Cylinder(attach_to=project.crate, position_x=Length.mm(250))
project.pole_flag = Marker(attach_to=project.pole)
project.pole_flag.preset = markers.blue_large
project.light_enough = Constraint(project.mass < Mass.g(80))
print(project)
print(project.crate_flag)
for problem in project.problems():
    print(problem.title, problem.message)

project.mock = MockGenerator(duration=2, ending=MockGenerator.ending.warning)
data = project.mock.run().tables.mock_data
save(Chart("Mock airspeed", x=data.time, curves=[data.airspeed]))

variants = []
for index in range(count):
    variant = project.copy()
    variant.crate_height = (index + 1) * Length.mm(60)
    variant.mock.duration = index + 1
    variant.mock.ending = MockGenerator.ending.result
    variants.append(variant)
variants[-1].mock.ending = MockGenerator.ending.error
results = run_all([variant.mock for variant in variants])

table = Table(
    "Crate heights",
    height=Column("Crate height", [variant.crate.height for variant in variants]),
    flag=Column("Flag height", [variant.crate_flag.height for variant in variants]),
    taken=Column("Time taken", [result.run_duration for result in results]),
)
chart = Chart(
    "Crate heights",
    x=table.height,
    curves=[
        Curve(table.flag),
        Curve(table.taken, style=Curve.style.dashed, axis=Curve.axis.right),
    ],
)
print(table)
save(table)
save(chart)

job = debug.make_files(project, name="Demo Files")
print(job)
job.save_files("demo files")

plot(chart)
