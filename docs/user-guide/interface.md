# Interface

[![The window of Setuav Studio, with its parts numbered](images/interface.webp)](images/interface.webp)

1. [**Toolbar**](#toolbar) — adds model parts and analyses.
2. [**Project Explorer**](#project-explorer) — lists everything in the project.
3. [**View area**](#view-area) — the 3D Viewer, tables, plots and scripts, as tabs.
4. [**Viewer bar**](#3d-viewer) — how the model is drawn.
5. [**View cube**](#3d-viewer) — where the model is seen from.
6. [**Properties**](#properties) — edits the selected item.
7. [**Status bar**](#status-bar) — problems, messages and running tasks.

## Toolbar

![The toolbar, with its groups numbered](images/toolbar.webp)

1. **File** — New Project, Open Project, and Save.
2. **Edit** — Undo and Redo.
3. **Parameters** — Add Constant, Formula Assistant, and Add Constraint.
4. **Model** — Add Fuselage, Lifting Surface, Control Surface, Pod, Boom,
   Propulsor, Battery, and Point Mass.
5. **Analysis** — one button per analysis type, followed by **Run Analysis**.
6. **Scripts** — New Script, Run Script, and Save Script As.

## Project Explorer

The tree holds these groups:

- **Vehicle** — the components of the aircraft. Control surfaces, root
  extensions, and tip caps appear under their lifting surface, and the motor and
  propeller under their propulsor.
- **Constants**, **Equations**, and **Constraints** — named values, those with a
  formula, and design rules. See [Parametric Model](parametric-model.md).
- **Analyses** — each analysis with its **Tables** and **Plots** after it runs.
- **Outputs** — the files a plugin made of the project: each output with its
  steps, and their **Tables**. Select a step to see its summary and save its
  files with **Save … As**. Outputs are kept in the project file. Deleting a
  step deletes the steps made from it too. Deleting an output or a step is not
  undone.
- **Scripts** — the scripts of the project; under each are the tables and plots
  it saved. See [Scripts](scripts.md).

All but **Vehicle** appear once the project has such an item. Use the filter box
to find an item by name, and the buttons beside it to expand or collapse the
whole tree. Right-click an item to rename, delete, or run it.

## Properties

The Properties panel edits the item selected in the tree or in the 3D Viewer.
Numeric fields accept a number or a formula that uses the project constants;
see [Parametric Model](parametric-model.md).

A component has four tabs:

![The tabs of a component in the Properties panel, numbered](images/properties.webp){ width="512" }

1. **Parameters** — the component's own geometry or electrical settings.
2. **Transform** — attachment, position, rotation, and display color.
3. **Envelope** — the component's local bounding envelope and volume. For
   geometry components it is derived from the shape; for non-geometric
   components (such as a point mass) you can define a **Box**, **Cylinder**, or
   **Sphere** envelope with **Dimensions** and **Local Offset**. A battery's
   shape and dimensions follow its **Pack Format**, unless that is **None**.
4. **Mass** — component mass, local CG, and inertia tensor (see
   [Mass and Balance](../modeling/mass-balance.md)).

Pure geometry subparts (**Tip Cap** and **Root Extension**) show only their
parameters; they move, color, and weigh with their lifting surface.

Selecting **Vehicle** shows the component count, total mass, and center of
gravity.

## View area

The 3D Viewer, open tables and plots, and open scripts are tabs. Select a table,
a plot, or a script in the Project Explorer to open it;
[Analyses](../analyses/index.md) describes the tabs of results.
**View → 3D Viewer** closes the 3D Viewer and opens it again.

## 3D Viewer

Drag with the left button to orbit, the middle button to pan, and the right
button or the scroll wheel to zoom. Click a part to select it.

![The bar of the 3D Viewer, with its buttons numbered](images/viewer-bar.webp){ width="319" }

1. Solid surface
2. Wireframe: **Off**, **Feature Edges** or **Full Mesh**
3. Transparency
4. Component colors
5. Monochrome
6. Reference grid
7. Perspective or orthographic projection
8. Layers
9. Center of gravity
10. Save a screenshot

Click a face, edge, or corner of the cube in the corner of the viewer to look
from there. The buttons below it show the isometric view, fit the model in view
(**F**), and turn the view by 90°.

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

## Status bar

The bar along the bottom of the window shows:

- **Problems badge** (left) — live error and warning counts; click to open the
  **Problems** window.
- **Status message** — the latest notification from edits, file actions, and
  analyses.
- **Background tasks** (right, while tasks run) — an inline progress bar, a
  `+N` button when additional tasks are active, and a cancel button.
- **Update available** (right, only then) — a newer Setuav Studio or plugin is
  out; click it to update Studio or to open the **Plugin Manager**.
- **Tool buttons** (far right) — quick access to the **Command Palette**,
  **Task Manager**, and **Log** window.

## Settings

**Edit → Settings…** has these pages, and those that plugins add:

- **General** — the **Language** of Studio, which takes effect when Studio restarts,
  whether it reopens the last project, how many recent projects it lists, whether it
  looks for updates, and what **Schema Validation** does with a project file that is
  not valid. **System** shows Studio in the language of your computer when Studio has
  it, else in English. The project, formulas and scripts are the same in every
  language.
- **Appearance** — the **Color Theme** (**Light**, **Light Gray**, **Dark Gray**,
  or **Dark**), also under **View → Theme**, and the **Font Size** (**Small**,
  **Default**, or **Large**), which takes effect when Studio restarts.
- **Units** — a **System Preset** (**Metric (SI Standard)**, **Aviation
  Standard**, or **Imperial (US Customary)**) or a unit of your choice for each
  quantity, and the number of digits results are shown with. They change what
  is shown and how a typed number is read, not the project; see
  [Units](parametric-model.md#units).

## Updates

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

## Shortcuts

| Shortcut | Action |
|---|---|
| Ctrl+Shift+P or F1 | Command Palette |
| Ctrl+T | Task Manager |
| Ctrl+P | Plugin Manager |
| Ctrl+N / Ctrl+O | New / open project |
| Ctrl+S / Ctrl+Shift+S | Save / Save As |
| Ctrl+Z | Undo |
| Ctrl+Shift+Z, on Windows also Ctrl+Y | Redo |
| Delete | Delete the part selected in the 3D Viewer |
| F | Fit model in view |
| F5 | Run the script in the open tab |
| Ctrl+Space | Propose names in a script |
| Ctrl+/ | Comment the selected lines of a script, or the other way round |
