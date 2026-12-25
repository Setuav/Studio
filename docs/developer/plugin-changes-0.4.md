# Plugin Changes in 0.4

A plugin made for Setuav Studio 0.3 needs these changes to run on 0.4. The
[API Reference](api.md) describes the interface as it is now.

## Package

- A plugin is a Python package with an entry point, installed from the Plugin Manager.
  Plugin archives, the user plugin folder and `SETUAV_STUDIO_PLUGINS_DIR` are gone. While
  you work on one, add its folder under **Development Folders** in the Plugin Manager.
- Require the Studio versions it runs on: `setuav-studio>=0.4,<0.5`. Studio does not
  activate a plugin made for another version.
- Studio undoes what a plugin registered when it is deactivated. The `unregister_*`
  methods are gone, and `deactivate` is optional.

`setuav-studio plugin new` starts a package with all of this, and tests.

## User interface

`StudioAPI` runs without Qt, so scripts can use it. What needs a user interface is on
`api.ui`: check `api.has_ui` first, and import your Qt modules only then.

| 0.3 | 0.4 |
|---|---|
| `api.register_panel`, `show_panel` | `api.ui.register_panel`, `show_panel` |
| `api.register_toolbar_item`, `refresh_toolbar_states` | `api.ui.register_toolbar_item`, `refresh_toolbar_states` |
| `api.register_tool`, `register_action` | `api.ui.register_tool`, `register_action` |
| `api.register_settings_page` | `api.ui.register_settings_page` |
| `api.register_component_editor`, `register_kind_editor`, `register_kind_icon` | the same on `api.ui` |
| `ComponentTypeContribution(editor=...)` | `api.ui.register_component_editor` |
| `api.viewport` | `api.ui.viewport` |
| `PanelContribution`, `SettingsPageContribution` in `setuav_studio.api` | the same in `setuav_studio.ui.api` |
| `register_plugin_icons(id, folder)` | the plugin's `icons = "assets/icons"` |
| `SceneObject` in `setuav_studio.ui.viewport` | the same in `setuav_studio.scene` |

Studio keeps a scene layer up to date from the project with
`api.register_scene_provider`, which needs no Qt.

## Components

| 0.3 | 0.4 |
|---|---|
| `api.register_component_model` | `ComponentTypeContribution(model=...)` |
| `api.register_component_deriver` | `ComponentTypeContribution(derive=...)` |
| `api.register_component_icon` | `ComponentTypeContribution(icon=...)` |
| `BaseComponentEditor(parameter_fields=...)` | the fields of the type's `model` |
| `bind_parametric_properties` | `bind_item_fields` |
| a component's `mirror` and `symmetry` parameters | its `mirror`: `"XZ"`, `"XY"` or `"YZ"`, read with `api.mirror_plane` |
| `available_when(target)` of an anchor | `available_when(target, components)` |

- A `Component` model wraps a component's data and does not change it. Change a component
  with `api.set_field`, which checks the value and can be undone.
- `edit_component` with a copy of a component changes only what `change` changes in the
  copy.
- A value outside a field's limits is refused, not changed to the limit.

## Projects

| 0.3 | 0.4 |
|---|---|
| `api.register_project_upgrader` | `api.register_project_upgrades`, a list of steps |
| `ProjectDocument.kind`, `location` | `path`, always a `.suav` file |
| `api.clear_progress`, `ProjectDocument.clear_solver_results`, `clear_solver_configs` | gone |

## Formulas

A value has one name, that of its field: `main_wing.span`, `main_wing.position_x`,
`fuselage.segments[0].sections[1].width`. Studio rewrites the formulas of saved projects,
not those in a plugin's code.

## Background tasks

Tasks run on plain threads. Their callbacks run on the UI thread when Studio has a user
interface, and otherwise in `api.tasks.wait_for_done()`. Studio's core objects notify
through `setuav_studio.signal.Signal`, not Qt signals.

## New

- **Fields**: `component_fields`, `get_field` and `set_field` read and write every
  component type the same way.
- **Records**: `register_record_type` keeps a plugin's own data about a component or the
  project.
- **Operations and catalogs**: `register_operation` and `register_catalog` give scripts
  what the plugin can do and pick from.
- **Outputs**: a solver with `KIND = "output"` makes files, kept in the project.
- **Analyses**: a solver takes the results of others with `INPUTS`, tells what to doubt in
  `SolverResult.warnings`, and makes earlier results out of date with `VERSION`.
- **Tests**: `setuav_studio.testing` checks a plugin's lifecycle and imports.
- **Translations**, since 0.4.1: the plugin's `translations` names the folder with its
  texts in other languages; see [Translate it](writing-a-plugin.md#translate-it).
