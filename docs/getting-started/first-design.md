# First Design

This walk-through builds a small fixed-wing aircraft and analyzes it. Each
step links to the page that describes its values in full.

```mermaid
flowchart LR
    project["Create a project"] --> airframe["Add the airframe"]
    airframe --> propulsion["Add propulsion<br/>and masses"]
    propulsion --> check["Check mass and CG"]
    check --> analyze["Run analyses"]
```

## 1. Create a project

Choose **File → New Project…** and pick where to save the `.suav` file. The
Project Explorer shows an empty **Vehicle**.

## 2. Add the airframe

In the **Model** group of the toolbar:

[![An airframe, with the toolbar buttons of its parts numbered](images/airframe.webp)](images/airframe.webp)

1. Click **Add Fuselage**. It starts with three circular sections.
2. Click **Add Lifting Surface**. The wing attaches to the fuselage with its
   root leading edge at the fuselage origin. Move it aft with **Position X** in
   its **Transform** tab.
3. With the wing selected, click **Add Control Surface** to cut an aileron
   into it.

Every part starts from a default shape. Select it in the Project Explorer or
the 3D Viewer and change it in the Properties panel; see
[Fuselage](../modeling/fuselage.md), [Lifting Surface](../modeling/lifting-surface.md),
and [Control Surface](../modeling/control-surface.md).

!!! tip
    Add a second lifting surface for the tail and rotate it with **Rotation X**
    to build a fin or a V-tail. Positions and rotations are described in
    [Placement and Attachment](../modeling/placement.md).

## 3. Add propulsion and masses

[![The aircraft with its powertrain, with the toolbar buttons of the parts numbered](images/propulsion.webp)](images/propulsion.webp)

1. Click **Add Propulsor**. In its **Transform** tab, attach it to the fuselage
   and set **Anchor** to **Fuselage Nose** or **Fuselage Tail**. Then select the
   **Motor** and the **Propeller** under it and pick each from the catalog. The
   motor is drawn once its **Motor Type** is set.
2. Click **Add Battery**, set its cells, and move it into the fuselage with
   **Position X**.
3. Click **Add Point Mass** for items without geometry, such as the receiver
   or a camera, and place them with their **Transform** tab.

See [Propulsion Components](../modeling/propulsion-components.md) and
[Mass and Balance](../modeling/mass-balance.md).

## 4. Check mass and CG

[![The mass and center of gravity of the aircraft, numbered](images/balance.webp)](images/balance.webp)

1. Select **Vehicle**.
2. The Properties panel shows the total mass and the center of gravity.
3. The CG button shows it in the model.

## 5. Run analyses

Add an analysis from the **Analysis** group of the toolbar, set its parameters,
and click **Run Analysis**; see
[Add and run an analysis](../analyses/index.md#add-and-run-an-analysis).

Save with **File → Save**; see [Project Files](project-files.md).
