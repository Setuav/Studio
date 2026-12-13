# Boom and Pod

A **boom** is a slender structural tube or tapered beam, typically carrying a
tail assembly or nacelles. A **pod** is a single-segment lofted body for
nacelles, payloads, or twin-boom fuselages. Both accept formulas in their
numeric fields (see [Parametric Model](../user-guide/parametric-model.md)) and
are included in aerodynamic drag buildup analyses alongside fuselages.

## Boom

Select the boom to edit it in the **Parameters** tab.

### General

| Parameter | Unit | Description |
|---|---|---|
| Name | — | Name of the component. |
| Type | — | Component type. Read-only. |
| Symmetry | — | **Follow Parent** mirrors the boom when attached to a mirrored component; **Bilateral** always builds a mirrored pair; **Single** builds one boom. |
| Construction | — | **Tube** builds a constant cross-section along the length; **Lofted** tapers linearly from root to tip. |

### Dimensions

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Length | mm | 500 | Total length of the boom along its local X axis. Range 1 to 20000. |
| Forward Extension | mm | 0 | Portion of **Length** extending forward (−X) of the boom origin. Range 0 to 20000. |
| Aft Length | mm | 500 | Remaining length extending aft (+X), `Length − Forward Extension`. Read-only. |

### Cross-Section

In **Tube** construction:

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Profile | — | Round | **Round** (circular) or **Square**. |
| Diameter / Width | mm | 12 | Outer diameter for **Round**, or outer width for **Square**. Range 1 to 5000. |

In **Lofted** construction:

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Root Diameter | mm | 16 | Width at the forward end. Range 1 to 5000. |
| Tip Diameter | mm | 12 | Width at the aft end. Range 1 to 5000. |
| Height / Width Ratio | × | 1.00 | Vertical-to-horizontal elliptical ratio (1.0 is circular). Range 0.2 to 5.0. |

### Default shape

| Property | Value |
|---|---|
| Name | Boom |
| Attached to | Anchored to the first lifting surface (at 35% span, 50% chord, lower surface), or the tail of the first fuselage, or Vehicle |
| Symmetry | Follow Parent (Bilateral when attached to a mirrored wing; Single on a fuselage tail) |
| Mass | 80 g |
| Construction | Tube, Round, 12 mm diameter, 500 mm length |

## Pod

A pod is a single-segment lofted body built from cross-sections using the same
profile shapes, transform controls, **Edge Fillet**, and **End Condition**
(**Free (Sharp)** / **Point Tangent (Dome)**) as a
[Fuselage](fuselage.md#section-profiles).

Select the pod to edit it in the **Parameters** tab.

### General and Body

| Section | Parameter | Description |
|---|---|---|
| **General** | Name, Type | Name of the component and read-only component type. |
| **Body** | Symmetry | **Follow Parent**, **Bilateral**, or **Single**. |
| **Body** | Loft | **Smooth** or **Ruled** loft between sections. |

### Sections

The **Sections** table lists each section's number, **Profile**, **X**
position, **Width**, and **Height**, with buttons to add, duplicate, reorder,
and delete sections (a pod keeps at least two sections). Selecting a row
highlights that station in the 3D Viewer and opens its **Section Transform**
and **Section Properties** below the table.

### Default shape

| Property | Value |
|---|---|
| Name | Pod |
| Attached to | Anchored to the first lifting surface (35% span, leading edge, lower surface), or the aft end of the first boom, or Vehicle |
| Symmetry | Follow Parent (Bilateral on a mirrored wing; Single when unattached) |
| Mass | 90 g |
| Loft | Smooth |
| Sections | Four circles at X = 0, 55, 205, and 280 mm, with diameters 24, 56, 56, and 16 mm |
