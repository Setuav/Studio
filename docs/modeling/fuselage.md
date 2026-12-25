# Fuselage

A fuselage is a loft through cross-sections. The sections are grouped in
**segments**; each segment is lofted on its own, from its first section to its
last. A segment needs at least two sections. Most numeric fields accept a
formula; see [Parametric Model](../user-guide/parametric-model.md).

<figure>
--8<-- "docs/modeling/images/fuselage.svg"
</figure>

Select the fuselage to edit it in the **Parameters** tab.

## General

| Parameter | Unit | Description |
|---|---|---|
| Name | — | Name of the component. |
| Type | — | Component type. Read-only. |

## Segments

The **Segments** table has one row per segment.

| Column | Description |
|---|---|
| Tag | Name of the segment. Double-click to edit. |
| Sections | Number of sections in the segment. Read-only. |
| Method | **Smooth** lofts a smooth surface through the sections. **Ruled** joins neighbouring sections with straight lines. |

Between its sections a smooth surface can swell a little past them, so the
fuselage can be slightly wider or higher than its widest section.

The buttons under the table add a segment after the selected one, duplicate,
move up, move down, and delete the selected segment. **Scale fuselage…**, also in
the fuselage's right-click menu as **Scale…**, scales the length, width, height,
and corner radii of the whole fuselage. A new
segment has two circular sections of 100 mm diameter at X = 0 and X = 100 mm.
The last segment cannot be deleted.

## Sections

Select a segment to list its sections. The **Sections** table shows each
section's number, **Profile** type, **X** position, **Width** (along Y) and
**Height** (along Z). A circle's
width and height are its diameter, a trapezoid's width is its wider edge and a
polygon's are those of its vertices; a point shows **—**. A pod's **Sections**
table has the same columns.

The buttons under the table add a section after the selected one, duplicate,
move up, move down, and delete the selected section.
A new section is a 100 mm circle. It is placed halfway between its neighbours,
or 100 mm behind the last section, or 100 mm in front of the first section. A
segment keeps at least two sections. The selected section is highlighted in
the 3D Viewer.

The **Section Transform** section below the table places the selected section in the
fuselage frame. The profile lies in the section's YZ plane.

| Parameter | Unit | Description |
|---|---|---|
| Position X | mm | Station of the section along the fuselage. |
| Position Y, Z | mm | Center of the profile. Use Z to raise or lower the section. |
| Rotation X, Y, Z | ° | Rotation of the section plane about its center. |

## Section profiles

**Section Properties** sets the profile of the selected section. Pick the shape
in **Profile**. Changing the shape resets the section to that shape's default
size.

<figure>
--8<-- "docs/modeling/images/profiles.svg"
</figure>

| Profile | Parameter | Unit | Description |
|---|---|---|---|
| Point | — | — | Zero-area point station for pointed nose or tail closures. |
| Circle | Diameter | mm | Diameter of the circle. Default 100. |
| Ellipse | Width | mm | Width along Y. Default 100. |
| Ellipse | Height | mm | Height along Z. Default 100. |
| Super Ellipse | Width, Height | mm | Outer size along Y and Z. Default 100 × 100. |
| Super Ellipse | Exponent | — | \(n\) in \(\lvert y/a \rvert^n + \lvert z/b \rvert^n = 1\): 1 is a diamond, 2 an ellipse, more a rounded rectangle. Range 0.1 to 50. Default 2. |
| Super Ellipse | Top Exponent, Bottom Exponent | — | Exponent of the upper (+Z) or lower (−Z) half. Empty follows **Exponent**. |
| Rectangle | Width, Height | mm | Outer size. Default 100 × 100. |
| Rectangle | Corner Radius | mm | Radius of the four corners. Default 0. |
| Trapezoid | Top Width | mm | Width of the upper (+Z) edge. Default 80. |
| Trapezoid | Bottom Width | mm | Width of the lower (−Z) edge. Default 100. |
| Trapezoid | Height | mm | Height along Z. Default 100. |
| Trapezoid | Corner Radius | mm | Radius of the four corners. Default 0. |
| Triangle | Base Width | mm | Width of the base. Default 100. |
| Triangle | Height | mm | Height along Z. Default 100. |
| Triangle | Orientation | — | **Up** puts the apex at the top, **Down** at the bottom. |
| Triangle | Corner Radius | mm | Radius of the three corners. Default 0. |
| Polygon | Sides | — | Number of sides of the regular polygon, 3 to 12. Default 6. |
| Polygon | Orientation | — | **Vertex Up** puts a corner at the top, **Flat Up** an edge. Default Flat Up. |
| Polygon | Diameter | mm | Diameter of the circle through the corners of the regular polygon with this width. Default 100. |
| Polygon | Edge Length | mm | Edge length of the regular polygon with this width. |
| Polygon | Width, Height | mm | Outer size along Y and Z. Default 100 × 86.6. |
| Polygon | Corner Radius | mm | Radius of every corner. Default 0. |

A polygon profile is a regular polygon centred on its outer size. Typing a
**Diameter** or **Edge Length** makes it regular and sets **Width** and
**Height**; Diameter and Edge Length take a number only. Typing **Width** or **Height**
stretches the polygon along that axis, and both take formulas. Changing
**Sides** or **Orientation** keeps the diameter and the stretch. Studio builds
the corner points from these values. Projects saved with polygons given by
their corner points open with a regular polygon of the same number of corners
(3 to 12) and the same outer size; save them to keep it.

Dimensions must not be negative. Each corner radius is limited so that it fits
on the edges next to it.

### Ends

The first and last sections of a segment have more fields:

| Parameter | Unit | Shown for | Description |
|---|---|---|---|
| Edge Fillet | mm | A flat end | Radius that rounds the edge of the end, up to what fits in the section. |
| Start Condition, End Condition | — | A **Point** section in a **Smooth** segment | **Sharp** ends in a pointed tip, **Dome** in a rounded one. Default Sharp. |
| Tangent Weight | — | **Dome** | Fullness of the dome, 0.05 to 10. Default 1. |

## Default shape

The **Model** group of the toolbar creates each part with a starting shape.
A new part is selected after it is created. Its name gets a number, such as
**Fuselage 2**, when the name is already taken.

| Property | Value |
|---|---|
| Name | Fuselage |
| Attached to | Vehicle |
| Mass | 350 g |
| Segments | One segment, tag `main`, method Smooth |
| Sections | Three circles at X = 0, 140, and 600 mm, with diameters 25, 120, and 35 mm |
