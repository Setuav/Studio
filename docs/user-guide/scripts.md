# Scripts

A Python script opens projects, changes them, analyses them and saves them,
without Studio's window. It runs on the Python Studio is installed in, with the
plugins Studio has.

```python
from setuav_studio import Project, run_all

talon = Project.open("talon.suav")

variants = []
for span in (1200, 1350, 1500, 1650):
    variant = talon.copy()
    variant.main_wing.span = span
    variants.append(variant)

results = run_all([v.job("level_flight", alpha_step=2.0) for v in variants])

for variant, result in zip(variants, results):
    print(variant.main_wing.span, variant.mass, result.stall_speed, result.ld_max)

variants[-1].save("talon-1650.suav")
```

## The design

Components, records and constants have the names
[formulas use](parametric-model.md#names-a-formula-can-use), and the values the
editors show, in the unit of their field. `print(talon)` lists the components,
and `print(talon.main_wing)` the fields of one.

| Script | Meaning |
|---|---|
| `talon.main_wing.span` | A field, or a measured value formulas read, such as `mac`. |
| `talon.main_wing.span = 1200` | Set a field, as its editor does. |
| `talon.main_wing.span = "= 2 * half_span"` | Give a number a formula. |
| `talon.half_span = 650` | Set a constant the project has. |
| `talon["main_wing"]`, `talon["#wing-1"]` | A component by its name or its ID. |
| `talon.mass` | The aircraft's mass in grams. |
| `talon.link_masses()` | Run an operation, by the last word of its ID. |
| `talon.do("component.add", type=…)` | Run an operation by its ID; `talon.session.api.operations()` lists them. |

A name that names nothing, such as `talon.main_wing.spn`, is an error, also when
it is set.

`copy()` gives a project with the same design and analyses, which changes on its
own. It leaves the results and outputs behind, and has no file until
`save("name.suav")` gives it one. A value of a table, such as a fuselage's
segments, is a copy: set the whole table to change it.

## Analyses

`talon.run("level_flight")` analyses the design as it is and gives the result.
Nothing of it is kept in the project. The analysis is one of the project's, by
the name shown under **Analyses**, with its settings; or a kind of analysis, by
the last words of its ID, with its defaults: `alpha_sweep`,
`aerodynamics.operating_point`, `propulsion.operating_point`. Values after it set
its fields for this run only, and `timeout` stops it after so many seconds.

A result's summary values are its attributes; `result.summary` has their units,
`result.tables` the tables, each with `to_csv()`, and `result.warnings` what keeps
the result from being what it seems. `print(result)` lists the summary.

`run_all` runs the jobs `job` makes at the same time, each in a process of its
own, and gives the results in the same order. `workers` sets how many run at
once, half the computer's logical processors if not given. A job that fails does
not stop the others: its result has the reason in `error`, and reading a value
from it raises that error.
