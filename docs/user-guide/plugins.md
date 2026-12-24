# Plugin Manager

Open **Tools → Plugin Manager** to see the plugins, turn them on or off, and
install, update or remove them.

Each row of **Plugins** shows a plugin's version, where it comes from and its
status:

- **Built-in**: shipped with Setuav Studio.
- **Installed**: installed from the Plugin Manager or with
  `setuav-studio plugin install`.
- **Environment**: a package in the Python environment Studio runs in.
- **Development**: loaded from a folder under **Development Folders**.

The **Enabled** check box turns a plugin on or off; Studio remembers the
choice. A plugin made for another Studio version is listed as
**Incompatible** and cannot be enabled; its tooltip says which versions it
needs. A plugin that is enabled but could not start is listed as **Failed**,
with the reason in its tooltip and under **Issues**.

## Installing, updating and removing

- **Install Plugin…** asks for a package name, optionally with a version such
  as `acme-uav-tools>=1.2`, or a wheel file. Studio downloads it and what it
  needs, and activates it.
- **Update Plugins** updates every installed plugin to the newest version that
  fits this Studio. The plugins that changed stop and start again with their new
  version; the project stays open.
- The trash button at the end of the **Plugins** title removes the selected
  installed plugin, with the packages only it needs.

Studio looks for newer versions once a day, as it does for
[its own](interface.md#settings-and-shortcuts): **Update available** in the status
bar tells of them, and **Version** shows the one there is, such as
`1.2.0 (1.3.0 available)`.

These run in the background; the dialog waits, and stays open, until one
finishes. While a task runs, such as an analysis, plugins are not updated or
removed. A plugin that brings compiled modules needs a restart after its update,
and the message says so. A plugin that needs a different version of a package Studio itself
uses is not installed, and the message says which package and version. Studio
installs only packages published as wheels; it does not build from source.

Installed plugins live in the `plugins` folder of Studio's data folder,
apart from Studio's own packages. After Studio itself is updated, **Issues**
asks you to update them once.

## Projects that need plugins

A saved project lists the plugins it uses. Opening a project that needs a
plugin you have not installed offers to install it; **Install** opens the
Plugin Manager and installs it there. Without it the project still opens and
keeps the plugin's data, and the status bar names the missing plugin.

## Development folders

**Development Folders** lists plugin projects Studio loads from their source,
one row per folder; **Add Folder…** and **Remove Folder** change the list.
Removing a folder deactivates its plugins at once; adding it again loads its
current source. The refresh button at the end of the **Plugins** title searches again.

Import, compatibility and activation failures appear under **Issues**, which
is shown only while there is one. If Studio closes while it loads or
activates a plugin, that plugin is disabled at the next start and listed
there; enable it again to retry. A disabled plugin is not loaded at all.

## From the command line

The same operations run without the user interface:

```console
setuav-studio plugin list
setuav-studio plugin install acme-uav-tools
setuav-studio plugin update
setuav-studio plugin remove acme-uav-tools
setuav-studio plugin disable com.acme.uav-tools
```

`plugin list` shows each plugin as enabled, disabled or incompatible without
loading any.

On Windows the command is `setuav-studio.exe` in Studio's installation
folder; the shortcuts start `Setuav Studio.exe` beside it.

For creating plugins, see the [Developer documentation](../developer/index.md).
