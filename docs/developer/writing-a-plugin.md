# Writing a Plugin

This page builds a small but complete plugin, **Hover Power**. It adds an
analysis that estimates the ideal hover power of the aircraft for a range of
rotor diameters, with a table, a plot and a summary. Along the way it uses the
parts most plugins need: a solver with parameters, a toolbar item, and the
project's data.

## Start the project

`setuav-studio plugin new` writes a plugin project with tests; the folder name
becomes the package name:

```console
setuav-studio plugin new hover-power --id com.example.hover
```

```text
hover-power/
├── pyproject.toml
├── README.md
├── src/
│   └── hover_power/
│       ├── __init__.py
│       └── plugin.py
└── tests/
    ├── conftest.py
    └── test_plugin.py
```

`pyproject.toml` declares the plugin in the `setuav_studio.plugins` entry-point
group, so Studio finds it once the package is installed, and the Studio
versions it runs on:

```toml
[project]
name = "hover-power"
version = "0.1.0"
dependencies = ["setuav-studio>=0.4,<0.5"]

[project.entry-points."setuav_studio.plugins"]
"com.example.hover" = "hover_power.plugin:Plugin"
```

Point the entry point at `hover_power.plugin:HoverPowerPlugin` for the class
below, and add `src/hover_power/solver.py`.

## The solver

A solver declares its parameters as `ParameterField`s and returns a
`SolverResult`. Studio builds the parameter editor from the fields, checks
their ranges before a run, and runs the solver in the background with
`self.project` set to the open project.

The result holds tables, plots that draw columns of a table, and summary rows.
Give every column and summary row its unit, so Studio can show it in the
user's display units.

`LABEL` names the analysis type in its editor. With many parameters or summary
rows, give each `ParameterField` a `group` and list the summary keys per group
in `SUMMARY_GROUPS`, then build the summary with `grouped_summary(items)`; the
editor shows a titled table per group.

```python title="src/hover_power/solver.py"
"""Ideal hover power of the aircraft for a range of rotor diameters."""

from __future__ import annotations

import math
from typing import ClassVar

from setuav_studio.api import ParameterField
from setuav_studio.project import ProjectDocument
from setuav_studio.solver import AbstractSolver, SolverResult
from setuav_studio.solver.results import (
    PlotDefinition,
    PlotSeriesDef,
    SummaryItem,
    TableColumn,
    TableDefinition,
)

SOLVER_ID = "com.example.hover:hover-power"
STANDARD_GRAVITY = 9.80665


class HoverPowerSolver(AbstractSolver):
    """Momentum-theory hover power for rotor diameters from Diameter Min to Max."""

    PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
        ParameterField(
            key="rotor_count",
            label="Rotors",
            field_type=int,
            default=4,
            min_value=1,
            max_value=12,
            decimals=0,
        ),
        ParameterField(
            key="diameter_min",
            label="Diameter Min",
            unit="mm",
            quantity="length",
            default=200.0,
            min_value=10.0,
            max_value=5000.0,
        ),
        ParameterField(
            key="diameter_max",
            label="Diameter Max",
            unit="mm",
            quantity="length",
            default=500.0,
            min_value=10.0,
            max_value=5000.0,
        ),
        ParameterField(
            key="air_density",
            label="Air Density",
            unit="kg/m³",
            default=1.225,
            min_value=0.1,
            max_value=2.0,
            decimals=3,
        ),
    ]

    @classmethod
    def unmet_requirement(cls, project: ProjectDocument) -> str | None:
        if project.mass_properties.mass_kg <= 0.0:
            return "Give the components a mass first."
        return None

    def run(self) -> SolverResult:
        parameters = self.config.parameters
        rotors = int(parameters["rotor_count"])
        density = float(parameters["air_density"])
        low, high = float(parameters["diameter_min"]), float(parameters["diameter_max"])
        # The project's total mass, in kg, from every component's mass.
        weight_n = self.project.mass_properties.mass_kg * STANDARD_GRAVITY
        thrust_n = weight_n / rotors

        diameters_mm = [low + (high - low) * i / 9 for i in range(10)]
        powers_w = []
        for diameter_mm in diameters_mm:
            disk_area_m2 = math.pi * (diameter_mm / 2000.0) ** 2
            powers_w.append(rotors * thrust_n**1.5 / math.sqrt(2.0 * density * disk_area_m2))

        table = TableDefinition(
            id="hover",
            title="Hover",
            columns=[
                TableColumn("diameter", "Rotor Diameter", "mm", "length"),
                TableColumn("power", "Ideal Power", "W", "power"),
            ],
            data={"diameter": diameters_mm, "power": powers_w},
        )
        plot = PlotDefinition(
            id="power",
            title="Power",
            table_id="hover",
            x_column="diameter",
            series=[PlotSeriesDef("power", "Ideal Power")],
            x_label="Rotor Diameter",
            y_label="Ideal Power",
        )
        return SolverResult(
            solver_id=SOLVER_ID,
            config=self.config,
            name=self.config.name,
            summary={
                "thrust": SummaryItem("thrust", round(thrust_n, 2), "Thrust per Rotor", "N"),
                "power": SummaryItem("power", round(powers_w[-1], 1), "Power at Max Diameter", "W"),
            },
            tables={table.id: table},
            plots={plot.id: plot},
        )
```

!!! tip
    Read the model through the project: `self.project.mass_properties` gives
    the total mass and CG, `self.project.data["components"]` the components,
    and `self.project.get_scope()` the values formulas see.

`unmet_requirement` says what the design lacks for the analysis, as a
sentence, or returns `None` when it can run. While it returns a reason, the
toolbar item is disabled and Studio refuses to start the analysis, showing the
reason in the status bar.

## The plugin

The plugin registers the solver and, when Studio has a user interface, a
toolbar item in the **analysis** group. The toolbar item adds a configuration
of the solver to the project, which appears under **Analyses** with the default
parameters. Studio undoes what `activate` registered when the plugin is
disabled, so the plugin needs no `deactivate`.

```python title="src/hover_power/plugin.py"
"""Hover Power: an example Setuav Studio plugin that adds an analysis."""

from __future__ import annotations

from setuav_studio.api import StudioAPI, ToolbarContribution
from setuav_studio.solver import SolverConfig
from setuav_studio.solver.launch import analysis_available

from .solver import SOLVER_ID, HoverPowerSolver

TOOLBAR_ID = "com.example.hover.add-analysis"


class HoverPowerPlugin:
    id = "com.example.hover"

    def activate(self, api: StudioAPI) -> None:
        api.register_solver(SOLVER_ID, HoverPowerSolver, icon="chart--line")
        if api.has_ui:
            api.ui.register_toolbar_item(
                ToolbarContribution(
                    id=TOOLBAR_ID,
                    title="Add Hover Power Analysis",
                    icon="chart--line",
                    callback=lambda: self._add_analysis(api),
                    enabled_when=lambda: analysis_available(api, HoverPowerSolver),
                    group="analysis",
                    order=280,
                )
            )

    @staticmethod
    def _add_analysis(api: StudioAPI) -> None:
        api.add_solver_config(
            SolverConfig(
                solver_id=SOLVER_ID,
                name="Hover Power",
                parameters=HoverPowerSolver.default_parameters(),
            )
        )
```

## Try it

Open **Tools → Plugin Manager**, add the `hover-power` folder under
**Development Folders**, and Studio loads the plugin from `src/` without
installing it. Open a project, click **Add Hover Power Analysis** in the
toolbar, and run it. Its **Hover** table and **Power** plot appear under the
analysis, and the summary shows the thrust per rotor.

## Test it

The project's tests check that the plugin activates, deactivates without
leaving anything registered, and that its core imports without Qt; see
[Testing a plugin](index.md#testing-a-plugin). Run them with the Python
environment of a Setuav Studio source checkout:

```console
uv run --project path/to/setuav-studio pytest
```

When it works, [package and publish it](publishing.md).

## Translate it

Name the folder of the plugin's translations in its class:

```python
class HoverPowerPlugin:
    id = "com.example.hover"
    translations = "translations"
```

The names the plugin gives Studio, such as the `label` of a `ParameterField` or the
`title` of a table, stay plain English in the code: Studio shows them in the user's
language. In your own widgets, write each text with `self.tr("Rotor")`, as in any Qt
program. Then collect the texts for a language, `tr` for Turkish, in the project's
folder:

```console
uv run --project path/to/setuav-studio setuav-studio plugin translate tr
```

It lists them in `src/hover_power/translations/tr.ts`. Translate them there, with Qt
Linguist or a text editor, and run the command again: it compiles `tr.qm`, the file
Studio reads, and tells how many texts are left. After a change in the code, run it once
more; new and changed texts are marked. Keep both files in the package.

- A name is found where it is written as text: in the call, in a constant in capitals,
  or in the call of a function that hands it on. One put together by code, such as
  `f"Rotor {number}"`, is not.
- `self.tr(...)` inside an f-string is not found either; take the text first.
- Names Studio itself uses, such as "Mass", are translated by Studio and not listed.
- A text with a number, `self.tr("%n rotor(s)", "", count)`, needs its English singular
  and plural: run the command for `en` too.
- A label of your own that shows a name from the core takes it from
  `setuav_studio.ui.language.shown(name, "com.example.hover")`; such a plugin requires
  `setuav-studio>=0.4.1,<0.5`. Studio 0.4.0 shows other plugins in English.
- Store no translated text in the project, and look for no component by one: the project
  is the same in every language.

## Next steps

- Add a panel with `api.ui.register_panel` and a `PanelContribution`, or a
  command in the Tools menu with `api.ui.register_tool`; see
  [StudioUI](api.md#studioui).
- Ship your own icons by naming their folder in the plugin's `icons`; see
  [Icons](api.md#icons).
- Add a component type with `register_component_type`, its editor with
  `api.ui.register_component_editor`, and draw it with
  `register_scene_provider`: a function from the project to the scene objects
  of the plugin's layer, which Studio keeps up to date. The 3D Viewer colors
  them with the component's color, see
  [Component colors](api.md#component-colors). Studio calls it after every
  edit: mark a function that builds a shape from a component with
  `@kept_shape("id", "parameters")` of `setuav_studio.scene.kept`, naming the
  component's fields it reads, and it runs again only when one of them changes.
- Keep data the plugin stores in a project as records (`register_record_type`
  with ids `<plugin id>:<name>`) or under its `id` in the project's or a
  component's `extensions`, so the project records that it needs the plugin;
  see [Project requirements](index.md#project-requirements).
