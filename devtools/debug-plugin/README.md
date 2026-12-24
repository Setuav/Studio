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
- **Markers**: records on the primitives, from **Add → Marker** in a primitive's
  context menu. A marker is a node of the project tree and a ring on a post in the
  3D Viewer, has a page and fields that formulas and scripts read, and is picked
  from a catalog in a script: `markers.red_small`.
- **Probes**: a **Debug** node in the project tree and a **Probe** node under
  each primitive open the probe page; a primitive's context menu has them too.
  Each probe tries one thing: reporting and clearing a problem, a background
  task with progress, running the plugin's own module in a separate process,
  and recording a probe in the project's data. The **Probe Log** node lists them.
- **Debug: Above the Box**, an attachment anchor on boxes.
- A project deriver that counts the primitives, and an upgrade step for
  probes saved in an older layout.
- **Mock Analysis**: an analysis that generates tables and plots of a chosen
  size and duration, and ends with a result, a warning or an error.
- **Mock Flight**: an analysis that takes the result of a mock analysis, and gives
  a flight time and a distance.
- **Sample Output**: files made in two steps, the second from the first one's, or
  an output that fails at its second step. `debug.make_files` makes it in a script.
- **Tools → Debug → Add Demo Script**: a script on all of these.
- **Debug panel**: the selection, project, events, memory and uptime.
- **Settings → Debug**: the number of steps of the background probe.

Without a user interface, in a script, it registers the primitives, the markers
and their catalog, the analyses, the sample output, the anchor, the deriver, the
upgrade step and the probes.

## Trying a Studio build with it

Start with a new project and save it in an empty folder: the demo script writes files
beside it. Each step is what to do, and what Studio should show.

### The demo script

1. **Tools → Debug → Add Demo Script**, then **Run** (F5). It opens in a tab, asks how
   many crate heights to try under **Output**, and goes on at Enter.
2. While it runs, try to edit the project. It takes no edits.
3. When it ends, **Output** has a table whose last row is `Failed`, and a chart opens in a
   window of its own.
4. The project has a crate, a pole and a marker on each, one of them blue; a constraint
   that does not hold, in **Problems**; an analysis with a warning; the output **Demo
   Files**; and two charts and two tables under the script. The folder of the project has
   `demo files`.
5. Change `crate_height` in the project's parameters. The crate and its marker follow, and
   the analysis and the script are marked as out of date.
6. **Run** again. It fails as the project has a crate already, the line is marked and
   nothing changes.
7. **Undo** until the crate is gone, **Run**, and press **Stop** while it asks. The project
   stays as it was.

### By hand

1. **Primitives → Box**, then right-click it, **Add → Marker**. Set its height, size and
   color on its page, empty its size again, rename it, and undo each.
2. Right-click the box, **Debug → Report a Problem**. The box turns yellow in the project
   tree, until **Clear Problems**.
3. **Add Mock Analysis → Mock Analysis**, and run it with each choice of **Ends With**: a
   result, a warning in **Problems**, an error.
4. **Add Mock Analysis → Mock Flight**, and run it. The mock analysis runs first when its
   result is out of date.
5. In **Edit → Settings…**, choose other units for duration and distance. The mock flight's
   summary, table and plot follow, and the project does not change.
6. **Sample Output → Make Output**. Its steps show their progress; save its files from its
   page and rename it. **Make Output That Fails** keeps the first step and says why the
   second failed. Start one and cancel it. Save the project, open it again, and the files
   are still there; delete the output, and they are gone.
7. Change something without saving, wait more than two minutes, and end Studio's process
   from the system. Studio offers to recover the project when it starts again.
