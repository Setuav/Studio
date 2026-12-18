# Developer Guide

Plugins are Python packages that extend Setuav Studio. A plugin can add
panels, toolbar items, menu commands, settings pages, component types and
their editors, analyses, and nodes in the Project Explorer. The bundled
plugins in `src/plugins/` use the same interface;
`src/plugins/flight_performance/` is the smallest of them.

- [Writing a Plugin](writing-a-plugin.md) builds a complete plugin that adds
  an analysis.
- [API Reference](api.md) lists what `StudioAPI` offers.

## Plugin lifecycle

A plugin is an object with an `id` and an `activate(api)` method. Studio
activates it at startup, and the plugin registers its contributions through
the `StudioAPI` it receives. When the plugin is disabled, removed or Studio
exits, Studio undoes everything it registered during `activate`; an optional
`deactivate(api)` releases what Studio cannot see.

```mermaid
sequenceDiagram
    participant Studio
    participant Plugin
    Studio->>Studio: discover built-in plugins, development folders and entry points
    Studio->>Plugin: activate(api)
    Plugin->>Studio: register panels, toolbar items, solvers, ...
    Note over Studio,Plugin: the plugin's contributions are in use
    Studio->>Plugin: deactivate(api), if it has one, when disabled or on exit
    Studio->>Studio: undo every registration made during activate
```

## Discovery and loading

### Installed packages

Declare the entry point in the package's `pyproject.toml`:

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
alone.

Release the rest in `deactivate(api)`: plugin icons
(`unregister_plugin_icons`), viewport layers, scene objects, open windows,
threads, and anything registered after `activate` returned, such as from a
toolbar callback.

### Project requirements

When a project is saved, Studio lists the plugins it needs under `plugins`,
as `{"id": ..., "version": ">=1.2.0", "package": "acme-uav-tools"}`. A plugin
is needed when the project has a component of a type it registered, an
analysis of a solver it registered, or data under its `id` in the project's or
a component's `extensions`; keep a plugin's project data there, under its
`id`. Built-in plugins are not listed.

A missing or older plugin is reported as a project issue, and the project
still opens. When the plugin is not installed at all, Studio offers to install
its package.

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

## Testing a plugin

Verify that the plugin can be activated, deactivated, and activated again.
Activate and deactivate it through a `PluginManager`, as Studio does, so the
registrations are undone; calling `plugin.deactivate(api)` alone runs only
the plugin's own cleanup.

Test it both ways: with `StudioAPI()` alone, as scripts run Studio, and with a
user interface attached by `StudioUI(api)` from `setuav_studio.ui.api`.

## Security

!!! danger "Plugins are not sandboxed"
    Plugins run inside the Setuav Studio process with the application's file,
    network, and operating-system permissions. Install them only from
    publishers you trust.
