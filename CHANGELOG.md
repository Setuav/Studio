# Changelog

All notable changes to Setuav Studio are documented in this file. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the
project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.0] - 2026-12-25

### Breaking changes

- A project is a `.suav` file only: Studio no longer opens or saves a project
  folder or a bare `project.json`, and **Open Project Folder** is gone. Zip an
  old project's `project.json` into a `.suav` file to open it.
  `ProjectDocument` has no `kind` or `location`; its `path` is the `.suav`
  file.
- A component's mirroring is its `mirror` key, `"XZ"`, `"XY"` or `"YZ"`: a
  plane of the vehicle through its origin, read with `StudioAPI.mirror_plane`
  or `setuav_studio.model.mirror.mirror_plane`. The `mirror` and `symmetry`
  values of a lifting surface's, boom's and pod's geometry and of a
  propulsor's parameters are gone, and with them `resolve_mirror_frame`,
  `is_mirrored_component`, `resolve_symmetry`, `mirror_plane_y_offset`,
  `BOOM_SYMMETRY_MODES`, `POD_SYMMETRY_MODES`, `is_propulsor_mirrored` and
  `resolve_propulsor_symmetry`; `resolve_mirror_plane` gives the plane a
  component's mass and balance mirror across. `wing_geometry` takes no mirror,
  `propulsor_mass` takes the unit count, `PowertrainMembers.propulsor_units`
  gives each propulsor's, the geometry envelope and lifting surface builders
  take `symmetric`, and `resolve_component_envelope` no longer takes lofts.
- A formula or constraint reads `mtow` only from a constant of that name. With
  no such constant it was the current total mass, so a rule such as
  `total_mass <= mtow` always held; now it is an error. Use `total_mass` for
  the current mass.
- A lifting surface's values have one name each in formulas, that of its field:
  `area`, `span`, `aspect_ratio`, `taper_ratio`, `ave_chord`, `sweep`,
  `dihedral` and `twist`. `planform_area`, `wingspan`, `ar`, `taper`,
  `average_chord`, `sweep_angle`, `dihedral_angle` and `washout` are gone, as are
  the names in one word, such as `main_wing_span`. A section is
  `main_wing.sections[0].span` instead of `main_wing.section_0.span`, a profile
  station `main_wing.profiles[1].chord` instead of `main_wing.profile_1.chord`.
  Formulas and constraints of saved projects are rewritten when they open.
- Every other component's values have one name each in formulas too, that of
  its field. Where a component sits is `position_x`/`_y`/`_z` and
  `rotation_roll`/`_pitch`/`_yaw`; `x`, `y`, `z`, `roll`, `pitch`, `yaw`,
  `position.x`, `transform.position.x`, `local_cg.x`, `inertia.ixx` and
  `envelope.size_mm.x` are gone, as are the names in one word, such as
  `fuselage_length`. A fuselage's section is
  `fuselage.segments[0].sections[1].width` instead of `fuselage.section_1.width`,
  with the values its profile type has: a circle's `diameter`, not its `width`.
  A fuselage's and pod's `max_width` and `max_height` are `width` and `height`, a
  pod's `loft_method` is `loft`, a tip cap's `tip_type` is `shape`, and a
  battery's `energy_wh` is `energy`. A control surface's `eta_length`, a root
  extension's `z_offset` and `section_count` are gone. Formulas and constraints
  of saved projects are rewritten when they open.
- A component placed by an anchor is set by `offset_x`/`_y`/`_z`, its offset from
  the anchor, and its position is read-only: `place_component` and
  `component.place` take `offset` beside `position`, and refuse the one the
  component does not have.
- Each component type is one class with its fields declared on it, in
  `plugins.geometry.components` (`LiftingSurface`, `Fuselage`, `Pod`, `Boom`,
  `ControlSurface`, `RootFairing`, `TipCap`) and
  `plugins.electrical_propulsion.components` (`Battery`, `Propulsor`). The
  `models` and `fields` packages of both plugins and their `…Model` classes are
  gone; battery and propulsor calculations are in
  `plugins.electrical_propulsion.battery` and `.propulsor`. A component class
  whose fields follow from the component's choices gives them with
  `fields_of(component)`.
- `Component` has no `x`, `position`, `transform`, `local_cg`, `inertia`,
  `inertia_tensor`, `envelope`, `extensions`, `QUANTITIES`, `get_scalar_fields`,
  `get_exposed_properties` or `measured_value`: read its fields. The parameters
  of a new one are `default_parameters()` of its class.
- `StudioAPI.fields` of a part that only shapes the one it is on
  (`parameters_only`), such as a tip cap, has no position, mass or envelope.
- `AttachmentAnchorContribution.available_when` is given the target and the
  project's components by id.
- `StudioAPI.component_menu_items` gives the commands grouped by the plugin
  that offers them, one tuple of commands per plugin.
- A `SolverConfig`'s own `parameters` no longer follow `set_field`: they stay
  as they were read. Read the analysis again with `get_solver_config`, or its
  fields with `get_field`.
- `ParameterField.read`, and so `get_field`, raise `ValueError` for a value
  behind one that is no mapping or list, as in data its type cannot read,
  instead of giving the default; `ParameterField.chosen` gives None for it.
- `edit_component` given a copy of a component changes the project's
  component by what `change` changes in the copy, not by everything the copy
  holds otherwise, and undo and redo change the project's component only.
  `set_field` and the row edits change the project's own component
  or record, the one the item given names by its id; the copy is left as it
  is. `_ComponentEditCommand` is gone: every edit is a project edit.
- A `unique` table column is a text column; another raises `TypeError`.
- `StudioAPI.clear_progress`, `ProjectDocument.clear_solver_results` and
  `clear_solver_configs`, and the decimals of units and quantities, which nothing read,
  are gone.
- `StudioAPI.register_project_upgrader` is `register_project_upgrades`: a plugin
  gives its upgrades as steps, each from one version of its data to the next, and
  `ProjectUpgrader` is `ProjectUpgradeStep`. A project keeps the version of each
  plugin's data in `data_versions`, and only the steps it is behind by run.
- The formula widgets take and give formulas with formula symbols, as the
  API does: `ExpressionPropertyCell`, `set_table_spinbox(expression=...)`,
  `evaluate_table_cell_input`, `AdvancedExpressionDialog` and
  `set_field_from_cell`. Read a formula for them with `field_formula`, not from
  `_expressions`. `set_anchor_field` takes
  `formula=`, so written, instead of `expression=`. `bind_parametric_properties`
  and the `target_data` of the numeric cell helpers are removed; bind fields
  with `bind_item_fields`.
- A project-wide record type no longer has at most one record by itself; set
  `single=True` for that.
- `StudioAPI` no longer depends on Qt, and the user interface moved to
  `api.ui` (`StudioUI`): panels, toolbar items, actions, tools, settings
  pages, component and kind editors, component icons and the 3D viewport.
  Check `api.has_ui` before using it; without a user interface `api.ui`
  raises. `PanelContribution` and `SettingsPageContribution` moved to
  `setuav_studio.ui.api`.
- `ComponentTypeContribution.editor` is removed; register an editor with
  `api.ui.register_component_editor`.
- The scene model (`SceneObject`, its primitives and layers) moved from
  `setuav_studio.ui.viewport` to `setuav_studio.scene`.
- `Problem` moved from the problems dialog to `setuav_studio.api`.
- Background tasks run on plain threads. Their callbacks arrive on the UI
  thread when Studio has a user interface. Without one they run on the thread
  that calls `api.tasks.wait_for_done()`, as it waits, so an analysis result is
  never put in the project while a script changes it.
- Core objects notify through `setuav_studio.signal.Signal` instead of Qt
  signals, and the undo history is a plain-Python stack. An undo group
  without steps is no longer recorded.
- The `unregister_*` methods are gone, since Studio removes what a plugin
  registered when it is deactivated; so are `register_component_model` and
  `api.ui.register_component_icon`, whose `model` and `icon` are fields of
  `ComponentTypeContribution`.
- `build_fuselage_geometry` and `build_pod_geometry` give a smooth body as closely spaced
  rows joined by straight lines, not as its sections and a curve through them; those that
  stand at a section have `is_station`. `sample_fuselage_segment_loft` takes no
  `station_spacing`.
- A component type's deriver is its `ComponentTypeContribution.derive`;
  `register_component_deriver` is gone.
- `BaseComponentEditor` takes its fields from `api.component_fields`; its
  `parameter_fields` argument is gone.
- A `Component` model wraps a component's data without changing it: its
  `parameters`, `transform`, `position` and `rotation` are views readable by
  attribute, and writing to them changes nothing; edit through the API.
  It is made of that data alone: the keyword arguments, `attach`, `to_dict` and
  `from_dict` are gone.
- `ComponentTypeContribution.fields` is gone: the fields are those of the type's
  `model`, whose `fields_of(component)` gives them as they are now.
- A formula finds a value by its name only. A key that merely looks like the name, in
  other letter case or within `geometry` or `parameters`, is no longer taken for it.
- A plugin names its icon folder in its `icons` field, and Studio loads the
  icons before the plugin activates; `register_plugin_icons` is no longer
  part of the plugin API.
- Plugins are installed as packages into Studio's plugin environment. Plugin
  archives, the user plugin folder and `SETUAV_STUDIO_PLUGINS_DIR` are gone;
  load a plugin from its source with the Plugin Manager's **Development
  Folders**.

### Added

- Studio tells when a newer version of it, or of an installed plugin, is out: once a day
  it reads the list of releases on GitHub and the plugins' package index, and **Update
  available** in the status bar updates Studio or opens the **Plugin Manager**, which
  shows the newer versions. **Help → Check for Updates…** looks at once; **General →
  Updates** in the settings turns the daily look off.
- **Update and Restart** downloads a new Studio while you work on, checks it, and then
  closes Studio, installs it and starts it. It is there for a Studio installed with the
  Windows installer and for the Linux AppImage; elsewhere the download page opens.
- **Update Plugins** loads the new versions without a restart, unless a plugin brings
  compiled modules. `PluginEnvironment.updates` gives the newer versions.
- A double click on a `.suav` file opens it in Studio: the Windows installer and the macOS
  application link the files, and the AppImage once it is in the desktop's menu.
- The desktop packages hold the licenses of the libraries they are made of.
- `from setuav_studio import Project, run_all`: a script opens projects, several at
  once, copies, changes, analyses and saves them. `talon.name = Type(...)` adds a
  constant (`Length.mm(700)`), a component, a plugin's record, a constraint or an
  analysis, by the types of `setuav_studio.components`, `.records` and `.analyses`;
  `talon.name` is it and `del talon.name` removes it. Studio shows it by that name as it
  is written, or by its `name=`. `Formula(2 * talon.half_span)`
  keeps how a value was reckoned, choices are names such as
  `TipCap.shape.raked`, `talon.cruise.run()` gives results as measures with
  their tables, and `run_all` runs analyses of several projects at the
  same time, printing how far they are. One that fails gives `Failed` values, which tables
  show and charts leave out. See **Scripts** in the user guide.
- An endurance is a duration, shown in min, h or s, and a range a distance, in km, mi or
  nmi, as chosen in **Settings**; `Duration` and `Distance` are their measures.
- Scripts make tables and charts, `Table("Spans", span=spans, stall=stalls)` and
  `Chart("Stall", x=table.span, curves=[table.stall])`, with all Studio's charts have:
  labels, colors, line styles, a right axis, axis titles and shaded ranges. `plot` shows a
  chart in a window with Matplotlib, now a dependency, and `save` keeps a chart or a table
  in the project as data, shown and edited as an analysis's.
- `setuav-studio script SCRIPT.py PROJECT.suav` runs a script on a project, which is
  `Project.active()` in it. `StudioAPI.run_script` runs one on the open project, in a
  process of its own: what it changes is one undoable step, and nothing when it fails or
  is stopped.
- **Scripts** in the project tree has the project's scripts, kept in its file. The tables
  and charts a script saved are under it, and it is marked when they are out of date.
  **Save Script As…** saves one in a file.
- **Tools → Manage Scripts…** registers Python files with Studio, new ones or those the user
  has, and **Tools → Run Script…** runs one of them on the open project. Each opens in a
  window of its own.
- A script of the project opens in a tab with its code in color, **Run** (F5) and **Stop**.
  What it prints is under it once it is run, in **Output**, which folds; the line it fails
  at is marked. What is typed is kept at once, and a script that came with a project is
  asked about before its first run.
  A script asks for a value with `input()`, answered on a line under **Output**.
- The script editor proposes names, with Jedi, now a dependency: the open project's parts,
  their fields, units and choices, plugins' types and operations, and what the script adds,
  with the columns of its tables.
  **Open in VS Code** gives VS Code the same, and what is saved there is taken into Studio.
- A `ParameterField` takes a measure of `setuav_studio.units`, such as
  `Length(1.4, "m")`, puts it in its own unit, and refuses one of another quantity.
- `analysis.add` takes a solver by the last words of its ID, such as `level_flight`.
- A formula reads every number of a component's editor by the name operations use, such
  as `main_wing.sections[0].root_chord` or `main_wing.position_x`, and the Formula
  Assistant lists them all, those of a table by its rows. A pod has a `length`,
  `width` and `height`, and a pack of cylindrical cells the size they make it.
- An analysis run reports its progress (`run_analysis(on_progress=)`,
  `Session.on_progress`) and can be cancelled with the analyses run for it
  (`StudioAPI.cancel_analysis`).
- **Results** under **Edit → Settings → Units → Precision** sets how many significant
  digits results show, 5 unless changed (`UnitManager.result_digits`,
  `UnitManager.format_result`).
- `SolverResult.warnings`: what keeps a result from being what the user takes it
  for. Those of an analysis's latest result are listed in **Problems**.
- The Flight Performance table has the **Elevator** angle that balances the aircraft
  at each airspeed.
- `AbstractSolver.VERSION`: raise it when a solver computes other results from the
  same inputs, and its earlier results are stale.
- A formula or constraint whose units do not agree is a warning in **Problems**,
  such as one that adds a mass and a length or puts dm²/mm in a length. Its value
  stays as the formula gives it. A component model names the quantities of values
  that are no fields of it in `Component.QUANTITIES`.
- An analysis whose result is out of date, as the design or the analysis changed
  since, is a warning in **Problems** and marked in the Project Explorer.
- Studio keeps the unsaved changes of the open project in a recovery file every 2
  minutes, and offers to recover them when it starts after a crash.
- A project saved with a newer version of a plugin's data than Studio has opens
  read-only, and says what to update.
- **Outputs**: what a solver makes, files included, rather than what it
  studies. A solver with `KIND = "output"` runs through
  `StudioAPI.run_output` into an output, shown under **Outputs** in the
  Project Explorer with its steps and their tables; a step's files go into
  the project's `.suav` file as soon as it ends, and its editor saves each
  with **Save … As**. Outputs are renamed with undo and deleted without, whole
  or a step with the steps made from it; see
  the [API](docs/developer/api.md). An analysis of an output solver in an older
  project is removed when it opens.
- **Pod Nose** and **Pod Tail** anchors attach a component to a pod's ends;
  a propulsor there points forward (puller) or aft (pusher) with its motor's
  mounting face on the end, as on a fuselage's nose and tail.
- **Symmetry** in a component's **Transform** tab mirrors a lifting surface,
  boom, pod or propulsor across the vehicle's XZ, XY or YZ plane
  (`ComponentTypeContribution.mirrors`, `StudioAPI.mirror_fields`).
- A text table column can be `unique` (`ParameterField.unique`): its value
  names the row, set and different from every other row's.
- `ComponentTypeContribution.refusal(component, before, components)` says why
  a component's type refuses it as an edit left it; the edits and the formulas
  evaluated again use it.
- A component menu command can say that it `adds` something to the component
  (`ComponentMenuItemContribution.adds`): it is shown in the menu's one Add
  submenu.
- `StudioAPI.unreadable(item)` says why the values of a component or record
  cannot be read, such as text kept where its fields expect a mapping.
- A propulsor's assembly (thrust direction, configuration, rotation, symmetry,
  mirror spin, arrows), motor and propeller values, motor geometry and colors
  are fields. Setting the thrust direction or configuration turns the
  propulsor; setting the motor type gives it that type's dimensions. The
  catalog values are read-only, and a mass is set once its motor or propeller
  is picked; a color is `#RRGGBB` or empty for the default. The propulsor
  pages set them through the API.
- A battery's manufacturer, model, chemistry, cells and pack format are
  fields; its cell values (charge voltage, resistance, C-rate, mass) and pack
  dimensions are measured from the chemistry and the cells, and set they
  override that; set empty, they follow them again. Its pack performance is
  measured. Picking a chemistry drops the overrides, and picking a cell size
  the cell dimensions. A charge voltage set by hand stays in its chemistry's
  range. The battery editor sets them through the API.
- The operation `propulsor.pick` picks a propulsor's motor or propeller from its
  catalog by id, and the propulsor pages pick through it.
- A lifting surface's symmetry, planform drivers and values, overall angles,
  sweep and twist references, section alignment and airfoil shaping are
  fields, and so are each section's values, drivers, angles and airfoils,
  named by the section's index from the root (`sections[0].span`,
  `sections[1].tip_airfoil`). The drivers are set; the other values are
  measured. The operation `lifting_surface.split_section` splits a section, and
  `lifting_surface.load_airfoil` loads a section's root or tip airfoil from a
  `.dat` file. The Lifting Surface editor sets everything through the API and
  runs those operations.
- A control surface's function, sizing mode, sizing values, hinge mode, hinge
  sweep, deflection and symmetry are fields. The values that drive its size in
  its sizing mode are set; the others are measured on its lifting surface. The
  Control Surface editor sets them through the API.
- A root extension's shape and the parameters of that shape are fields
  (`le_extension`, `te_z_offset`, ...). The Root Extension editor sets them
  through the API.
- A tip cap's shape and the parameters of that shape are fields; a winglet's
  projected height and span are measured. The Tip Cap editor sets them through
  the API.
- A fuselage's length, width and height are fields: its loft's size; set, the
  fuselage scales to it along that axis. The Scale Fuselage dialog sets them as
  one undo step.
- A table's cell is a field, `"sections[0].width"`, and in a table in a row of
  another `"segments[2].sections[0].width"`: `get_field`, `set_field`,
  `field_formula`, the `field` operations and formulas all name it so, and the
  row API names an inner table `"segments[2].sections"`. A value outside a
  column's limits is refused. `api.row_fields` lists the cells of a row.
  Fuselage segments are a table field (tag, loft method, sections, end
  conditions); the fuselage and pod editors share one section editor and set
  everything through the row API. A duplicated segment keeps its tag.
- Table rows by row: a `TableParameterField`'s `row_columns(row)` gives one
  row's columns, and a column's `apply` puts in a value that changes the row
  too. A field's `path` steps into lists by number.
- Pod parameters are fields: symmetry, loft, the sections as a table (position,
  rotation, profile type and the profile's values by type, edge fillet) and the
  end conditions. The pod editor sets them through the API; a section edit
  that leaves a profile that cannot be built is refused.
- A component type's `check(component, components)`, with the project's
  components by id, refuses an edit of a field, cell or row that would leave
  the component's parameters not going together. Booms use
  it, and their construction, symmetry, lengths and cross-section are fields:
  the boom editor sets them through `set_field`.
- Plot API: `api.add_plot`, `set_plot`, `add_plot_series`, `set_plot_series`,
  `remove_plot_series`, `reset_plot` and `remove_plot` check and edit a
  result's plots as one undo step each. The plot editor and the project tree
  use them; an edit no longer changes the result object others hold.
- `api.add_parameter(base)` adds a parameter of 0 named `<base>_<n>`, free in
  the formula scope; the project tree adds parameters and constants with it.
- Design constraints are project records of `org.setuav.core:constraint`,
  edited through `set_field`, renamed with `api.rename_record` and listed by
  the record operations. A project's list of constraints becomes these records
  when it opens.
- An envelope given by hand is a set of fields: `envelope_shape`,
  `envelope_axis`, `envelope_size_x`/`_y`/`_z` and `envelope_offset_x`/`_y`/`_z`,
  read-only when the envelope comes from the geometry. The envelope editor sets
  them through `set_field`; a value the API refuses puts the cell back on the
  value kept and marks it.
- A component's mass properties are fields: `mass` (read-only when its type
  derives it), `cg_x`/`_y`/`_z` and `inertia_ixx` … `inertia_iyz`, which follow
  from the envelope until set. `api.mass_fields` lists them; the mass editor,
  the component editor and `component.update` set them through `set_field`.
- Where a component sits is a set of fields: `position_x`/`_y`/`_z`,
  `offset_x`/`_y`/`_z` from its anchor when it has one, and
  `rotation_roll`/`_pitch`/`_yaw`,
  set with `api.set_field`, listed by `api.transform_fields` and, with the
  type's fields, by `api.fields` and `field.list`. `ParameterField.in_parameters`
  marks a field kept on the component itself. The transform editor sets them
  through the API.
- `api.rename_component` names a component, refusing an empty name or one
  another component has. Every editor, the project tree and
  `component.update` rename through it, so two components no longer share a
  name.
- An analysis's parameters are set through `api.set_field` like a component's
  fields, checked against their limits and with formulas;
  `api.rename_analysis` and `api.set_analysis_inputs` set its name and inputs.
  The analysis editor, the project tree and the `analysis.set` operation all
  use them.
- Operations: what Studio can do, written once for scripts, the command line
  and MCP. `api.register_operation` takes an `OperationContribution` (an id
  `<group>.<verb>`, inputs as parameter fields, whether it changes the
  project); `setuav_studio.operations.Session` runs them headless or on a
  running Studio, checks their inputs, runs a change as one undo step rolled
  back when it fails, and names components, records and fields as formulas
  do. Failures are `OperationError`s with a code.
- Studio's own operations: `project` (new, open, save, info, validate, undo,
  redo), `types` (list, get), `component` (list, get, add, remove, attach,
  place, update), `field` (list, get, set), `row` (add, remove), `record` (list,
  add, rename, remove), `constant` (list, set, remove), `analysis` (list, get,
  add, set, remove, run, results) and `catalog` (search). `analysis.run` runs the chain and waits for it, keeping the
  window drawn inside Studio.
- A component type makes its new components: `ComponentTypeContribution.create`
  returns one's data and `api.add_component` adds it, as the toolbar now
  does for every built-in type.
- The rules of where a component goes are on `StudioAPI`, as the transform
  editor follows them: `attach_targets`, `component_anchors`,
  `component_anchor`, `anchor_fields`, `set_component_anchor`,
  `set_anchor_field` and `place_component`; `attach_component` refuses a
  subpart leaving its owner and a target the types do not allow.
- `api.add_analysis` adds an analysis with its solver's defaults for the
  project; `AbstractSolver.default_parameters(project)` names the first
  component of a field's `component_type`. `api.solver_ids()` lists the
  solvers.
- Project parameters through `StudioAPI`, as the parameter editor uses them:
  `parameters`, `set_parameter`, `set_parameter_quantity`,
  `rename_parameter` and `remove_parameter`.
- `api.component_types()` and `api.record_types()` list the registered types,
  and `api.field_formula` gives a field's formula as the editors show it;
  `set_field` takes a formula written that way.
- `TableParameterField.check` checks a table's rows, their count and each
  column's value.
- `PluginManager.discover(only=...)` activates the named plugins whatever the
  settings say, and leaves the settings as they are.
- `ParameterField.check(value)` checks a value by the field's type, limits and
  options.
- `api.add_row`, `duplicate_row`, `move_row` and `remove_row` edit the rows
  of a table field, within its row limits; `TableParameterField.new_row`
  makes the row a table adds.
- `ParameterField.measure` gives a value measured from other data and
  `ParameterField.apply` puts a value in that changes other data too;
  `get_field` and `set_field` use them.

- Studio's core and its built-in plugins run without Qt: a script can create
  a `StudioAPI`, discover the plugins, open a project and run an analysis.
- The Plugin Manager installs, updates and removes plugins with their
  dependencies, from a package index or a wheel file, keeping Studio's own
  packages at the versions it has; `setuav-studio plugin` does the same from
  the command line. Only wheels are installed.
- A plugin's `setuav-studio` requirement is checked: a plugin made for
  another Studio version is listed but not activated or installed.
- Studio undoes what a plugin registered while it activated, and the icons
  and problems registered under its id, when the plugin is deactivated or
  its activation fails; `deactivate` is optional.
- A plugin that crashed Studio while loading or activating is disabled at
  the next start and reported, and a disabled plugin is not loaded.
- `setuav_studio.plugin.module_command` runs a plugin's module in a process
  of its own, in the packaged Studio too.
- A component's parameters are read and written the same way for every
  type: `api.component_fields`, `get_field` and `set_field`. A
  `ParameterField` can point into nested parameters with `path`, declare
  exclusive bounds with `exclusive_min`/`exclusive_max` and check values with
  `range_error()`, and a component type can give each component's fields,
  read-only where derived, with `ComponentTypeContribution.fields`.
- An analysis can take other analyses' results: `run_analysis` runs it after
  the ones whose result is missing or stale, as a chain of tasks. Solvers
  can declare `input_state(project)`.
- A background task can wait for another: `api.tasks.submit(..., after=task, on_skipped=...)`
  runs it when that one succeeded, cancels it with it, and skips it
  (`TaskStatus.SKIPPED`) when it failed.
- Records: a plugin's data about a component or the project, with fields,
  formula names (including defaults), undo and references to components;
  `register_record_type` (requiring `<plugin id>:<name>` with a single-segment
  name), `get_record_type`, `add_record(..., id=...)`, `remove_record` and
  `records`. A type says what a new record starts with (`new_parameters`) and why
  one cannot be on a component now (`cannot_add`, told by
  `api.cannot_add_record`), so menus, scripts and `record.add` add it alike.
- Scripts have the operations of plugins as functions,
  `from setuav_studio.operations import debug`, `debug.make_files(talon)`,
  and pick from the catalogs plugins register with `api.register_catalog`:
  `from setuav_studio.catalog import markers`,
  `talon.crate_flag.preset = markers.red_small`. Motors and propellers are
  searched for: `talon.propulsor.motor = motors.search("sunnysky 2216")[0]`, each with
  its `kv`, `mass` and the other values its catalog has. So are airfoils:
  `talon.main_wing.sections[0].tip_airfoil = airfoils.search("sd70")[0]`.
- A script adds and removes the rows of a table, `talon.main_wing.sections.append()` and
  `del talon.main_wing.sections[-1]`, empties an optional field, `battery.pack_mass =
  None`, and renames, `talon.fuselage.name = "Main Body"`. `talon.cg.x` is the aircraft's
  center of gravity.
- What an analysis warns of is printed when a script runs it, with the line that ran it, and
  so is what the script itself warns of.
- A script gets the output an operation makes: `job = debug.make_files(talon,
  name="Sample Files")`, `job.total_mass`, `job.save_files("sample files")`, and from
  then on `talon.sample_files`. Operations list, read,
  save the files of and remove outputs (`output.list`, `output.get`, `output.save_files`,
  `output.remove`); a plugin's operation makes one with `Session.run_output` and
  `makes_output`. `StudioAPI.run_output` tells its progress, and `cancel_output` stops it.
- `Problem.target` links problems (deriver errors, broken record references,
  expression diagnostics, plugin issues) to components or records; the Project
  Explorer highlights targeted rows with a fading status gradient and marks
  collapsed branches, and clicking a targeted row in Problems selects it.
  `StudioEvents.PROBLEMS_CHANGED` notifies listeners when problems update.
- Evaluated formulas whose result falls outside a field's bounds are kept and
  reported as a warning expression diagnostic in Problems.
- Unreadable `settings.json` files are backed up to `settings.json.bad`, a
  warning is logged and shown in the status bar, and Studio starts with
  defaults.
- `api.register_scene_provider` gives the 3D Viewer a layer that Studio
  fills from the project and keeps up to date; it needs no Qt.
- The debug plugin, `setuav-debug-plugin` on PyPI, tries every part of the
  plugin API, with and without a user interface; install it from the Plugin
  Manager by its name. Its **Tools → Debug → Add Demo Script** adds a script that
  shows what scripts can do.
- Saved projects list the installed plugins they use, and opening a project
  offers to install the ones that are missing.
- `setuav-studio plugin new` starts a plugin project with tests, and
  `setuav_studio.testing` checks a plugin's lifecycle and Qt-free imports.

### Changed

- Analyses keep every digit they compute. Flight Performance and propulsion results, and
  all summaries, were rounded before they were kept, so a CSV file had the rounded
  values too. Results computed earlier stay rounded until the analysis runs again. The
  Operating Point's **Reynolds Number** is a number, not text.
- A smooth fuselage or pod is drawn, weighed and analysed as the CAD engine builds it,
  pointed and domed ends included. On the aircraft tried, the drawing was up to 3 mm
  off the part that got built, and is now within half a millimetre. Its width, height,
  mass balance and analysis results change slightly with it, and those analyses show
  as out of date once.
- A nose or tail dome stays behind its tip at any **Tangent Weight**; a full one bulged up
  to 0.7 mm past it.
- An edit is up to eight times faster: a shape is built again only when a value it
  depends on changes. Renaming a component or changing its mass builds none.
  Plugins can keep the shapes they build with `kept_shape` of
  `setuav_studio.scene.kept`.
- The neutral point and static margin of an Alpha Sweep and an Operating Point have
  the wing's downwash on the tail and the moment of the fuselages, whatever the
  solver method: the vortex lattice gives the first and AeroBuildup the second.
  AeroBuildup alone left the downwash out, and showed a margin 6 to 10 points of
  the chord larger on the aircraft with a tail tried.
- Flight Performance balances the aircraft: drag, stall speed, endurance and range
  are at the elevator angle each airspeed needs. An aircraft without elevator, or
  that needs more than 25°, gives a warning in **Problems**.
- Flight Performance reads the drag from the computed polar instead of a parabola
  fitted to it. **Zero-Lift Drag CD0** and **Induced Drag k** are gone from its
  summary.
- An analysis's result stays current when a component's color changes or another
  Studio saves the project. Results computed before are stale once.
- The project format is 1.1. A Studio that reads 1.0 opens such a file with a
  warning that saving it there may lose data.
- A component's position, and its offset from an anchor, takes up to 100 m along
  each axis. A mistyped position of kilometres could freeze Studio.
- Formula cells and constraints read their values from one scope, built once per
  change of the project (`StudioAPI.formula_scope`), instead of one each: an
  edit no longer slows down with the number of formulas shown.
- A tip cap or root extension is clicked, hovered and colored in the 3D Viewer
  as itself, as a control surface is, instead of as its lifting surface. A
  subpart without a color of its own is drawn in the color of the component it
  is part of; `component_color` takes the subpart types to follow this rule.
- A mirrored component is mirrored across a plane of the vehicle, not the XZ
  plane of what it is attached to, and everything attached to it is mirrored
  across the same plane; its **Symmetry** then shows that plane, read-only.
  Projects are upgraded: a bilateral component, or one mirrored with no
  symmetry kept, mirrors across XZ, and one following its parent or single
  keeps no plane of its own.
- The 3D viewer outlines the selected component in the theme's accent, the
  blue Carbon gives what is selected or focused, instead of orange, and a
  selected envelope in the theme's green instead of a fixed bright green.
- A component's right-click menu has one **Add** submenu of everything the
  plugins can add to it, each plugin's apart, such as a lifting surface's
  subparts, in place of a submenu per plugin.
- An attachment anchor's offset is read only as `{x, y, z}`, as Studio writes
  it; the list and `x_offset` forms are no longer read.
- A single (not mirrored) lifting surface stores `mirror: false` instead of
  leaving it out. A formula typed into a section's span or chord is written as
  it evaluates, as a later change of it is; the section's other drivers no
  longer hold their values at that first entry.
- A control surface's sizing values are synced to its drivers only by its
  deriver; setting a value its sizing mode does not drive is refused, and so is
  a control chord under 1 mm (it was raised to 1 mm). The Control Surface editor
  shows its lifting surface without letting it be changed.
- Opening a project renames old root extension types (`blend` is `fairing`,
  `carry_through` is `straight`) and moves a blend's shared `z_offset` into its
  leading and trailing edges; the old layout is no longer read. The Root
  Extension editor shows its lifting surface without letting it be changed, and
  a blend span of 0 shows as 0 (it reaches the wing root).
- The Tip Cap editor shows the lifting surface it is part of without letting it
  be changed. A combo of options gives back the option it names, so an option
  that is true or false is stored as one.
- A fuselage's `length`, `width` and `height` in formulas are its loft's, the
  same as its fields (with edge fillets and domes), not the span of its section
  stations and their largest outline. The Scale Fuselage dialog has no Radii
  row: corner radii and fillets scale with the cross-section, by the square root
  of a width or height factor.
- When a plugin is turned off, the panels replace the editors of its types
  before the project content changes, so no editor reads a field no longer
  registered.
- A transaction that raises undoes the edits made inside it, an inner one
  alone; it used to keep them as one step.
- A new analysis is named after its solver: the two Operating Point
  analyses are now Aerodynamic Operating Point and Propulsion Operating
  Point.
- The debug plugin's primitives are named like other components (Box, Box 2),
  and the plugin needs Studio 0.4.0rc2.
- Opening a project drops its `parameter_relations` and `driver_groups`,
  which no Studio reads.
- A value outside a field's limits is refused, in the editors as by
  `set_field`, instead of being clamped to the limit.
- `set_field` with a formula stores the formula's value in the same undo step;
  undoing it no longer leaves the evaluated value behind.
- Opening the component, transform or parameter editor leaves the project as
  it is: a missing table shows its default rows and a missing transform or
  anchor offset reads as zero, without being written into the component.

- A project keeps only its analyses' results: removing or undoing an
  analysis removes its results too, and a result without its analysis in an
  older file is dropped when it opens.
- On Windows, `setuav-studio.exe` is a console program, the command line;
  the Start menu shortcut starts the windowed `Setuav Studio.exe`.
- All of Studio's settings are kept in `settings.json` in Studio's data
  folder, which `SETUAV_STUDIO_DATA_DIR` can move: display units, plugin
  choices, theme and font size, recent projects and colors, the window's
  layout and the 3D Viewer's display options. The first start copies them
  from the earlier Qt settings, once. The log file is written to the same
  folder.

### Fixed

- A narrow Properties panel shows the beginning of a number instead of its end: the unit
  goes when both do not fit. The panel opens wide enough for the tables' numbers, so the
  arrangement of the panels returns to the default once.
- Selecting an analysis' or script's **Tables** or **Plots** shows its properties, and open
  result tabs follow the analysis' name.
- The view cube no longer covers the viewer's bar in a small window.
- A value still being typed is kept when the project is saved, closed or analyzed, when an
  analysis finishes, and in the Formula Assistant. Undo takes it back first.
- Tab and a click go from one property to the next.
- An edit while a script runs, or of a read-only project, is refused with the reason.
- A fraction typed for a whole number is refused instead of rounded, and small constants
  show their digits instead of 0.0.
- Selecting a plot no longer changes the project, and **Scale Fuselage** gives exactly the
  size typed.
- Enter applies the choice in the component catalog and runs **Airfoil Analysis**, which
  Escape no longer closes while it runs. Sorting the catalog keeps the selected row.
- The Project Explorer keeps its filter after an edit, its Delete key deletes a plot, and
  **Open All Tables** of an output opens them.
- Scrolling sideways no longer zooms the 3D Viewer.
- Plot axes name the unit their values are shown in.
- CSV files saved on Windows have no blank rows, and an export that cannot be written says
  so.
- Ctrl+Shift+Z redoes on Windows too.
- A mirrored wing or tail attached to a boom or pod away from the centreline has the right
  span, area, aspect ratio and MAC.
- A tail between twin booms or pods stays on the centreline when the booms are rotated.
- A constant can no longer be named like a component, a record, `total_mass` or a Python
  keyword, and renaming one to a built-in that a formula reads, such as `pi`, is refused.
- Formulas and constraints follow the row they read when a table row is added, copied, moved
  or removed, or a wing section is split.
- A formula in an attachment's field, such as its span fraction, is reported when its value
  is outside the limits, and a value that cannot be used is marked.
- A formula's value follows a change smaller than 1e-9, as of a small inertia.
- Setting the length, width or height of a fuselage with a tilted section gives that size.
- An envelope's dimensions and offset are no longer rounded to 0.1 mm, and a battery's are
  read-only while its pack format gives them.
- Undoing the removal of a constant puts it back in its place, and a renamed one keeps its.
- In scripts, `//` and `%` of a project's numbers stay in the formula, and equal measures of
  different kinds, such as a length and an altitude, are the same key of a dictionary.
- A message about a value outside its limits names the unit.
- A battery's series count is not shown as a duration.
- A control surface sized by its **Area** has that area: its **Span End** could come out too
  far, and its **Eta** values stay as they were. The area starts at the one it has when
  the mode is chosen, and one that does not fit is refused.
- Aerodynamics gets each section of a wing, tail or winglet as the 3D model draws it. The
  pitch of a V-tail counted in full instead of its part across the span, about 40 % too
  much lift at 45°; the yaw of an upright fin did not count; a surface mirrored across YZ
  was upside down and one chord too far aft; and winglets and **Blend** root extensions
  had another thickness. Saved analyses show as out of date.
- **Projected Height** and **Projected Span** of a winglet are those of the one drawn.
- A **Continuous** or **Follow Dihedral** root extension follows the dihedral of the
  section and closes on the mirror plane.
- The airfoils mid321a, mid321b and mid321c have their thickness, and those of the NACA 16
  and 6 series in the list, such as naca63206, can be chosen.
- The mass balance of a mirrored fin, V-tail or wing off the mirror plane has the right
  CG height and inertia: it was mirrored twice. The sweep, dihedral and twist of a
  lifting or control surface count in its CG and inertia.
- Opening the project that is open already, with unsaved changes, and answering **Save**
  shows what was saved. It showed the project as it was before, and the next save put
  that in the file.
- **New Project** and **Save As** with a name typed without `.suav` no longer write over
  a project of that name. A name may have dots, as `plane 0.4`.
- The files of an output are added to the project's file whole or not at all: Studio
  ending in the middle left a project that did not open. Files that cannot be added then,
  or are no longer in it, are written at the next save.
- Undoing a script's first output leaves the outputs made since.
- After a plugin installed while a project is open brings its data to its layout, the
  edits before that are no longer undone, which changed the wrong values.
- A project recovered after a crash that opens read-only is kept, and offered again.
- Studio starts when the file about the installed plugins is damaged, and when a plugin
  exits as it loads.
- On Windows, a plugin whose compiled parts are in use is not updated or removed halfway:
  the Plugin Manager says to disable it and restart Studio first.
- On Windows, no console window shows while plugins are installed or checked, and the
  errors of that show letters as `ğ` and `é` right.
- A new Studio stays announced when the check of the plugins fails.
- Stopping a script while it loads the plugins no longer disables one of them.
- **Control Deflection** moves only the chosen control surface. One whose id is the name
  of a control, such as `aileron` in older projects, moved every aileron with it, or did
  not move at all once it was a flap. The analysis shows as out of date once.
- Renaming an analysis keeps its result up to date.
- In a script, a value times or divided by a number stays what it was: `energy * 0.8` was
  a torque and `distance * 2` a length in mm. A power times a duration, or a voltage times
  a capacity, is an energy.
- In a script, a rotational speed times a torque is an error that says how to write it. It
  gave a power 2π too small.
- An analysis or an output step whose result a project file cannot hold fails and says
  so. The result went into the project, which could then not be saved.
- A constraint's message tells its values with their unit, in the units of the settings:
  `1.25 kg, expected <= 1.2 kg (exceeds by 0.05 kg)`.
- An open page of an output's result follows a change of the units.
- The settings' **Units** page no longer writes a unit's symbol twice.
- A tapered boom saved before booms had a **Construction** shows as **Lofted**, as it is
  built. It showed as **Tube**.
- A release candidate says which one it is: Studio 0.4.0rc3 was "0.4.0", as the release
  itself is.
- A plugin installed again after its removal runs its new version. Studio showed the new
  version but ran the old one until a restart.
- The Windows installer removes the files of the version installed before, which stayed
  beside the new ones, and asks to close Studio while it runs. It starts Studio as the
  user and not as the administrator.
- The Windows package has CasADi's module where Windows finds the libraries it needs.
  Without it, aerodynamic analyses failed there.
- Plugins are installed with uv 0.13, which no longer trusts a certificate authority
  whose keys are compromised (PYSEC-2026-4321).
- A constant has its own name in the project tree, `crate_height` and not
  `param_crate_height`.
- A background task started right after another runs beside it. Now and then it waited
  until the other had ended.
- With the vortex lattice, a control surface that starts or ends inside a wing deflects
  only its own part of the wing. The deflection faded out over the sections beside it,
  which made such a surface up to one and a half times as strong: the elevator angles of
  Flight Performance were too small, most of all on a flying wing. The analyses it
  touches show as out of date once.
- Flight Performance takes the stall where the lift first drops, not where it rises again
  far past it, and no longer stops with an error when a large elevator angle leaves the
  lift without a peak.
- A plot's `x_label` titles its X axis. It was not shown.
- The 3D view says that OpenGL 3.3 is missing without drawing the message with OpenGL,
  which could crash Studio when it closed.
- `project.save` without a path refuses a project that has no file yet.
- A formula reads a control surface's `chord` and a battery's `charge_voltage` and
  `cell_resistance` as their editors show them. It got the chord last typed, though the
  surface follows its wing's, and nothing for a battery value not set by hand.
- `set_analysis_inputs` can take an input away, and set the inputs of an analysis one at
  a time. It refused any that left one missing.
- The **Edge Fillet** of a fuselage's or pod's flat end is drawn as a ball rolling along
  its edge rounds it. Where the body widens behind the end, as at most noses, too much of
  it was rounded off, by up to 1.3 mm on the aircraft tried.
- Moving the mouse over the model no longer stutters: the part under it is found
  on the surfaces already drawn, in about a millisecond instead of a tenth of a
  second, and the view is drawn again only when that part changes. A shape drawn
  without a surface is no longer picked.
- The volume, center of gravity and inertia of a fuselage, boom or pod come from
  the shape drawn in the 3D view, with the mass spread evenly over its skin.
  Before, straight lines joined its sections, which nearly halved the volume of
  some smooth fuselages, and it counted as a solid. A center of gravity or
  inertia entered by hand stays as it is. The analyses of an aircraft with such
  a body show as out of date once.
- The unsaved changes listed when a project closes include its parameters,
  records, analyses, their results and its outputs, not only its components.
- The message for a file without a project format version lists the settings in
  it that are no longer used.
- An unexpected error, such as one of a button's, is written to the log file and
  the Application Logs window with its traceback, and shown in the status bar;
  before it only reached the terminal.
- An error in a listener, such as a plugin's, no longer keeps the panels after
  it, the 3D Viewer and the undo history from following a change: the edit it
  came with can be undone and counts as unsaved. The error is raised once all
  were told.
- Running analyses in a script without a user interface no longer fails now and
  then with `dictionary changed size during iteration`.
- A formula or constraint that cannot be evaluated says why in one plain line,
  such as `name 'mtow' is not defined`, and a constraint with a message of its
  own gives the reason after it.
- The outline of a root fillet rounds the wing's leading edge smoothly: its
  wing contact line no longer snaps onto the edge and zigzags beside it, and
  both contact lines take as many samples there as the wing's sections.
- The root extension of a surface not mirrored across XZ, such as a single
  vertical fin, closes inside the fuselage, boom or pod it is attached to,
  reaching in until its whole closing section is inside; before it built
  nothing.
- An anchor offset kept for only some axes is zero along the others again,
  instead of failing the placement.
- A battery saved without a cell value set by hand (charge voltage, cell
  resistance, C rate, pack mass) follows its cells, as one kept unset does,
  instead of failing every read.
- An optional operation input given as None takes its default, as when it is
  not given: `propulsor.find_motors` and `find_propellers` no longer fail on
  `query=None`. Each found propeller carries its `id`, as a found motor does.
- A duplicated fuselage segment gets a tag of its own (`main-copy`), and a
  segment's tag can no longer be emptied or set to another segment's.
- Scaling a fuselage's length, width and height in turn scales its end fillets
  as much as the fuselage; before they kept their radius.
- A boom saved with an aft `length` and a `forward_length` opens with its
  whole `length` and its `forward_extension`, formulas included, so its fields
  show the boom the model builds; a `forward_length` kept as null, with a
  formula or beside a `forward_extension`, no longer stops it from opening.
- A control surface must end beyond where it starts, within the half span of
  its lifting surface; one of an unknown hinge mode no longer stops formulas
  from being evaluated: it is reported and set right like any field.
- An old winglet opens as a tip cap with the winglet defaults for the
  parameters it did not hold, instead of one its type refuses; so does one
  saved as a tip cap before the defaults were filled in.
- A record holding text where its fields expect a mapping, such as a catalog
  id in place of a screw, no longer stops every formula and edit of the
  project; it is left as it is until it is set right, and its values are
  reported as unreadable rather than shown as their defaults.
- A component whose values cannot be read, such as a fuselage, wing or pod
  whose geometry holds text, no longer stops every formula or its editor from
  opening: its editor says why, and it gives formulas no values and is not
  derived, each reported, until it is set right. Setting a field kept in what
  cannot be read is refused with that reason instead of failing with a
  `TypeError`.
- `get_field`, `set_field` and `field_formula` read and change what the project
  keeps for an analysis, also after an undo; a `SolverConfig` held from before
  no longer gives old values.
- A formula's value goes in as a typed value does, through its field's check,
  its `apply` and its component type's check, when it is set and each time it
  is evaluated again, on components, records and analyses alike: a wing
  section formula keeps the section's other drivers, a whole-number formula is
  rounded once and settles, and a value its field or its type refuses leaves
  the component, record or analysis as it was, reported. Formulas are
  evaluated again within each edit, so what they change with their values is
  undone with it. Only number fields take formulas, one kept on another field
  is reported, a table cell or analysis formula outside its bounds is reported
  as a field's is, and an editor cell keeps a formula outside the limits with
  that warning, as `set_field` does, instead of refusing it.
- A wing span, chord or angle, typed or a formula, no longer silently changes
  a section value that has a formula of its own (a span, chord, angle, area,
  taper ratio or aspect ratio); it is refused.
- A component its type cannot read, such as a battery of an unknown
  chemistry or a winglet missing its parameters, no longer stops the project
  from opening or every edit from being made: it keeps the fields that set it
  right, its editor shows the values it cannot measure as such, and it is set
  right a field at a time. A type's fields follow from its choices, read with
  `ParameterField.chosen`.
- An edit that fails, such as a field whose `apply` refuses the value after
  changing data, leaves the project as it was; before, the change it had made
  stayed without an undo step. Undo, redo and a failed edit put the project's
  data back in place, the items of a list by their ids, so what holds a
  component or record keeps seeing its own.
- Setting a field through a stale copy of a component or record no longer
  writes the copy's other values into the project.
- A formula typed with a component's formula symbol into a fuselage shell's
  section override, or into a project parameter after the component was
  renamed, is evaluated and stored with the component's id.
- Setting a constraint's rule with `set_field` keeps it with component ids,
  so it holds when a component is renamed; `get_field` reads it with formula
  symbols.
- Opening a project with `project.open` evaluated its formulas before the
  plugins upgraded it, so a project saved in an older layout reported that
  its components could not be updated.
- The debug plugin's Clear command deletes the debug primitives as any
  deletion does, attaching the components mounted on them to the vehicle.
- The airfoil list no longer offers the 20 `tasopt-*` airliner airfoils, whose
  files were read wrongly.

## [0.3.1] - 2026-12-18

### Added

- Motors and propellers are drawn in the 3D Viewer. A motor is a closed can
  or an open bell with its own dimensions and an optional X mount; a
  propeller is lofted from its diameter, pitch and blade count. Motors and
  propellers have their own color pages.
- Batteries get geometry. Propulsors get a thrust direction, a puller or
  pusher configuration, and a rotation.
- Fuselages get a nose attachment anchor.
- Tube booms get an inner diameter. New booms have a 1 mm wall; booms saved
  without one stay solid.
- Formulas can use plugin extension aliases, and plugins can register a
  project-wide deriver.

### Changed

- A propulsor attached to a fuselage end turns forward or aft and keeps its
  mounting face on the end.
- Motors on a boom station sit on the boom: a puller on top, a pusher
  beneath, kept clear of the boom ends. Bridge anchors are hidden.
- Aerodynamic analysis resamples smooth fuselages, includes winglets, and
  translates root fairings more faithfully. The reference results are
  updated.

## [0.3.0] - 2026-12-13

### Added

- **Boom** and **Pod** airframe components with attachment anchors exposed to
  formulas, bilateral mirroring support, and inclusion in aerodynamic drag
  analysis.
- **Root Fairing** subpart component for wing–fuselage transitions and a
  **Raked** tip cap shape for lifting surfaces.
- **Point** (with tangent dome end condition) and **Super Ellipse** section
  profiles, plus rolling-ball end fillets for fuselage and pod end sections.
- Bilateral propulsor symmetry for twin motors attached to mirrored parent
  surfaces.
- Three control surface hinge modes (constant ratio, constant chord, and
  root-referenced fixed sweep).
- **ViewCube** navigation overlay in the 3D Viewer with home, fit-view, and
  90° roll controls, screen-space anti-aliased wireframe lines (8× MSAA), and
  crease-aware smooth loft shading.
- IBM Carbon shell icons, redesigned 2.5D model/analysis toolbar icons, and
  standardized Project Explorer context menus with grouped **Add** actions.
- Website and documentation links in the **About** dialog.

### Changed

- The main window draws its own Carbon title bar instead of the system frame:
  the application icon, the menus, the centred window title and the minimize,
  maximize and close buttons in one 40 px row. Drag the bar to move the
  window, double-click it to maximize or restore, and drag an edge to resize.
- Key/value property tables no longer show a **Property / Value** column
  header; the section title names the table. Panel title bars are Carbon panel
  headers.
- Studio is drawn in IBM Carbon: a Qt style painting Carbon's controls,
  tables and trees without style sheets, and the bundled IBM Plex fonts. Pick
  one of Carbon's four themes -- White, Gray 10, Gray 90 or Gray 100 (the
  default) -- under **View > Theme** or **Settings > Appearance**; the change
  applies at once. The Native, Blender, GitHub, Monokai and Nord themes, the
  Inter font and the `qt-themes` dependency are removed.
- Panels follow Carbon's layers: the window shell (title bar, toolbar, status
  bar, the gaps between panels) is the theme's background, every panel one
  layer above it, and the fields on a panel one more. Section titles sit on
  the panel without a band, and menus show no access-key underlines.
- Panels are divided by a 1 px line on the panel surface instead of a dark
  gap. Tabbed panels (3D Viewer and Result) show 32 px tabs on top in place
  of their title bars; a panel standing alone keeps its title bar.
- Section, page and chart titles name one thing, without "&": for example
  winglet **Orientation** and **Scaling**, Settings **Validation** and
  **Units**, the expression dialog's **Insert**, the explorer's **Formulas**,
  and the **Battery Load**, **Thrust Balance** and **Throttle** charts. Bold
  text uses Carbon's semibold weight, the weight bundled with Studio.
- Filled buttons write their label and icon in `text-on-color` in every
  theme, so they stay readable in the light themes.
- Tool bars and the status bar share the panels' layer; the 3D Viewer's
  background sits a step darker than the panels around it.
- Dialogs are Carbon modals: a `layer-01` surface with Studio's own title bar
  (title and close button; drag to move, drag an edge to resize) instead of the
  system frame, and their OK, Cancel and Close buttons carry no icons.
- Editor sections share one title, written as a Carbon data table title above
  the section's tables; section titles and the component property tabs show no
  icons.
- Lifting surface airfoils are typed in as a NACA 4- or 5-digit code (`2412`
  or `NACA 2412`), or loaded from a .dat coordinates file with **Load .dat…**.
- The lifting surface **Sections** table lists only each section's **Span**
  and **Chord**. The selected section is edited below it: its own planform
  table, where two of Span, Tip Chord, Area, Taper Ratio and Aspect Ratio are
  drivers (formulas included), its Sweep, Dihedral and Twist, and its tip
  airfoil, plus the root airfoil on section 1.
- The fuselage and pod **Sections** tables show **#**, **Profile**, **X**,
  **Width** and **Height** columns, with the length unit in the headers,
  instead of a combined size such as "94.7 × 98.6 mm". A point profile shows
  "—" and profile names are capitalized ("Super Ellipse").
- Fuselage and pod **Polygon** profiles are regular polygons of 3 to 12
  **Sides** with a vertex or a flat edge up (**Orientation**), sized by linked
  **Diameter**, **Edge Length**, **Width** and **Height**, and a **Corner
  Radius**. The vertex table is gone; Studio builds the corner points the
  engine receives. Polygons saved as corner points open as a regular polygon
  with as many corners (3 to 12) and the same outer size, and the project is
  marked modified.
- The **Winglet** component is now a **Tip Cap**, whose **Shape** in General
  is Round, Sharp, Raked or Winglet. Add it from a lifting surface's
  right-click menu (**Add Tip Cap**); a surface without one ends flat. Projects
  with a winglet or a wing tip cap setting open with a Tip Cap in its place and
  are marked modified. Plugins can register such rewrites of older project
  data with `StudioAPI.register_project_upgrader`.
- The lifting surface **Planform** table has no header: each value's driver
  check box sits before its name, drivers are edited in number cells and the
  calculated values are read-only cells in the same column, so numbers and
  units line up. Driver names are no longer bold, and **Mean Aerodyn Chord
  (MAC)** reads **MAC**. Read-only number cells everywhere are drawn as
  Carbon read-only fields.
- Master-detail **Lifting Surface** editor with **All Surface** summary,
  per-section 3-driver planform editing, and shared sweep/twist reference
  settings.
- Analysis results open all plots of a sweep in a single 2×3 grid tab and stack
  all tables in a single tab.
- Constraint **Status** shows a concise state (`Passed`, `Violated`, `Error`,
  `Disabled`) with a dedicated explanation box showing evaluated values and
  margin or excess.
- All confirmation and warning dialogs use Carbon-framed `MessageDialog`
  windows, sliders are painted in Carbon style, and text across Studio uses
  unified Carbon `TextRole` tokens.
- The status bar shows a progress bar only while a background task is running.

### Fixed

- Resampled root fairings and allocated VLM/LLT spanwise panels proportionally
  to prevent alpha sweep instability; accounted for baseline elevator deflection
  in linear trim and honored typed airfoil specs in Airfoil Analysis.
- Fixed mirrored control surface envelopes, mirrored lifting surfaces in
  aerodynamics, mirrored CG markers, central mirrored Steiner inertia for twin
  components, unique control surface IDs, winglet trailing-edge closure, and
  stale attachment anchor cleanup.
- Preserved IBM Plex fonts in tables, headers, and menus after switching
  themes, guarded engineering unit formatting against NaN/infinity, rolled back
  multi-step expression cycles cleanly, and resolved live components by ID on
  undo/redo.

### Removed

- The fuselage and pod 2D section inspector (**Inspect & Edit 2D Section...**).
  Section profiles are edited in the editor's **Section Properties** table.
- The lifting surface **Airfoil Selector & Manager** dialog, with its preset
  library, NACA generator and **Apply to All Stations**, and the airfoil
  presets' categories, which only that dialog used.
- The lifting surface **Section Profiles** section; the selected section's
  block holds its airfoils.
- The lifting surface editor's **End Caps** and **Control Surfaces** sections.
  The tip is shaped on the Tip Cap component and control surfaces are edited
  and added from the Project Explorer.

## [0.2.1] - 2026-11-29

### Added

- Whole-fuselage scaling for length, width, height, and corner radii.
- Add Control Surface action directly in the lifting surface context menu.

### Changed

- Subtle light-gray cell selection styling in the native theme using Qt's native
  table palette.
- Analysis Tables and Plots groups in Project Explorer start collapsed by default.

### Fixed

- Preserve the bundled Inter font across theme switches and Settings updates,
  and preserve dock layout after leaving maximize or full-screen mode.
- Prevent winglet loft overhang past the root plane with a smooth
  curvature-limited bend.
- Make analysis cancellation responsive across solvers and the Task UI.
- Close open Result panes automatically when the corresponding analysis or plot
  is deleted.
- Preserve Project Explorer tree expansion state across refreshes and deletions.

## [0.2.0] - 2026-11-23

### Breaking changes

- Project files record a format version (`format_version`, currently `1.0`)
  and the Studio version that saved them. Files without a format version, such
  as those saved by 0.1.0, no longer open. To open one, add
  `"format_version": "1.0"` to its `project.json` (inside the `.suav` archive).
- The workspaces are gone: Studio has one window with a toolbar, the Project
  Explorer, Properties, the 3D Viewer and the Result area.
- AeroSandbox is a regular dependency; the `aerodynamics` extra is removed.
  Install with `uv sync --locked`.
- Components are drawn in their own color, gray by default. The fixed color
  palette (yellow wings, red control surfaces) is gone.

### Added

- Analyses as part of the project: Alpha Sweep, Beta Sweep, Control
  Deflection and Operating Point (aerodynamics), Throttle Sweep, Airspeed Sweep
  and Operating Point (propulsion), and Flight Performance, each with tables,
  plots and a results summary.
- Flight Performance: the level-flight envelope with power, climb, endurance
  and range.
- An analysis can be added and run only when the design has what it needs,
  such as a control surface for Control Deflection, which deflects one chosen
  control surface.
- Electric propulsion components: propulsors with motors and propellers from a
  catalog, and batteries built from chemistry profiles.
- Lifting surfaces edited as a root and sections, with planform drivers and
  formulas.
- A color for every component, set in the Transform tab or from the Project
  Explorer menu.
- Formulas in the Mass tab and in airfoil shaping, tip cap and polygon vertex
  fields; plugin features such as structural skins in formulas and in the
  Formula Assistant.
- A new isometric icon set and one toolbar per workflow stage.
- Documentation for every modeling page and analysis, and a guide to writing
  plugins.

### Changed

- Aerodynamic coefficients, the drag breakdown, the static margin and Flight
  Performance use one reference: the main wing's planform area, span and mean
  aerodynamic chord.
- Sweep stability is evaluated at zero angle of attack (Alpha Sweep) and zero
  sideslip (Beta Sweep).
- Control surface area, area ratio and the aerodynamic hinge follow the hinge
  line drawn in the 3D Viewer.
- NACA airfoils use the same point order as imported airfoils and keep their
  open trailing edge.
- Battery series and parallel counts are limited by the model (32S, 64P), and
  out-of-range values are reported instead of crashing the editor.

### Fixed

- Deflected ailerons and mixed ruddervator commands no longer split a wing
  into two halves of half the aspect ratio in AeroBuildup.
- The Mass tab no longer counts control surfaces twice, keeps formulas, and
  stores only the edited value.
- Propulsor and battery masses follow formula changes.
- Constraints and formulas on measured geometry evaluate in the constraint
  status, the Problems list, and when a project opens or is saved.
- The Formula Assistant only inserts names the formula engine evaluates.

### Removed

- Settings that nothing used: the default loft method, the viewport palette,
  and the PyThrust data folder setting (use `PYTHRUST_DATA_DIR`).

## [0.1.0] - 2026-09-16

First public release.

[Unreleased]: https://github.com/Setuav/Studio/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/Setuav/Studio/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/Setuav/Studio/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/Setuav/Studio/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/Setuav/Studio/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/Setuav/Studio/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Setuav/Studio/releases/tag/v0.1.0
