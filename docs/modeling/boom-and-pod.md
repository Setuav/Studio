# Boom and Pod

A **boom** is a tube or a tapered beam, for example one that carries a tail. A
**pod** is a lofted body of one segment, for example a nacelle. Their numeric
fields accept formulas; see [Parametric Model](../user-guide/parametric-model.md).

## Boom

Select the boom to edit it in the **Parameters** tab.

### General

| Parameter | Unit | Description |
|---|---|---|
| Name | — | Name of the component. |
| Type | — | Component type. Read-only. |
| Construction | — | **Tube** has the same cross-section along its length. **Lofted** tapers linearly from root to tip. |

### Dimensions

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Length | mm | 500 | Length of the boom along its X axis. Range 1 to 20000. |
| Forward Extension | mm | 0 | Part of **Length** in front (−X) of the boom's origin. Range 0 to 20000. |
| Aft Length | mm | 500 | Length behind the origin: Length minus Forward Extension. Read-only. |

### Cross-Section

In **Tube** construction:

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Profile | — | Round | **Round** or **Square**. |
| Diameter, or Width of a square tube | mm | 12 | Outer size. Range 1 to 5000. |
| Inner Diameter, or Inner Width | mm | 10 | Size of the hollow, smaller than the outer size. 0 for a solid rod. |

In **Lofted** construction:

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Root Diameter | mm | 16 | Width at the forward end. Range 1 to 5000. |
| Tip Diameter | mm | 12 | Width at the aft end. Range 1 to 5000. |
| Height / Width Ratio | × | 1.00 | Height of the elliptical cross-section divided by its width. Range 0.2 to 5.0. |

### Default shape

| Property | Value |
|---|---|
| Name | Boom |
| Attached to | The first lifting surface (**Wing Surface** anchor at 35 % span, 50 % chord, lower side), else the tail of the first fuselage, else Vehicle |
| Symmetry | Mirrored with the wing it is attached to; Single on a fuselage tail; Mirror XZ when attached to nothing |
| Mass | 80 g |
| Construction | Tube, Round, 12 mm outer and 10 mm inner diameter, 500 mm length |

## Pod

A pod is built from sections like one segment of a fuselage, with the same
[profiles](fuselage.md#section-profiles) and [ends](fuselage.md#ends).

Select the pod to edit it in the **Parameters** tab.

### General and Body

| Section | Parameter | Description |
|---|---|---|
| **General** | Name, Type | Name of the component and read-only component type. |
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
| Attached to | The first lifting surface (**Wing Surface** anchor at 35 % span, leading edge, lower side), else the aft end of the first boom, else Vehicle |
| Symmetry | Mirrored with the wing it is attached to; otherwise Single |
| Mass | 90 g |
| Loft | Smooth |
| Sections | Four circles at X = 0, 55, 205, and 280 mm, with diameters 24, 56, 56, and 16 mm |
