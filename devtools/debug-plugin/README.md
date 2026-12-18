# Setuav Debug Plugin

A plugin for [Setuav Studio](https://github.com/Setuav/Studio) that
tries every part of Studio's plugin API, to check that each works: install it
in a Studio build and use its tools.

Install it from Studio's Plugin Manager, **Install Plugin…**, by its name:

```text
setuav-debug-plugin
```

or from the command line:

```console
setuav-studio plugin install setuav-debug-plugin
```

## What it adds

- **Primitives**: box, cylinder, ring, plane, line, triangle, loft, point and
  arrow components, from the **Primitives** toolbar button, drawn on their own
  viewport layer with their envelopes.
- **Probes**: a **Debug** node in the project tree and a **Probe** node under
  each primitive open the probe page; a primitive's context menu has them too.
  Each probe tries one thing: reporting and clearing a problem, a background
  task with progress, running the plugin's own module in a separate process,
  and recording a probe in the project's data. The **Probe Log** lists them in
  Studio's result views.
- **Debug: Above the Box**, an attachment anchor on boxes.
- A project deriver that counts the primitives, and an upgrader for probes
  saved in an older layout.
- **Mock Analysis**: an analysis that generates tables and plots of a chosen
  size and duration.
- **Debug panel**: the selection, project, events, memory and uptime.
- **Settings → Debug**: the number of steps of the background probe.

Without a user interface, in a script, it registers the primitives, the mock
analysis, the anchor, the deriver, the upgrader and the probes.
