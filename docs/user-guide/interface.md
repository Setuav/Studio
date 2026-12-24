# Interface

Setuav Studio uses a single window. The toolbar adds model parts and
analyses, the Project Explorer lists everything in the project, the Properties
panel edits the selected item, and the center area shows the 3D Viewer and the
open analysis tables and plots as tabs.

![Setuav Studio with a vehicle in the 3D Viewer](images/design.png)

## Toolbar

The toolbar is grouped from left to right:

- **File** — New Project, Open Project, and Save.
- **Edit** — Undo and Redo.
- **Parameters** — Add Constant, Formula Assistant, and Add Constraint.
- **Model** — Add Fuselage, Lifting Surface, Control Surface, Pod, Boom,
  Propulsor, Battery, and Point Mass. New parts start from a default shape;
  change it in the Properties panel.
- **Analysis** — one button per analysis type, followed by **Run Analysis**.

## Project Explorer

The tree holds these groups:

- **Vehicle** — the components of the aircraft. Control surfaces, root
  extensions, and tip caps appear under their lifting surface, and the motor and
  propeller under their propulsor.
- **Constants** — named values that fields and formulas can reference.
  Constraints, when the project has any, are listed in their own group.
- **Analyses** — each analysis with its **Tables** and **Plots** after it runs.
- **Scripts** — the scripts of the project, when it has any; under each are the
  tables and plots it saved. See [Scripts](scripts.md).
- **Outputs** — the files a plugin made of the project, once it has made them:
  each output with its steps, and their **Tables**. Select a
  step to see its summary and save its files with **Save … As**. Outputs are
  kept in the project file; rename them like other items. Deleting a step deletes
  the steps made from it too. Deleting an output or a step is not undone.

Use the filter box to find an item by name, and the buttons beside it to expand
or collapse the whole tree. Right-click an item to rename, delete, or run it.

## Properties

The Properties panel edits the item selected in the tree or in the 3D Viewer.
Numeric fields accept a number or a formula that uses the project constants;
see [Parametric Model](parametric-model.md).

Components show an icon tab bar at the top of the panel (hover for tab names):

- **Parameters** — the component's own geometry or electrical settings.
- **Transform** — attachment, position, rotation, and display color.
- **Envelope** — the component's local bounding envelope and volume. For
  geometry components it is derived from the shape; for non-geometric
  components (such as a battery or point mass) you can define a **Box**,
  **Cylinder**, or **Sphere** envelope with **Size** and **Local Offset**.
- **Mass** — component mass, local CG, and inertia tensor (see
  [Mass and Balance](../modeling/mass-balance.md)).

Pure geometry subparts (**Tip Cap** and **Root Extension**) show only their
parameters; they move, color, and weigh with their lifting surface.

Selecting **Vehicle** shows the component count, total mass, and center of
gravity.

## View area

The center of the window holds the 3D Viewer and open analysis results as tabs:

- Selecting **Plots** under an analysis (or right-clicking and choosing **Open
  All Plots**) opens all plots of that analysis together in one tab arranged in
  a 2×3 grid.
- Selecting **Tables** under an analysis (or **Open All Tables**) opens all
  tables of that analysis stacked vertically in one tab.
- Selecting an individual plot or table opens it in its own tab; if it is
  already open, its tab comes forward.

The current tab shows a close button. **View → 3D Viewer** closes the 3D Viewer
and opens it again.

## 3D Viewer

Drag with the left button to orbit, the middle button to pan, and the right
button or the scroll wheel to zoom. Click a part to select it. The bar at the
bottom of the viewer switches between solid, wireframe, and transparent
display, colored or monochrome parts, the reference grid, the center of
gravity marker, the camera views, and fit to view (**F**). The last button
saves a screenshot.

### Component colors

Every component is drawn in its own color, gray by default. To change it,
open the component's **Transform** tab and click the color under
**Appearance**, or right-click the component in the Project Explorer and
choose **Set Color…**. A color picker opens there: pick a swatch of the
Carbon palette or one of your recent colors, type a hex code and press Enter,
or click **More…** to pick any color by hue and saturation. **Default** in the picker
(or **Reset Color** in the right-click menu, shown when a custom color is set)
returns to gray. A subpart without a color of its own (**Control Surface**,
**Tip Cap**, **Root Extension**) is drawn in the color of the surface it is
part of, and can be clicked and colored on its own. A mirrored half is drawn in the color of
the component it copies. The monochrome button of the 3D Viewer draws every
part in one color.

## Analyses

The **Analysis** group of the toolbar adds analyses, which appear under
**Analyses** in the Project Explorer; **Run Analysis** runs the current one.
Their tables and plots open as tabs of the view area. See
[Analyses](../analyses/index.md).

## Status bar

The bar along the bottom of the window shows:

- **Problems badge** (left) — live error and warning counts; click to open the
  **Problems** window listing expression, constraint, project, and plugin
  issues.
- **Status message** — the latest notification from edits, file actions, and
  analyses.
- **Background tasks** (right, while tasks run) — an inline progress bar, a
  `+N` button when additional tasks are active, and a cancel button.
- **Update available** (right, only then) — a newer Setuav Studio or plugin is
  out; click it to update Studio or to open the **Plugin Manager**.
- **Tool buttons** (far right) — quick access to the **Command Palette**,
  **Task Manager**, and **Log** window.

## Settings and shortcuts

**Edit → Settings** holds the general, appearance, and unit settings and the
pages that plugins add. **Appearance** sets the **Color Theme** (**Light**,
**Light Gray**, **Dark Gray**, or **Dark**) and the **Font Size** (**Small**,
**Default**, or **Large**). The theme can also be changed from **View → Theme**
and takes effect at once; a new font size takes effect when Studio restarts.

**Help → Check for Updates…** looks for a newer Setuav Studio and newer versions
of the installed plugins. Studio also looks by itself, at most once a day when it
starts, by reading the list of releases on GitHub and the plugins' package index;
it installs nothing by itself. **General → Updates** in the settings turns that off.

**Update and Restart** downloads the new Studio in the background and checks it
against its published checksum. When it is ready, **Restart Now** asks about unsaved
changes, closes Studio, installs the new version and starts it; with **Later**, the
download is kept. On Windows this works for a Studio installed with the installer,
and Windows asks for administrator rights. On Linux it works for the AppImage, which
keeps its file name. For any other Studio, **Open Download Page** is there instead.

| Shortcut | Action |
|---|---|
| Ctrl+Shift+P or F1 | Command Palette |
| Ctrl+T | Task Manager |
| Ctrl+P | Plugin Manager |
| Ctrl+Z / Ctrl+Shift+Z | Undo / Redo |
| F | Fit model in view |
| F5 | Run the script in the open tab |
| Ctrl+Space | Propose names in a script |
| Ctrl+/ | Comment the selected lines of a script, or the other way round |
