# Scripts

A Python script opens projects, changes them, analyses them and saves them,
without Studio's window. It runs on the Python Studio is installed in, with the
plugins Studio has.

```python
from setuav_studio import Formula, Length, Project, run_all
from setuav_studio.analyses import LevelFlight

talon = Project.open("talon.suav")
talon.half_span = Length(700, "mm")
talon.main_wing.span = Formula("2 * half_span")

variants = []
for half_span in (600, 675, 750, 825):
    variant = talon.copy()
    variant.half_span = half_span
    variants.append(variant)

results = run_all(variants, LevelFlight(alpha_step=2.0))

for variant, result in zip(variants, results):
    print(variant.main_wing.span, variant.mass, result.stall_speed, result.ld_max)

variants[-1].save("talon-1650.suav")
```

## The design

Components, records and constants have the names
[formulas use](parametric-model.md#names-a-formula-can-use). `print(talon)` lists
the components, and `print(talon.main_wing)` the fields of one with their units and
formulas.

| Script | Meaning |
|---|---|
| `talon.main_wing.span` | Read a field. |
| `talon.main_wing.span = 1200` | Set it, as its editor does. |
| `talon.main_wing.span = Formula("2 * half_span")` | Give it a formula. |
| `talon.main_wing.sections[0].tip_chord = 160` | Set a value in a table. Rows are counted from 0, and `sections[-1]` is the last. |
| `talon.half_span = Length(700, "mm")` | Add a constant, or set it. |
| `talon.taper = Number(0.6)` | Add a constant without a unit. |
| `talon.half_span = 750` | Set a constant the project has. |
| `talon.fin = LiftingSurface(span=300, attach_to=talon.fuselage)` | Add a component. |
| `del talon.fin` | Delete a component, a record or a constant. |
| `talon["#wing-1"]` | A component or record by its ID. |
| `talon.mass` | The aircraft's mass. |

A name that names nothing is an error, also when it is set: `talon.main_wing.spn =
1200` and `talon.half_spn = 750` change nothing.

`copy()` gives a project with the same design and analyses, which changes on its
own. It leaves the results and outputs behind, and has no file until
`save("name.suav")` gives it one.

### Units

A bare number is in the unit of its field, the one `print(talon.main_wing)` shows:
lengths are in mm, masses in g, areas in dm². A number with a unit is put in it,
and one that measures something else is refused:

```python
talon.main_wing.span = Length(1.4, "m")   # 1400 mm
talon.main_wing.span = Mass(1.4, "kg")    # an error
```

A value read is a number like any other, and also knows its unit:

```python
talon.main_wing.span           # 1400.0
talon.main_wing.span.unit      # "mm"
talon.main_wing.span.to("in")  # 55.1
```

`Length`, `Area`, `Volume`, `Mass`, `Density`, `Inertia`, `Angle`, `Velocity`,
`Altitude`, `Frequency`, `Force`, `Torque`, `Pressure`, `Power`, `Energy`,
`SpecificEnergy`, `Voltage`, `Current`, `Capacity`, `Resistance` and
`WingLoading` come from `setuav_studio`.

### Components

`setuav_studio.components` has the component types, those of the plugins with them:
`LiftingSurface`, `Fuselage`, `Boom`, `Pod`, `ControlSurface`, `TipCap`,
`RootFairing`, `Propulsor`, `Battery` and `PointMass`.

```python
from setuav_studio.components import LiftingSurface

talon.fin = LiftingSurface(span=300, root_chord=150, attach_to=talon.fuselage)
```

The component is made as the toolbar makes one, with the values given; the others
keep their defaults. When one of them is refused, nothing is added.

## Analyses

```python
from setuav_studio.analyses import LevelFlight

flight = talon.run(LevelFlight(alpha_step=2.0))
print(flight.stall_speed.to("km/h"), flight.ld_max)

cruise = talon.run("Cruise")
```

`run` analyses the design as it is and gives the result. Nothing of it is kept in
the project. The analysis is one of `setuav_studio.analyses`, with the fields given
and the others at their defaults, or the name of one shown under **Analyses**, with
its settings. `dir(setuav_studio.analyses)` lists them, those of plugins too. A field
the analysis has not is refused where it is written. `timeout` stops the run after so
many seconds.

A result's summary values are its attributes. One of a quantity Studio has units for
is a measure, as the fields of a component are: `flight.stall_speed.to("km/h")`.
Others are plain numbers in the unit `print(flight)` shows, such as an endurance in
minutes. `result.tables` has the tables, each with `to_csv()`, and `result.warnings`
what keeps the result from being what it seems.

`run_all(projects, analysis)` runs one analysis on several projects at the same time,
each in a process of its own, and gives the results in the same order. `workers` sets
how many run at once, half the computer's logical processors if not given. One that
fails does not stop the others: its result has the reason in `error`, and reading a
value from it raises that error.
