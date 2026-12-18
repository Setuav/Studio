# API Reference

Plugins use five modules:

- `setuav_studio.api`: `StudioAPI`, the contribution descriptors, and
  `StudioPlugin`. It does not need Qt.
- `setuav_studio.ui.api`: `StudioUI`, reached as `api.ui`, with
  `PanelContribution` and `SettingsPageContribution`.
- `setuav_studio.scene`: `SceneObject`, its primitives and layers, the scene
  objects a plugin gives the 3D Viewer. It does not need Qt.
- `setuav_studio.solver`: `AbstractSolver`, `SolverConfig`, and `SolverResult`,
  with the table, plot and summary types in `setuav_studio.solver.results`.
- `setuav_studio.ui.style.icons`: `register_plugin_icons` and
  `unregister_plugin_icons`.

Other application modules are implementation details and may change at any
time.

## StudioAPI

Every `register_*` method has a matching `unregister_*` method. What a plugin
registers while its `activate` runs is unregistered by Studio when the plugin
is deactivated; see [Cleanup](index.md#cleanup).

| Area | `StudioAPI` members | Descriptor |
|---|---|---|
| Components | `register_component_type`, `register_component_model`, `register_component_deriver` | `ComponentTypeContribution`, `ComponentDeriver` |
| Project tree | `register_project_tree_provider`, `register_component_tree_provider`, `register_component_menu_provider` | `ProjectTreeNodeContribution`, `ComponentTreeNodeContribution`, `ComponentMenuItemContribution` |
| Analyses | `register_solver`, `add_solver_config`, `run_solver`, `get_solver_results`, `register_result_provider` | `AbstractSolver`, `SolverConfig`, `SolverResult` |
| Project data | `project`, `edit_component`, `edit_project`, `transaction`, `undo`, `redo` | — |
| Appearance | `component_color`, `set_component_color` | — |
| Events | `subscribe`, `publish`, `on_project_changed`, `on_selection_changed`, `set_selection` | `StudioEvents` |
| Feedback | `show_status`, `report_progress`, `tasks.submit` | — |

The project keeps only its analyses' results, and a result goes with its
analysis: removing it, undoing its creation or opening a file that lacks it.
A plugin that shows other tables in Studio's result views, a bill of
materials for example, keeps them in its own `extensions` data and gives
them with `register_result_provider`.

## StudioUI

Studio also runs without a user interface, from scripts and tests. A plugin
registers its models, derivers and solvers on `StudioAPI` always, and its
panels, editors, toolbar items and scene objects on `api.ui` only when
`api.has_ui` is true; `api.ui` raises `RuntimeError` otherwise. Import the
plugin's Qt modules inside that branch, so the plugin loads without Qt.

| Area | `api.ui` members | Descriptor |
|---|---|---|
| Panels | `register_panel`, `show_panel` | `PanelContribution` |
| Toolbar | `register_toolbar_item`, `refresh_toolbar_states` | `ToolbarContribution`, `ToolbarMenuItemContribution` |
| Menus | `register_tool` (Tools menu), `register_action` (any menu path) | `ToolContribution`, `ActionContribution` |
| Settings | `register_settings_page` | `SettingsPageContribution` |
| Editors | `register_component_editor`, `register_kind_editor` | — |
| Icons | `register_component_icon`, `register_kind_icon` | — |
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
is shown next to the solver's analyses in the Project Explorer. Add a toolbar
item in the `"analysis"` group whose callback calls `api.add_solver_config`
with a `SolverConfig` for the solver.

## Component colors

Each component's color is part of the project (`"color": "#RRGGBB"`, gray when
absent), and the 3D Viewer paints the surfaces of every scene object drawing a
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
plugin and register the folder:

```python
from pathlib import Path

if api.has_ui:
    from setuav_studio.ui.style.icons import register_plugin_icons

    register_plugin_icons(self.id, Path(__file__).parent / "assets" / "icons")
```

`assets/icons/hover.svg` then becomes the icon `hover`. Studio removes the
icons registered under the plugin's `id` when the plugin is deactivated. The isometric style of
the bundled icons is generated by `src/setuav_studio/assets/icons/tools/iso.py`.
