# API Reference

Plugins use four modules:

- `setuav_studio.api`: `StudioAPI`, the contribution descriptors, and
  `StudioPlugin`. It does not need Qt.
- `setuav_studio.ui.api`: `StudioUI`, reached as `api.ui`, with
  `PanelContribution` and `SettingsPageContribution`.
- `setuav_studio.scene`: `SceneObject`, its primitives and layers, the scene
  objects a plugin gives the 3D Viewer. It does not need Qt.
- `setuav_studio.solver`: `AbstractSolver`, `SolverConfig`, and `SolverResult`,
  with the table, plot and summary types in `setuav_studio.solver.results`.

Other application modules are implementation details and may change at any
time, except for what this guide imports from them.

## StudioAPI

A component's parameters are read and written through its fields, the same
for every component type: `component_fields(component)` lists them,
`get_field` reads one, and `set_field` writes a value or a formula as one
undoable edit. A field's `path` says where its value is within the
component's parameters (`"geometry.planform.span"`), a number stepping into a
list (`"geometry.segments.0.sections"`); a type's `model`, a `Component` class,
declares them, and its `fields_of(component)` gives those of one component as
they are now, read-only where the deriver computes the value. The type's
`check(component, components)` raises `ValueError` for parameters that do not go together, such as a bore
not smaller than its tube or a wing whose sections cannot be laid out where it
is attached: an edit that would leave the component so is refused
(`ComponentTypeContribution.refusal`). The fields
follow from the component's choices, a shape or a mode, read with
`field.chosen(parameters)` (its default when unset, None for an option it does
not have or one it cannot read), and never check its parameters: a component
its type refuses, say from an older file, keeps the fields that set it right,
and its check lets it be set right a field at a time. `field.read` and
`get_field` raise `ValueError` for a value behind one that is no mapping or
list, such as text kept where the fields expect a mapping; `unreadable(item)`
says why for a component or record so kept, which its fields cannot set right:
it gets a message in place of its editor, gives formulas no values and is not
derived, each reported, and `set_field` refuses a field kept in what cannot be
read. The edits change the project's own component or record, the
one the item given, it or a copy of it, names by its id.
A field whose value is measured from other
data, such as a wing's span from its sections, gives `measure(item,
components)`; a field whose value changes other data too gives
`apply(item, value, components)`, which `set_field` calls in the same undo
step. A formula's value goes in as a typed one does, through the field's
`check`, its `apply` and its component type's check, both when it is set and
each time it is evaluated again, for components, records and analyses alike;
the formula is kept at the field's `path`, beside the value `apply` left there.
A value refused leaves the item as it was and is reported. Formulas are
evaluated again within each edit, so what they change is part of its undo
step. Only a number field takes a formula (`field.takes_formula`); a whole
number's is rounded. Formulas are read and written with formula symbols, as the
editors show them (`field_formula`, `anchor_field_formula`, `parameters`, and
the `formula` of `set_field`, `set_anchor_field` and `set_parameter`), and kept with component ids, so they
hold when a component is renamed. A text field that names components as
formulas do, such as a constraint's rule, sets `names_components`, and is read
and set the same way. The rows of a table field are edited with `add_row`,
`duplicate_row`, `move_row` and `remove_row`, within its `min_rows` and
`max_rows`; its `new_row(rows, index)` makes the row it adds. A text column
that names its row, such as a fuselage segment's tag, sets `unique`: its value is
set and differs from every other row's, and a duplicated row's is marked as a
copy. A cell is a field of the item too, named by its row, counted from 0, and
its column, the same in `get_field`, `set_field`, `field_formula` and formulas:
`set_field(fuselage, "segments[2].sections[0].width", 80.0)`. A column's
`measure(row, components)` and `apply(row, value, components)` take the row;
`row_fields(item, key, index)` lists the cells of one row, and
`field.with_cells(item)` gives a table followed by all of its cells. A table's
`row_columns(row)` gives the columns of one row as it is now, such as a
section's profile values by its profile type. Where a row's cells follow from
more than the row, as a wing section's root chord is the tip chord of the
section before it, the table gives `item_cells(item, index)` instead: the
cells as fields of the item. A table that is a column of another is named the
same way: `add_row(fuselage, "segments[2].sections")` adds a section to
segment 3. `ParameterField` also supports
`exclusive_min`, `exclusive_max` and `range_error(value)`. `set_field` refuses
a read-only field, non-finite numbers, empty formulas, and a value outside the
field's type, limits or options. A formula whose value falls outside a
field's or a column's bounds is kept and reported as a warning expression
diagnostic; one its field refuses otherwise, such as a number not among its
options, keeps the value it had and is reported as an error.

An analysis can take the results of others: its solver's `INPUTS` maps input
names to solver ids, its `SolverConfig.inputs` names the analyses that give
them, and the solver reads them in `self.inputs`. `run_analysis` runs the
analysis after those whose latest result is missing or stale, each as a task
that waits for the one before; a result is stale when the project
(`AbstractSolver.input_state(project)`, by default the project without its
components' colors), the configuration, an input or the solver's `VERSION` changed
since it was computed, as its `fingerprint` records. Raise `VERSION` when a release
computes other results from the same inputs. What keeps a result from being what
the user takes it for goes in its `warnings`, as sentences: Studio lists those of
an analysis's latest result in **Problems**. Planning starts at the
target and reuses a fresh input without inspecting that input's own inputs. A
step that fails skips the steps after it (`outcome="skipped"`).

A solver whose `KIND` is `"output"` makes files rather than studies the
design: STEP parts, a print project. Its runs make outputs, which the project
keeps with their files in its `.suav` file. `run_output(steps, output_id=None,
branch=False, name="")` runs output solvers one after the other: without
`output_id` into a new output, named `name` or the first step's `LABEL` and
numbered when taken; with it in place of that output's results of the steps
and of those that take theirs, or with `branch` into a new output that shares
the results the steps take. A step takes its `INPUTS` from the steps before it
or from the output. It writes its files in `self.directory` and names those
to keep in its result's `artifacts`, label to path, offered to the user, and
`data_files`, paths only the steps that take it read: they go into the project
file as soon as it ends, into an untitled project's at its first save. It reads
its inputs' files in `self.input_directories`. `outputs()` lists the outputs,
`output_results(output_id)` their results, `output_folder(result_id)` is where
a result's files are read and `save_output_file(result_id, artifact,
destination)` saves one as its solver's `save_artifact` does: a copy, unless the solver overrides it. `rename_output` is undone; `remove_output` is not,
and saving drops the removed output's files. `remove_output_result(output_id,
result_id)` removes one result and those made from it, which
`output_results_from` lists, and the output with the last of them. `cancel_output(output_id)`
stops the solvers that run for it. An output solver makes no
analysis: `add_analysis` refuses it, and an analysis of one in an older project
is removed when the project opens.

A record is a plugin's data about a component, its `target`, or about the
project: a hinge on a wing, a project's print tolerances. Record type ids must
be named `<plugin id>:<name>` with a non-empty name containing no `:`. It is no
component: it has no place, mass or attachments, only its parameters, read and
written through its fields like a component's, and named in formulas by its id,
the component's and the end of its type's (`main_wing_hinge`) or the one
`add_record(..., id=...)` suggests, normalized to avoid collisions in
the formula scope. `add_record` is the one way to add it, for menus and
scripts: its type gives the parameters it starts with
(`new_parameters`) and why it cannot be on a component now (`cannot_add`), which
`cannot_add_record` tells a menu. Studio deletes a record with its target, reports one
whose component references (fields with `component_type`) are broken, and
records the plugin as needed by the project. The plugin shows its records in
the tree and draws them. A project-wide type has any number of records unless
it is `single`. `rename_record(record_id, name)` names one; an empty name, or
one another record of its type has, is refused. Studio's own design constraints
are records of `org.setuav.core:constraint`, with the fields `expression`,
`severity`, `enabled` and `description`.

What a plugin registers while its `activate` runs is removed by Studio when the
plugin is deactivated, so there are no `unregister_*` methods; see
[Cleanup](index.md#cleanup).

| Area | `StudioAPI` members | Descriptor |
|---|---|---|
| Components | `register_component_type` (its `model`, `icon`, `derive`, `check` and `create` included), `component_types`, `add_component`, `component_fields`, `fields`, `transform_fields`, `mirror_fields`, `mirror_plane`, `mass_fields`, `envelope_fields`, `get_field`, `set_field`, `field_formula`, `rename_component` | `ComponentTypeContribution`, `ComponentDeriver`, `ParameterField` |
| Placement | `attach_targets`, `attach_component`, `component_anchors`, `component_anchor`, `anchor_fields`, `set_component_anchor`, `set_anchor_field`, `anchor_field_formula`, `place_component` | `AttachmentAnchorContribution` (its `available_when(target, components)` included) |
| Project tree | `register_project_tree_provider`, `register_component_tree_provider`, `register_component_menu_provider` | `ProjectTreeNodeContribution`, `ComponentTreeNodeContribution`, `ComponentMenuItemContribution` |
| 3D scene | `register_scene_provider` | `SceneContribution`, `SceneObject` |
| Records | `register_record_type`, `get_record_type`, `record_types`, `records`, `cannot_add_record`, `add_record`, `rename_record`, `remove_record`, `record_fields` | `RecordTypeContribution` |
| Analyses | `register_solver`, `solver_ids`, `add_analysis`, `add_plot`, `set_plot`, `add_plot_series`, `set_plot_series`, `remove_plot_series`, `reset_plot`, `remove_plot`, `analysis_fields`, `rename_analysis`, `set_analysis_inputs`, `add_solver_config`, `run_analysis`, `cancel_analysis`, `running_analyses`, `run_solver`, `get_solver_results` | `AbstractSolver`, `SolverConfig`, `SolverResult` |
| Outputs | `run_output`, `cancel_output`, `running_outputs`, `outputs`, `output_results`, `output_folder`, `save_output_file`, `rename_output`, `remove_output`, `output_results_from`, `remove_output_result` | `AbstractSolver` (`KIND = "output"`), `SolverResult.artifacts` |
| Project data | `project`, `edit_component`, `edit_project`, `transaction`, `undo`, `redo`, `register_project_upgrades` | `ProjectUpgradeStep` |
| Parameters | `parameters`, `add_parameter`, `set_parameter`, `set_parameter_quantity`, `rename_parameter`, `remove_parameter` | — |
| Operations | `register_operation`, `operations`, `get_operation`, `register_catalog`, `catalogs` | `OperationContribution`, `CatalogContribution` |
| Appearance | `component_color`, `set_component_color` | — |
| Events | `subscribe`, `publish`, `on_project_changed`, `on_selection_changed`, `set_selection` | `StudioEvents` (incl. `PROBLEMS_CHANGED`) |
| Feedback | `show_status`, `report_progress`, `set_problems`, `clear_problems`, `tasks.submit` (`after`, `on_skipped`, `TaskStatus.SKIPPED`) | `Problem` (optional `target`) |

A component type's `create(project, target)` returns a new component's data,
valid as it is; `add_component(type_id, attach_to=None, name=None)` adds it
as the toolbar does, naming it and giving it an id. The toolbar, the
operations and scripts all add components this way, so what a new component
holds lives with its type and not in a toolbar callback.
`fields(item)` lists every field of a component, record or analysis: for a
component its type's, then `transform_fields(component)`, where it sits. Those
are Studio's own: `position_x`/`_y`/`_z` in mm, read-only when an anchor places
it, whose `offset_x`/`_y`/`_z` in mm set it then, and
`rotation_roll`/`_pitch`/`_yaw` in degrees; then
`mirror_fields(component)`: `mirror`, `""` for single or the vehicle plane
`"XZ"`, `"XY"` or `"YZ"` it mirrors across, offered when its type sets
`ComponentTypeContribution.mirrors` and read-only when it mirrors with what it
is attached to. `mirror_plane(component)` gives the plane it mirrors across,
its own or inherited, or None. Then `mass_fields(component)`:
`mass` in g, read-only when the type derives it, `cg_x`/`_y`/`_z` in mm and
`inertia_ixx` … `inertia_iyz` in kg·m², which follow from the envelope until
set. Last come `envelope_fields(component)`: `envelope_shape`,
`envelope_axis`, `envelope_size_x` … and `envelope_offset_x` … in mm, numbers
only, read-only when the envelope comes from the geometry; its shape and size
also when the type derives them, by its `derived_envelope`. A part whose type is
`parameters_only`, such as a tip cap, has its type's fields and `mirror` only: it
sits and weighs with the component it is on. A field whose
value is kept on the component itself rather than in its parameters sets
`in_parameters=False`; its `path` then leads from the component.

`rename_component(component_id, name)` names a component; an empty name, or
one another component has (`NameTakenError`), is refused. Likewise
`add_analysis(solver_id)` adds an analysis with
`default_parameters(project)`: a field with a `component_type` and no default
names the project's first component of that type. An analysis's parameters
are fields too: `analysis_fields(config)` lists its solver's, and
`get_field`, `set_field` and `field_formula` take the `SolverConfig` as they
take a component. A `SolverConfig` names its analysis by `config_id`: these
read and change what the project keeps for it, also after an undo, while its
own `parameters` stay as they were read (`get_solver_config` reads them again). `rename_analysis(config_id, name)` and
`set_analysis_inputs(config_id, inputs)` set the rest; a name another
analysis has raises `NameTakenError`, a `ValueError`.
A result's plots are edited with `add_plot`, `set_plot` (title, x column),
`add_plot_series`, `set_plot_series` (column, label, color, style),
`remove_plot_series`, `reset_plot` and `remove_plot`; each is one undo step
that keeps a fresh copy of the result.

`transaction(description)` groups the edits made inside it into one undo
step, all or none: when the block raises, its edits are undone and the error
goes on. Changes kept outside undo, such as analysis results, stay.

`register_project_upgrades(self.id, steps)` keeps projects opening when a
release changes how your plugin stores its data. Step 1 turns data of version 0
into version 1, step 2 version 1 into 2, and so on; the number of steps is the
version you write, and Studio runs those a project is behind by when it opens.

```python
def latch_to_table(data: dict[str, Any]) -> bool:
    """Version 1: a cover's `latch_type` is its `latch` table's `type`."""
    changed = False
    for record in data.get("records", []):
        parameters = record.get("parameters", {})
        if record["type"] == "com.acme.tools:cover" and "latch_type" in parameters:
            parameters["latch"] = {"type": parameters.pop("latch_type")}
            changed = True
    return changed


api.register_project_upgrades(self.id, [latch_to_table])
```

Add a step when a field is renamed or removed, or its value comes to mean
something else; a new field needs none. Never change a released step. A plugin
without steps registers nothing, and its projects are at version 0.

### Operations

An operation is something Studio can do, written once for scripts, editors and
plugins: an `OperationContribution` with an id `<group>.<verb>`
(`field.set`), a title, a description, its inputs as `ParameterField`s (an
input that is not `optional` is required; an optional one given as None takes
its default), whether it `mutates` the project,
and the function `run(session, inputs)` that does it and returns JSON-ready
data. Studio's groups (`project`, `types`, `component`, `field`, `row`,
`record`, `constant`, `analysis`, `output`, `catalog`) are its own; a plugin names its operations in a group
of its own. A script has them as functions:
`from setuav_studio.operations import acme`, `acme.fit_covers(project)`.
One that `makes_output` runs its solvers with `session.run_output(steps, name=...)`, which
waits for them, and returns what `output.get` gives; a script gets the output itself.

A `CatalogContribution` gives scripts things to pick, such as the
markers of the debug plugin: `from setuav_studio.catalog import markers`, and
`project.crate_flag.preset = markers.red_small` runs its `pick`
operation. A large one, such as the motors, is not `named`: its entries are found
with `motors.search("2216")` and are read only then. `fields` and `values` say what
is read of an entry (`motor.kv`), and `sets` what it is set to where that is no
field (`propulsor.motor`). With no `pick`, an entry's id is the value of the field it is
set to, such as an airfoil's name. `catalog.search` is the same search as an operation.

`setuav_studio.operations.Session` runs operations: `Session.headless()` has a
Studio of its own with the plugins Studio would load, or only those
`plugins=[...]` names; `Session(api)` works on a running Studio. `run(id,
**inputs)` checks the inputs, refuses a change without an open, writable
project, and runs a change as one undo step, undone as a whole when it fails;
`transaction(title)` groups operations the same way. `session.on_progress`,
when set, is called with the name of what runs and its `TaskProgress`.
`session.names` names
things as formulas do: a component by its formula symbol (`main_wing`), a
record by its id with hyphens as underscores, anything by its stored id as
`#<id>`, and a field as `<name>.<field>`.
An editor runs an operation the same way, with `Session(api)` on its
Studio's api, as the lifting surface editor splits a section.
Editors change project data only through fields, rows, operations and the
API's own methods, never with `edit_project`, `edit_component` or the
extension edits, so a script changes it with the same rules. Extensions keep what a
plugin derives; what the user sets is a field.

An operation that cannot do what it was asked raises `OperationError(code,
message, **details)`, with a code from `setuav_studio.operations.CODES`
(`not_found`, `invalid_value`, `read_only`, `conflict`, `no_project`,
`cancelled`, `failed`). Wrap the API calls whose documented errors are the
caller's mistake in `api_errors()`, which turns their `KeyError` and
`ValueError` into `not_found` and `invalid_value`; any other error goes on as
a bug.

Studio's own operations, on every `StudioAPI`; values are plain numbers in the
field's unit, and formulas are written as the editors show them:

| Group | Operations |
|---|---|
| `project` | `new`, `open`, `save`, `info`, `validate`, `undo`, `redo` |
| `types` | `list` (component, record and analysis types), `get` (a type's fields) |
| `component` | `list`, `get`, `add`, `remove`, `attach`, `place`, `update` |
| `field` | `list`, `get`, `set` |
| `row` | `add`, `remove` (rows of a component's table, such as a wing's sections) |
| `catalog` | `search` |
| `record` | `list`, `add`, `rename`, `remove` |
| `constant` | `list`, `set`, `remove` |
| `analysis` | `list`, `get`, `add`, `set`, `run` (waits for the chain, and stops it at its `timeout`), `results`, `remove` |
| `output` | `list`, `get`, `save_files`, `remove` |

```python
from setuav_studio.operations import Session

session = Session.headless()
session.run("project.open", path="talon.suav")
session.run("field.set", field="main_wing.span", value=950)
ran = session.run("analysis.run", analysis="Alpha Sweep", timeout=120)
print(ran["result"]["summary"])
```

## StudioUI

Studio also runs without a user interface, from scripts and tests. A plugin
registers its models, derivers, solvers and scene providers on `StudioAPI`
always, and its panels, editors and toolbar items on `api.ui` only when
`api.has_ui` is true; `api.ui` raises `RuntimeError` otherwise. Import the
plugin's Qt modules inside that branch, so the plugin loads without Qt.

| Area | `api.ui` members | Descriptor |
|---|---|---|
| Panels | `register_panel`, `show_panel` | `PanelContribution` |
| Toolbar | `register_toolbar_item`, `refresh_toolbar_states` | `ToolbarContribution`, `ToolbarMenuItemContribution` |
| Menus | `register_tool` (Tools menu), `register_action` (any menu path) | `ToolContribution`, `ActionContribution` |
| Settings | `register_settings_page` | `SettingsPageContribution` |
| Editors | `register_component_editor`, `register_kind_editor` | — |
| Icons | `register_kind_icon`; a component type's icon is its contribution's `icon` | — |
| 3D Viewer | `viewport` | — |

Numeric editor fields are described with `ParameterField` and
`TableParameterField`; a field can hold a number or a formula that uses the
project constants. A field's `decimals` is the precision in its stored unit
and follows the value into the display unit: one decimal in g shows four in
kg. To show a stored value outside an editor field, use
`get_unit_manager().format_value(value, quantity, decimals)`, or
`format_number` for the number alone, from `setuav_studio.units`. A field
with `component_type` lists the project's components of that type by name and
stores the chosen component's ID.

!!! warning "Keep the interface responsive"
    Run long work through `api.tasks.submit` so the Qt UI thread never blocks.
    A solver already runs in the background when Studio runs it.

## Analyses

An analysis is a solver class plus a toolbar item that adds a configuration to
the project. The solver declares its editable parameters in
`PARAMETER_FIELDS` and returns a `SolverResult` with summary values, tables,
and plots:

```python
from typing import ClassVar

from setuav_studio.api import ParameterField
from setuav_studio.solver import AbstractSolver, SolverResult


class HoverSolver(AbstractSolver):
    PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
        ParameterField(key="altitude", label="Altitude", unit="m", quantity="altitude"),
    ]

    def run(self) -> SolverResult:
        return SolverResult(solver_id="com.example.hover", config=self.config, name="Hover")
```

See [Writing a Plugin](writing-a-plugin.md) for a complete solver. Register it
in `activate` with
`api.register_solver("com.example.hover", HoverSolver, icon="...")`. The icon
is shown next to the solver's analyses in the Project Explorer. An output takes
the icon of its first step, or the `output_icon` that step was registered with.
Add a toolbar
item in the `"analysis"` group whose callback calls `api.add_solver_config`
with a `SolverConfig` for the solver.

## Component colors

Each component's color is part of the project (`"color": "#RRGGBB"`). Without
one, a component of a `subpart` type takes the color of the component it
attaches to, and any other is gray; `component_color` answers with this rule.
The 3D Viewer paints the surfaces of every scene object drawing a
component in that color. A plugin therefore builds its scene objects with the
right `component_id` and does not choose colors for component geometry. Rings,
lines and overlays keep their own colors, for markers and other visual aids.

## Icons

An `icon` field accepts an icon name or a file path; the `api.ui` icon
registrations also accept a `QIcon`. Names resolve
in this order: icons registered by plugins, the core icons in
`src/setuav_studio/assets/icons/`, then the IBM Carbon icons in
`src/setuav_studio/assets/icons/carbon/`, by their Carbon name such as
`chart--line`. Carbon icons are drawn in the theme's text color.

To ship icons, put one SVG per icon, named after the icon, in a folder of the
plugin, and name the folder, relative to the module that defines the plugin:

```python
class Plugin:
    id = "com.acme.hover"
    icons = "assets/icons"
```

`assets/icons/hover.svg` then becomes the icon `hover`. With a user interface
Studio registers the icons before `activate` runs, so everything the plugin
registers can use them, and removes them when the plugin is deactivated. The
isometric style of
the bundled icons is generated by `src/setuav_studio/assets/icons/tools/iso.py`.
