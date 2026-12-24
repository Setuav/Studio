# Packaging and Publishing

A plugin ships as a Python wheel. People install it from the Plugin Manager or
with `setuav-studio plugin install`, by package name from a package index, or
from the wheel file.

## Versions

The `setuav-studio` requirement in `pyproject.toml` states the Studio versions
the plugin runs on. Before 1.0 Studio may change the plugin interface in each
minor release, so a plugin made on 0.4 declares `setuav-studio>=0.4,<0.5`;
`setuav-studio plugin new` writes the requirement of the Studio it runs on.
A release candidate comes before its release: Studio 0.4.0rc3 is not `>=0.4`,
so a plugin to try on it declares `>=0.4.0rc3`.
Studio does not activate a plugin made for other versions, and does not
install one.

Studio's own packages, such as PySide6 and NumPy, are shared with the plugins
and are never installed again. A plugin that needs a version of one of them
other than Studio's is refused, with the package and version in the message.
Other dependencies are installed next to the plugin.

An update stops the plugin, forgets its modules and activates the new version in
the same Studio, so `deactivate(api)` must release what Studio cannot see. A
compiled module cannot be loaded twice: with one, in the plugin or in a package
it needs, the new version loads after a restart. Windows does not replace a
compiled module that is loaded; there, disable the plugin and restart before
updating it.

## Build

```console
uv build
```

writes the wheel and the source archive to `dist/`. Install the wheel to try
it as users will:

```console
setuav-studio plugin install dist/hover_power-0.1.0-py3-none-any.whl
setuav-studio plugin list
```

Remove it again with `setuav-studio plugin remove hover-power`.

## Publish

Upload the wheel to a package index, such as PyPI. Studio installs wheels
only, for the plugin and for every package it needs, so a dependency
published only as source cannot be used.

```console
uv publish
```

People then install it by name, optionally with a version:

```console
setuav-studio plugin install hover-power
setuav-studio plugin install "hover-power>=0.2"
```

To install from another index, a company's for example, pass `--index-url`
to `install`, `update` and `sync`, or set `plugins/index_url` in
`settings.json` in Studio's data folder so the Plugin Manager uses it too.

Keep the package name once it is published: projects that use the plugin
record it, and Studio offers to install that package when such a project
opens without the plugin.

## Update

Raise `version` in `pyproject.toml`, build and publish again. **Update
Plugins** in the Plugin Manager, or `setuav-studio plugin update`, installs
the newest version that fits the user's Studio.
