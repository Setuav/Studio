# Developer Guide

Plugins are Python packages that extend Setuav Studio. A plugin can add
component types and their editors, analyses, outputs, operations and catalogs for
scripts, panels, toolbar items, menu commands, settings pages, and nodes in the
Project Explorer. The bundled plugins in `src/plugins/` use the same interface;
`src/plugins/flight_performance/` is the smallest of them.

- [Writing a Plugin](writing-a-plugin.md) builds a complete plugin that adds
  an analysis.
- [Packaging and Publishing](publishing.md) builds the plugin into a wheel
  and shares it.
- [API Reference](api.md) lists what `StudioAPI` offers.
- [Plugin Changes in 0.4](plugin-changes-0.4.md) tells what to change in a plugin made
  for 0.3.

## Plugin lifecycle

A plugin is an object with an `id` and an `activate(api)` method. Studio
activates it at startup, and the plugin registers its contributions through
the `StudioAPI` it receives. When the plugin is disabled or removed, Studio
undoes everything it registered during `activate`; an optional
`deactivate(api)` releases what Studio cannot see. Studio does not deactivate
plugins when it exits, so keep nothing there that must be saved.

```mermaid
sequenceDiagram
    participant Studio
    participant Plugin
    Studio->>Studio: discover built-in plugins, development folders and entry points
    Studio->>Plugin: activate(api)
    Plugin->>Studio: register panels, toolbar items, solvers, ...
    Note over Studio,Plugin: the plugin's contributions are in use
    Studio->>Plugin: deactivate(api), if it has one, when disabled or removed
    Studio->>Studio: undo every registration made during activate
```

## Discovery and loading

### Installed packages

Studio activates the plugins installed in its plugin environment, from the
Plugin Manager or with `setuav-studio plugin install`, and those in the Python
environment it runs in. Declare the entry point in the package's
`pyproject.toml`:

```toml
[project]
name = "acme-uav-tools"
version = "1.0.0"
dependencies = ["setuav-studio>=0.4,<0.5"]

[project.entry-points."setuav_studio.plugins"]
"com.acme.uav-tools" = "acme_uav_tools.plugin:AcmePlugin"
```

The target may be a plugin class or instance with:

- `id`: stable reverse-domain identifier.
- `requires`: optional tuple of plugin IDs that must be active before this plugin activates.
- `icons`: optional folder path (relative to the plugin module) holding SVG icons named `<name>.svg`.
- `translations`: optional folder path, relative in the same way, holding the plugin's
  [translations](writing-a-plugin.md#translate-it).
- `activate(api)`, and optionally `deactivate(api)`.

The `setuav-studio` requirement states the Studio versions the plugin runs
on. Studio lists a plugin that needs another version but does not activate
it, and reports why under the Plugin Manager's **Issues**.

### Development folders

While you work on a plugin, add its project folder under **Development
Folders** in the Plugin Manager. Studio then loads the plugin from its source,
from `src/` when the project has one, without installing it.

### Startup and activation

On startup the host collects the built-in plugins, the development folders
and the installed entry points, in that order, keeps the first plugin of each
`id`, orders them topologically by `requires` (alphabetical by `id`
when independent), and calls `activate(api)`.
Contributions become available only after activation returns.

### Cleanup

Studio records every `register_*` call and listener subscription a plugin
makes through `StudioAPI` and `api.ui` while its `activate` runs, and undoes
them, the last first, after the plugin is deactivated, or right away when
`activate` raises. A registration another plugin has replaced since is left
alone, and a component type the plugin overrode comes back. What listeners of
others register while they run during `activate` stays theirs. The problems
reported with `set_problems` under the plugin's `id`, its icons and its
translations are removed too.

Release the rest in `deactivate(api)`: overlays drawn straight on the
viewport, open windows, threads, and anything registered after `activate` returned, such as
from a toolbar callback or when a project opens.

### Project requirements

When a project is saved, Studio lists the plugins it needs under `plugins`,
as `{"id": ..., "version": ">=1.2.0", "package": "acme-uav-tools"}`. A plugin
is needed when the project has a component of a type it registered, a record of
a type it registered, an analysis of a solver it registered, or data under its
`id` in the project's or a component's `extensions`; keep a plugin's project data
there, under its `id` (or as records named `<plugin id>:<name>`). Built-in
plugins are not listed.

Only plugins installed in Studio's plugin environment record their
`package`; one loaded from a development folder may not be published.

A missing, older, disabled or failed plugin is reported as a project issue,
and the project still opens. So is one whose data the project's `extensions`
hold but its `plugins` list leaves out, as in projects saved before Studio
listed them; saving lists it. When the plugin is not installed at all and its entry names a
package, Studio offers to install `package` with `version`. It offers only a
plain package name, never a URL or a path, since a project file may come from
anyone.

A plugin can also declare `provides = {"com.acme.uav-tools": "1.2.0"}`; the
key is a capability another plugin can list in `requires`, or a project in
`plugins`.

### Failure scenarios

- An import or entry-point error is logged and the plugin is skipped.
- An exception from `activate` is isolated; other plugins still start.
- A duplicate plugin ID is ignored after the first successful activation.

The host records these failures as load issues shown in the Plugin Manager.
Plugins should check their optional dependencies before registering UI and
report actionable errors with `api.show_status`.

## A process of its own

A plugin that opens a window in a separate process, or runs other long work
there, starts it with `setuav_studio.plugin.module_command`:

```python
import subprocess

from setuav_studio.plugin import module_command

subprocess.Popen(module_command("acme_tools.viewer", str(path)))
```

The module runs as `__main__` with the arguments in `sys.argv[1:]`, on
Studio's Python with the installed plugins and development folders
importable. Use it rather than `sys.executable`: in the packaged Studio that
is Studio itself, not a Python.

## Testing a plugin

`setuav_studio.testing` holds the helpers the project from
`setuav-studio plugin new` uses. It imports without Qt.

- `studio(ui=False)`: a new Studio with no plugins; `ui=True` attaches a user
  interface, which needs a `QApplication`.
- `activate(plugin, api)`: activates the plugin as Studio does, after the
  built-in plugins it `requires`, and returns the `PluginManager`; its
  `deactivate(plugin.id)` undoes what the plugin registered. Calling
  `plugin.deactivate(api)` alone runs only the plugin's own cleanup.
- `check_lifecycle(make_plugin, api, project=None)`: activates, deactivates
  and activates the plugin again, and fails when a registration outlives the
  plugin. Pass a `project` to open one while the plugin is active.
- `check_imports_without_qt(modules)`: imports the modules in a new Python
  process without Qt, and fails with the tracebacks of those that need it.

Test the plugin both ways: with `studio()`, as scripts run Studio, and with
`studio(ui=True)`. Give each test its own Studio data folder by setting
`SETUAV_STUDIO_DATA_DIR`, as the template's `tests/conftest.py` does.

## Security

!!! danger "Plugins are not sandboxed"
    Plugins run inside the Setuav Studio process with the application's file,
    network, and operating-system permissions. Install them only from
    publishers you trust.
