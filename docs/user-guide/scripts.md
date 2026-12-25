# Scripts

A Python script changes projects, analyses them and saves what it finds, in Studio or
without its window. It runs on the Python Studio is installed in, with the plugins
Studio has.

```python
from setuav_studio import Angle, Formula, Length, Project, run_all
from setuav_studio.analyses import LevelFlight

talon = Project.open("talon.suav")
talon.half_span = Length.mm(700)
talon.main_wing.span = Formula(2 * talon.half_span)
talon.cruise = LevelFlight(alpha_step=Angle.deg(2))

variants = []
for half_span in (600, 675, 750, 825):
    variant = talon.copy()
    variant.half_span = half_span
    variants.append(variant)

results = run_all([variant.cruise for variant in variants])

for variant, result in zip(variants, results):
    print(variant.main_wing.span, variant.mass, result.stall_speed, result.ld_max)

variants[-1].save("talon-1650.suav")
```

## Scripts in Studio

**Scripts** in the Project Explorer lists the scripts of the project, which are kept in
its file. The toolbar, and a right-click on **Scripts**, have **New Script**, and **Run
Script** and **Save Script As…** for the selected one; the last saves its code in a file of
your computer. Right-click a script to open it in VS Code, rename, duplicate or delete it
too. Deleting one is not undone.

Select a script to open it in a tab:

[![A script in its tab after a run, with the parts numbered](images/script.webp)](images/script.webp)

1. **Run** (F5) runs it on the open project, `Project.active()` in the script, and
   **Stop** ends it.
2. Its code. What you type is kept at once, in the project, which you save.
3. **Output** has what it prints; click the title to fold it.
4. The tables and charts it keeps with `save` are listed under it. They are replaced
   when it runs again, and Studio marks the script when the design has changed since.

The project takes no edits until the script ends, and then has all its changes as one step, which
**Undo** takes back. A script that fails or is stopped changes nothing; the line it failed
at is marked. Nothing needs `save()` in Studio: a script that calls it has Studio save the
project.

A script asks for a value with Python's own `input`:

```python
margin = float(input("Target margin (%): "))
step = Length.mm(float(input("Step (mm): ") or 15))  # 15 when nothing is typed
```

Its question is printed in **Output**, with a line under it to type the answer in; Enter
gives it to the script. The project takes no edits meanwhile, and **Stop** ends the script.
In a terminal the same script asks there.

A script that came with a project is asked about before it runs here for the first time:
a script can do all you can on this computer.

The editor proposes how a name goes on, after a point and as it is typed, or at Ctrl+Space:
the parts of the open project, their fields and units, choices, and what the script itself
adds, with the columns of its tables. Enter or Tab takes the one chosen.

**Open in VS Code** opens the script there, with the same names to complete from. Studio and
VS Code have one text: what is saved in VS Code is in Studio at once, and the other way
round, until the project is closed.

## Scripts for every project

A script that is of use on any project is registered with Studio, and is then a tool of
yours: **Tools → Manage Scripts…** has their table. **New…** writes one, in the `scripts`
folder of Studio's data unless you choose another, and opens it. **Add…** registers a Python
file you have, which stays where it is; **Edit** opens one, and **Remove** takes it off the
table and leaves the file. The description is the first line of the script's docstring:

```python
"""Where the battery goes for a static margin of 8 %."""
```

Such a script opens in a window of its own, beside the main window. It is written without a
project too; what you type is kept in its file.

**Tools → Run Script…** runs one on the open project. Its window has what it prints, and its
code when it fails. The tables and charts it saves are in the project, under its name in
**Scripts**.

## Running a script from a terminal

```text
setuav-studio script spans.py talon.suav
```

runs `spans.py` on `talon.suav`, which is `Project.active()` in it:

```python
from setuav_studio import Length, Project

talon = Project.active()
talon.main_wing.span = Length.m(1.4)
talon.save()
```

The file changes only when the script saves it. A script that opens its projects itself
is run without one, `setuav-studio script spans.py`. One that fails says at which line,
and the command's exit code is 1.

## The design

One rule holds for all a project has: `talon.name = Type(...)` adds it, `talon.name`
is it, and `del talon.name` removes it.

| Script | Meaning |
|---|---|
| `talon.main_wing.span` | Read a field. |
| `talon.main_wing.span = Length.m(1.2)` | Set it, as its editor does. |
| `talon.main_wing.sections[0].tip_chord = Length.mm(160)` | Set a value in a table. Rows are counted from 0, and `sections[-1]` is the last. |
| `talon.main_wing.sections.append()` | Add a row to a table, as its editor does, and get it. `del talon.main_wing.sections[-1]` removes one. |
| `talon.battery.pack_mass = None` | Empty a field that may be: it follows from the others again, or has its default. |
| `talon.half_span = Length.mm(700)` | Add a constant, or set it. |
| `talon.taper = Number(0.6)` | Add a constant without a unit. |
| `talon.fin = LiftingSurface(attach_to=talon.fuselage)` | Add a component. |
| `talon.flag = Marker(attach_to=talon.crate)` | Add a plugin's data about a component, here a marker of the [debug plugin](https://pypi.org/project/setuav-debug-plugin/). |
| `talon.cruise = LevelFlight()` | Add an analysis. |
| `talon.limit = Constraint(talon.mass < Mass.kg(2))` | Add a constraint. |
| `del talon.fin` | Remove any of them. |
| `talon.mass` | The aircraft's mass. |
| `talon.cg.x` | Its center of gravity, `x`, `y` and `z`, as **Vehicle** shows it. |
| `talon.problems()` | What Studio's **Problems** shows of the project. |

Components, plugins' data and constants have the names
[formulas use](parametric-model.md#names-a-formula-can-use), and analyses theirs in
the same form: **Level Flight** is `talon.level_flight`. `print(talon)` lists the
names, and `print(talon.main_wing)` the fields of one with their units and formulas.

What a script adds is shown in Studio by the name it is given in the script, as it is
written. `name=` shows it by another, which must be that name in formulas:

```python
talon.rear_fin = LiftingSurface(attach_to=talon.fuselage)  # rear_fin
talon.rear_fin = LiftingSurface(attach_to=talon.fuselage, name="Rear Fin")  # Rear Fin
```

Set its `name` to rename it later. A component or an analysis then has the new name in
scripts and formulas, and formulas that use it follow:

```python
talon.fuselage.name = "Main Body"  # from here on, talon.main_body
```

A name that names nothing is an error, also when it is set: `talon.main_wing.spn =
1200` and `talon.half_spn = 750` change nothing.

`talon.find(LiftingSurface)` gives all the lifting surfaces, whatever their names, for
a script that works on any project. It takes every type a script can add.

`copy()` gives a project with the same design and analyses, which changes on its
own. It leaves the results and outputs behind, and has no file until
`save("name.suav")` gives it one.

### Units

`Length.mm(700)` is a length, and `.mm`, `.m` or `.inch` of one is its number in that
unit:

```python
talon.main_wing.span = Length.m(1.4)
print(talon.main_wing.span)  # 1400.0 mm
print(talon.main_wing.span.inch)  # 55.118...
talon.main_wing.span = Mass.kg(3)  # an error
```

A bare number is in the unit Studio keeps the quantity in: mm, g, dm², m/s, degrees,
and m for an altitude. `talon.main_wing.span = 1400` and `Length(1400)` are the same
length. The units chosen in **Settings** do not change what a script means.

Lengths reckon as lengths: `Length.m(1) + Length.mm(5)` is one, two multiplied are an
area, and adding a mass to one is an error. A force times a length is a torque, and a
power times a duration an energy. Write a torque times a rotational speed with numbers:
`Power.W(torque.N_m * rad_per_s)`.

`Length`, `Area`, `Volume`, `Mass`, `Density`, `Inertia`, `Angle`, `Velocity`,
`Altitude`, `Distance`, `Duration`, `Frequency`, `Force`, `Torque`, `Pressure`,
`Power`, `Energy`, `SpecificEnergy`, `Voltage`, `Current`, `Capacity`, `Resistance`
and `WingLoading` come from `setuav_studio`.

### Formulas

`Formula` keeps how a value was reckoned, and the field follows it:

```python
talon.main_wing.span = Formula(2 * talon.half_span)  # follows half_span
talon.main_wing.span = 2 * talon.half_span  # the value as it is now
```

The values are those of the project itself. `Formula.max`, `min`, `sqrt`, `exp`,
`log`, `sin`, `cos`, `tan`, `asin`, `acos` and `atan` go into a formula; Python's own
`max` and `min` give one of the values and `math.sqrt` a number, so what they give does
not follow the rest.

### Types and choices

`setuav_studio.components` has the component types, `setuav_studio.records` what
plugins add to them and `Constraint`, and `setuav_studio.analyses` the analyses.
`dir(setuav_studio.records)` lists them, those of the installed plugins with them.

```python
from setuav_studio.components import LiftingSurface, TipCap

talon.fin = LiftingSurface(attach_to=talon.fuselage, span=Length.mm(300))
talon.fin_tip = TipCap(attach_to=talon.fin, shape=TipCap.shape.raked)
```

A component is made as the toolbar makes one, with the values given; the others keep
their defaults. When one of them is refused, nothing is added. A field with choices
takes one of its type's, such as `TipCap.shape.raked`, and `print(TipCap.shape)` lists
them.

### Catalogs

`setuav_studio.catalog` has what there is to pick from: airfoils, motors, propellers, and
what plugins add. `search` gives the entries that hold every word:

```python
from setuav_studio.catalog import airfoils, motors, propellers

for motor in motors.search("sunnysky 2216"):
    print(motor, motor.kv, motor.mass, motor.max_current)

talon.propulsor.motor = motors.search("sunnysky 2216")[0]
talon.propulsor.propeller = propellers.search("apc 10x4.7")[0]
talon.main_wing.sections[0].tip_airfoil = airfoils.search("sd7037")[0]
```

A propulsor keeps the values of what is picked: `talon.propulsor.motor_kv`. The entries of
a small catalog have names too, such as `markers.red_small` of the debug plugin, and
`print(markers)` lists them.

### Operations

What Studio and its plugins do to a project beyond setting its values are functions of
the project:

```python
from setuav_studio.operations import lifting_surface

lifting_surface.split_section(talon, component=talon.main_wing, index=0)
```

`print(lifting_surface)` lists them with what they take.

### Outputs

An operation of a plugin that makes files gives the output it makes, which Studio shows
under **Outputs**. The debug plugin has one to try:

```python
from setuav_studio.operations import debug

job = debug.make_files(talon, name="Sample Files")

print(job)  # all it gave
print(job.total_mass, job.making_time.s)
job.save_files("sample files")  # those of each step in a folder of its name
```

The error output says which step it is at. The output is the project's from then on:
`talon.sample_files` is it, also in a later script, and `del talon.sample_files` removes it
with its files, which can be large. An output of a name that is taken is numbered.

## Analyses

An analysis belongs to the project, as one added under **Analyses** does:

```python
from setuav_studio.analyses import ControlDeflection, LevelFlight

talon.cruise = LevelFlight(payload=Mass.g(200))
talon.cruise.v_max = Velocity.m_s(30)
result = talon.cruise.run()

talon.roll = ControlDeflection(control_surface=talon.aileron)
```

`run()` analyses the design as it is, keeps the result in the project and gives it;
`talon.cruise.result` is the latest. `timeout` stops the run after so many seconds.
The same `LevelFlight(...)` can be set to several projects, each of which gets its own.

`run_all([first.cruise, second.cruise])` runs analyses of one project or of several at
the same time, each in a process of its own, and gives the results in the same order.
`workers` sets how many run at once, half the computer's logical processors if not
given. A line is printed as each ends: `cruise (2 of 4) done`.

One that fails does not stop the others. The reason is printed, and is in the result's
`error`. Its values are `Failed`: a table shows them so, a chart leaves them out, and
reckoning with one stops the script with the reason. `row.failed` tells the rows to leave
out:

```python
best = max((row for row in table if not row.failed), key=lambda row: row.endurance)
```

### Results

```python
print(result)  # all of its summary
print(result.stall_speed.km_h)
print(result.max_endurance.h)

table = result.tables.level_flight
for row in table:
    print(row.velocity.m_s, row.power_required.W)
```

A value of a quantity Studio has units for is a measure. Others are plain numbers in
the unit `print(result)` shows, such as a static margin in %.

What keeps a result from being what it seems, such as an aircraft that is not balanced, is
printed as the analysis ends, with the script's line that ran it. Of several run at the
same time it says which: `cruise (1, 3 of 4)`. `result.warnings` has the same as text.

`print(table)` prints a table with its units, with as many digits as Studio shows
results in. `table.to_csv("cruise.csv")` writes it to a file.

### Tables and charts

A `Table` has the values a script collects, by the names of its columns. A `Column`
gives one the title it is shown by:

```python
from setuav_studio import Chart, Column, Curve, Table, plot, save

table = Table(
    "Effect of the span",
    span=Column("Wing span", spans),
    stall=Column("Stall speed", stalls),
    mass=masses,
)
chart = Chart(
    "Stall and mass",
    x=table.span,
    curves=[
        Curve(table.stall, color="#ef4444"),
        Curve(table.mass, label="Mass", style=Curve.style.dashed, axis=Curve.axis.right),
    ],
)

plot(chart)  # shows it in a window of its own
save(chart)  # keeps it in the project
save(table)
```

`curves` takes a column as it is too, `curves=[table.stall]`, and the columns of an
analysis's table: `Chart("Power", x=cruise.velocity, curves=[cruise.power_required])`. All
the columns of a chart are of one table; put what is to be compared in a `Table`. The axes
are titled with the columns and their units, or with `x_label`, `y_label` and, for the
right one, `y2_label`. `valid` is a column of true and false, and the chart is shaded where
it is false.

`plot` shows the chart with [Matplotlib](https://matplotlib.org), in Studio and outside,
and the window stays until it is closed. `chart.to_png("stall.png")` writes the same to a
file.

`save` opens nothing. It keeps the data in the active project, where Studio lists it under
the script and shows and edits it as it does an analysis's. A chart is kept with its table.
A second one of the same title is numbered.

## Constraints

```python
from setuav_studio.records import Constraint

talon.weight_limit = Constraint(talon.mass < Mass.kg(2))
talon.cubic_loading = Constraint(talon.mass / talon.main_wing.area**1.5 <= 13)

print(talon.weight_limit.passed, talon.weight_limit.message)
```

A constraint is one comparison of the project's values; a range is two constraints.
`severity=Constraint.severity.error` makes Studio report it as an error while it does
not hold.
