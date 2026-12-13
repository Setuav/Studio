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
- **Model** — Add Fuselage, Lifting Surface, Control Surface, Boom, Pod,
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

Use the filter box to find an item by name, and the buttons beside it to expand
or collapse the whole tree. Right-click an item to rename, delete, or run it.

## Properties

The Properties panel edits the item selected in the tree or in the 3D Viewer.
Numeric fields accept a number or a formula that uses the project constants;
see [Parametric Model](parametric-model.md).
Components with several groups of settings show them in tabs or sections.

Selecting **Vehicle** shows the component count, total mass, and center of
gravity.

## View area

The center of the window holds the 3D Viewer and every open table and plot,
each in its own tab. Selecting a table or plot opens its tab; if it is already
open, its tab comes forward. The current tab shows a close button. **View → 3D
Viewer** closes the 3D Viewer and opens it again.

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
or click **More…** to pick any color by hue and saturation. **Default** or
**Reset Color** returns to gray. A
mirrored half is drawn in the color of the component it copies. The monochrome
button of the 3D Viewer draws every part in one color.

## Analyses

The **Analysis** group of the toolbar adds analyses, which appear under
**Analyses** in the Project Explorer; **Run Analysis** runs the current one.
Their tables and plots open as tabs of the view area. See
[Analyses](../analyses/index.md).

## Settings and shortcuts

**Edit → Settings** holds the general, appearance, and unit settings and the
pages that plugins add. **Appearance** sets the **Color Theme** (**Light**,
**Light Gray**, **Dark Gray**, or **Dark**) and the **Font Size** (**Small**,
**Default**, or **Large**). The theme can also be changed from **View → Theme**
and takes effect at once; a new font size takes effect when Studio restarts.

| Shortcut | Action |
|---|---|
| Ctrl+Shift+P or F1 | Command Palette |
| Ctrl+T | Task Manager |
| Ctrl+P | Plugin Manager |
| Ctrl+Z / Ctrl+Shift+Z | Undo / Redo |
| F | Fit model in view |
