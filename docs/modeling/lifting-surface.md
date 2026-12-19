# Lifting Surface

A lifting surface is a wing, tail, or fin. It is a chain of **sections** that
starts at the **root profile**. Each section has a span, a sweep, a dihedral, a
twist, and a **tip profile** (chord and airfoil). The root profile of a section
is the tip profile of the section before it. Studio builds the profile stations
of the surface from this chain; the planform values and overall angles are
measured from it.

Select the surface to edit it in the **Parameters** tab. The editor starts
with **General** and the **Sections** selector table (**Whole Surface** and
**Section 1**, **Section 2**, …). Selecting **Whole Surface** shows **Planform**,
**Angles**, and **Airfoil Shaping** for the entire surface; selecting a section
shows that section's 3-driver planform (**Span**, **Root Chord**, **Tip Chord**,
**Area**, **Taper Ratio**, **Aspect Ratio**), angles, and airfoils.
The tip cap, root extension, and control surfaces are components of their own
under the surface in the Project Explorer. An edit that would give a section a
span or chord of zero or less is refused, and the status bar says why. Its
airfoils are described in [Airfoils](airfoils.md), and the control surfaces cut
into it in [Control Surface](control-surface.md).

## General

| Parameter | Unit | Description |
|---|---|---|
| Name | — | Name of the component. |
| Type | — | Component type. Read-only. |

Whether the surface has a mirrored half is set under **Symmetry** in the
Transform tab (see [Mirroring](placement.md#mirroring)). A surface mirrored
across XZ has a left and a right half; use **Single** for a fin. A V-tail is a
surface mirrored across XZ with a large dihedral; use the **Ruddervator**
control surface function on it.

## Sections

The **Sections** table lists **Whole Surface** on the first row followed by
**Section 1**, **Section 2**, … from root to tip: **Item**, **Span** (length
along Y, not along the dihedral slope), **Root** (root chord), and **Tip** (tip
chord). The units in the column headers follow the display units. Select
**Whole Surface** to edit whole-surface parameters, or select a section row to
edit that section below the table.

The buttons under the table:

- **Split** divides the selected section into two at half its span. Enabled
  when a section row is selected. Each half gets half the twist. The new
  station between them gets the mean of the two chords and the section's root
  airfoil. A section whose span, twist, area, taper ratio or aspect ratio is a
  formula cannot be split.
- **Add** appends a section at the tip. It continues the tip section's sweep,
  dihedral, twist, and airfoil, with 0.8 × its span and 0.7 × its tip chord.
- **Remove** deletes the selected section. Enabled when a section row is
  selected and more than one section exists. The sections after it move
  inboard. The last section cannot be deleted.

The selected section is highlighted in the 3D Viewer; selecting **Whole
Surface** clears the individual station highlight.

## Selected section

Selecting **Section 1**, **Section 2**, … shows that section's parameters below
the table. Its first table is a 3-driver planform table over six values:
**Span**, **Root Chord**, **Tip Chord**, **Area**, **Taper Ratio**, and
**Aspect Ratio**. Check the box before a value's name to make it a driver;
three independent values drive the section (the dependent triplets
**Root Chord + Tip Chord + Taper Ratio** and **Span + Area + Aspect Ratio**
cannot all be checked at once). The default drivers are **Span**,
**Root Chord**, and **Tip Chord**.

For **Section 1**, **Root Chord** edits the lifting surface's root chord; for
**Section 2** and beyond it edits the shared chord of the previous section's
tip (refused if a formula on the previous section drives that tip chord).

| Parameter | Unit | Description |
|---|---|---|
| Span | mm | Length of the section along Y. |
| Root Chord | mm | Chord of the section's root profile (shared with the previous section's tip for sections after Section 1). |
| Tip Chord | mm | Chord of the section's tip profile. |
| Area | dm² | Area of the section on one side, \(b_s (c_r + c_t)/2\). |
| Taper Ratio | — | Tip chord divided by the section's root chord. |
| Aspect Ratio | — | \(b_s^2\) divided by the section's area. |

A value typed into a driver changes the section's span and chords at once,
keeping the other two drivers. A formula on **Span**, **Root Chord**, or
**Tip Chord** is stored on that value; a formula on **Area**, **Taper Ratio**
or **Aspect Ratio** is stored on the section and updates the section whenever
its value changes. Unchecking a driver removes its formula; a driver change is
stored once three independent values are checked.

The second table holds the section's angles:

| Parameter | Unit | Description |
|---|---|---|
| Sweep | ° | Sweep of the section, measured on the surface's **Sweep Reference** line. Positive moves the tip aft. |
| Dihedral | ° | Dihedral of the section. Positive raises the tip. |
| Twist | ° | Change of incidence from the section's root to its tip, about the surface's **Twist Reference**. Positive raises the leading edge. The twists add up from root to tip. |

The third table holds the airfoils:

| Parameter | Unit | Description |
|---|---|---|
| Root Airfoil | — | Airfoil of the section's root profile. For sections after Section 1, this is shared with the previous section's tip airfoil and editing it updates both. |
| Tip Airfoil | — | Airfoil of the section's tip profile. |

Each airfoil cell shows the airfoil's name. Type a NACA 4- or 5-digit code, such
as `2412` or `NACA 2412`, and press Enter or leave the field to set it, or click
**Load .dat…** to import a coordinate file. A code the generator cannot build
is rejected with an error on the cell, and the project does not change. Each
change is one undo step. Clicking or focusing a cell highlights that station in
the 3D Viewer. See [Airfoils](airfoils.md#choosing-an-airfoil) for the accepted
codes and file formats.

## Planform

Select **Whole Surface** (the default row when opening a lifting surface) to
edit whole-surface planform, angles, and airfoil shaping.

For a surface mirrored across XZ, Position Y in the Transform tab moves both panels away
from the plane of symmetry. The gap between them counts toward the span and the
area (see below).

The **Planform** table shows eight values for the whole surface. Check the box
before a value's name to make it a driver; up to three can be checked. Driver
values are editable; the others are calculated and read-only.

| Parameter | Unit | Description |
|---|---|---|
| Planform Area | dm² | Area \(S\). See below. |
| Span | mm | Span \(b\). Tip to tip for a surface mirrored across XZ. |
| Aspect Ratio | — | \(b^2 / S\). |
| Taper Ratio | — | Tip chord divided by root chord. |
| Root Chord | mm | Chord \(c_r\) of the root profile. |
| Tip Chord | mm | Chord \(c_t\) of the last tip profile. |
| Average Chord | mm | Panel area divided by \(b_p\): \(S_p / b_p\). |
| MAC | mm | Mean aerodynamic chord: the area-weighted mean of the section MACs, each \(\tfrac{2}{3}\left(c_0 + c_1 - \dfrac{c_0 c_1}{c_0 + c_1}\right)\) for a section from chord \(c_0\) to \(c_1\). On a surface mirrored across XZ the centre strip counts with chord \(c_r\). |

The area adds up every section, so a surface with several sections has its
real area, not that of one straight-tapered panel from the root chord to the
tip chord. With \(b_p\) the sum of the section spans, \(S_p\) the sum of the
section areas \((c_0 + c_1)/2 \cdot \text{span}\), and \(y_0\) the Position Y of
the component:

| Surface | Span | Area |
|---|---|---|
| Single | \(b = b_p\) | \(S = S_p\) |
| Mirrored across XZ | \(b = 2(b_p + \lvert y_0 \rvert)\) | \(S = 2 S_p + 2\lvert y_0 \rvert c_r\) |

When Planform Area, Aspect Ratio, Average Chord, or MAC is a driver, the
sections change until the surface itself has that value.

The default drivers are **Span**, **Root Chord**, and **Tip Chord**. When you
type a number into a driver, the sections change at once: the span is spread
over the sections in proportion to their spans, and inner chords keep their
place between the root and tip chords. When you type a formula, Studio stores
it on the planform and changes the sections whenever its value changes.
Unchecking a driver removes its formula. A planform formula may not change a
value that has its own formula in a section; Studio refuses such an edit.

## Angles

The **Angles** section shows the root-to-tip angles of the whole surface.

| Parameter | Unit | Description |
|---|---|---|
| Sweep Angle | ° | Sweep from the root to the tip profile, on the **Sweep Reference** line. |
| Sweep Reference | — | Chord line the sweep is measured on: **Leading Edge (0%)**, **Quarter Chord (25% MAC)**, **Half Chord (50%)**, or **Trailing Edge (100%)**. |
| Dihedral Angle | ° | Dihedral from the root to the tip profile. |
| Twist / Washout | ° | Tip incidence minus root incidence. A negative value is washout. |
| Twist Reference | — | Chord point the profiles twist about: **Leading Edge (0%)**, **Quarter Chord (25% c)**, **Half Chord (50%)**, **Hinge Line (75%)**, or **Trailing Edge (100%)**. |

A value typed into **Sweep Angle** or **Dihedral Angle** changes the slope of
every section by the same amount, so cranks are kept. A value typed into
**Twist / Washout** adds the difference to the sections in proportion to their
spans. A formula is stored and applied whenever its value changes, as for the
planform drivers.

**Sweep Reference** also sets the line each section's **Sweep** is measured on.
Changing it keeps the section sweep values, so the shape of the surface changes.

## Tip Cap and Root Extension

Right-click a lifting surface in the Project Explorer and choose **Add → Tip
Cap** or (when attached to a fuselage, boom, or pod) **Add → Root Extension**.
Each appears under the lifting surface in the tree and opens its own editor. A
surface without a tip cap ends flat at its tip profile; it can have one tip cap
and one root extension.

The tip cap's **General** section holds its **Name**, **Type**, the **Lifting
Surface** it closes, and its **Shape**. The sections below it show the
parameters of that shape.

| Shape | Description |
|---|---|
| Round | A rounded cap beyond the tip profile. The default. |
| Sharp | A beveled cap beyond the tip profile. |
| Raked | A tapered cap with a curved leading edge and a straight trailing edge. |
| Winglet | A winglet curving up from the tip. |

Round and sharp caps (**Cap** section):

| Parameter | Unit | Description |
|---|---|---|
| Length | mm | How far the cap extends beyond the tip profile. Default 20. |
| Sweep Offset | mm | Shift of the cap's outer end along X. Default 0. |

Raked caps (**Cap** section):

| Parameter | Unit | Description |
|---|---|---|
| Length | mm | How far the cap extends beyond the tip profile. Default 30. |
| Chord Ratio | — | Outer flat tip chord as a fraction of the extrapolated tip width (0.0–1.0). Default 0.15. |
| LE Curvature | — | Leading-edge curve fullness (0 = straight chamfer, 0.75 = quarter-ellipse, 1.0 = fuller curve). Default 0.75. |

Switching between Round and Sharp keeps the cap values; any other switch
starts from the new shape's defaults.

Winglets (**Geometry**, **Leading Edge**, **Trailing Edge**, **Orientation**
and **Scaling** sections):

| Parameter | Unit | Description |
|---|---|---|
| Match Tangent | — | **Continuous** continues the wing's leading- and trailing-edge sweep at the winglet root and hides the two root sweeps. **Manual** uses them. |
| Arc Span | mm | Length of the winglet along its curve. Default 130. The rows below show the resulting **Projected Height** (along Z) and **Projected Span** (along Y). |
| Cant Root | ° | Cant angle at the winglet root. 0° continues along the span; 90° is vertical. Default 0. |
| Cant Tip | ° | Cant angle at the winglet tip. Default 80. |
| Blend Radius | mm | Length along the winglet over which the cant changes from Cant Root to Cant Tip; beyond it the cant stays at Cant Tip. With 0 the cant changes evenly over the whole winglet. Default 0. |
| LE Sweep Root, LE Sweep Tip | ° | Leading-edge sweep at the winglet root and tip. Defaults 20 and 48. |
| LE Curvature | mm | Extra X offset of the leading edge at the middle of the winglet, fading to 0 at both ends. Default 0. |
| TE Sweep Root, TE Sweep Tip | ° | Trailing-edge sweep at the winglet root and tip. Defaults 14 and 24. |
| TE Curvature | mm | Extra X offset of the trailing edge at the middle of the winglet, fading to 0 at both ends. Default 0. |
| Toe Root, Toe Tip | ° | Toe angle of the winglet sections at the root and tip. Defaults 0 and −1.5. |
| Root Chord Scale | × | Winglet root chord as a multiple of the wing tip chord. Default 1.0. |
| Tip Chord Scale | × | Winglet tip chord as a multiple of the wing tip chord. Default 0.45. |
| Tip Thickness Scale | × | Airfoil thickness at the winglet tip as a multiple of the wing tip airfoil. Default 0.7. |

Projects saved with a wing **End Caps** setting or a **Winglet** component open
with a Tip Cap in their place; save them to keep the new layout.

**Root Extension** bridges the inboard root of a lifting surface to where it
closes. A surface mirrored across XZ closes on that plane, where it meets its
mirrored half. Any other surface, such as a single vertical fin, closes inside
the fuselage, boom, or pod it is attached to: the extension runs inward along
the surface's span until its whole closing section is inside the body, so it
meets a sloped or curved body without a gap. Such a surface attached to no
body gets no extension. Its **General** section holds **Name**, **Type**,
**Lifting Surface**, and **Shape**:

| Shape | Description |
|---|---|
| Straight | Extrudes the root profile straight inboard to where it closes. |
| Continuous | Linearly continues the inboard section's sweep, dihedral, taper, and twist to where it closes. |
| Blend | Parametric fairing flaring the leading edge, trailing edge, and thickness smoothly into the body with G1 tangent continuity at the wing root. The default. |

Straight (**Root Extension** section):

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Direction | — | Horizontal | For a surface mirrored across XZ: **Horizontal** extrudes flat in the XY plane; **Follow Dihedral** extrudes along the inboard panel's dihedral plane. Any other surface extrudes along its span. |

Continuous has no extra parameters.

Blend (**Root Extension**, **Leading Edge**, **Trailing Edge**, and **Root Profile** sections):

| Section | Parameter | Unit | Default | Description |
|---|---|---|---|---|
| **Root Extension** | Span | mm | 50 | Inboard span, from where the extension closes, over which the blend flares into the body; 0 flares over all of it. Range 0 to 2000. |
| **Leading Edge** | Extension | × | 0.30 | Leading-edge chordwise flare at the body as a fraction of root chord. Range 0 to 3. |
| **Leading Edge** | Takeoff Angle | ° | 80 | Departure angle of the leading-edge blend curve from the body. Range 0 to 90. |
| **Leading Edge** | Fullness | — | 0.72 | Curve fullness of the cubic-Bézier flare (0 = straight, 1 = fullest). Range 0 to 1. |
| **Leading Edge** | Z Offset | mm | 0 | Vertical saddle offset of the leading edge at the body. Range −1000 to 1000. |
| **Trailing Edge** | Extension | × | 0.16 | Trailing-edge chordwise flare at the body as a fraction of root chord. Range 0 to 3. |
| **Trailing Edge** | Takeoff Angle | ° | 82 | Departure angle of the trailing-edge blend curve from the body. Range 0 to 90. |
| **Trailing Edge** | Fullness | — | 0.70 | Curve fullness of the trailing-edge flare. Range 0 to 1. |
| **Trailing Edge** | Z Offset | mm | 0 | Vertical saddle offset of the trailing edge at the body. Range −1000 to 1000. |
| **Root Profile** | Thickness Scale | × | 1.00 | Airfoil thickness multiplier at the body root. Range 0.1 to 4.0. |

## Airfoil Shaping

| Parameter | Unit | Description |
|---|---|---|
| Section Alignment | — | **Planform Parallel** keeps every airfoil parallel to the XZ plane. **Dihedral Normal** rolls each airfoil to stand normal to the surface: by the section's dihedral at the root and tip, and by the mean of the two dihedrals where two sections meet. |
| TE Thickness | fraction of chord | Thickness added at the trailing edge of every airfoil. |
| Thickness Scale | × | Multiplier on the thickness of every airfoil. |
| Camber Scale | × | Multiplier on the camber of every airfoil. |

The last three are described in [Airfoils](airfoils.md#airfoil-shaping).

## Default shape

The **Model** group of the toolbar creates each part with a starting shape.
A new part is selected after it is created. Its name gets a number, such as
**Fuselage 2**, when the name is already taken.

| Property | Value |
|---|---|
| Name | Lifting Surface |
| Attached to | The first fuselage in the project, or Vehicle when there is none |
| Position | 0, 0, 0: the root leading edge is at the origin of the frame it is attached to |
| Mass | 250 g |
| Symmetry | Mirror XZ, or the plane of the component it is attached to when that one is mirrored |
| Sections | One section: span 500 mm, dihedral 0°, twist 0° |
| Chords | Root 220 mm, tip 110 mm |
| Airfoil | NACA 2412 at the root and the tip |
| Sweep | −3.15° on the quarter-chord line, which gives a straight leading edge |
| Sweep Reference, Twist Reference | Quarter chord |
| Section Alignment | Planform Parallel |
| Tip Cap | None (flat tip profile) |
| Planform drivers | Span, Root Chord, Tip Chord |

The resulting planform has a span of 1000 mm, an area of 16.5 dm², an aspect
ratio of 6.06, and a MAC of 171.1 mm. Set Position X in the Transform tab to
move the surface aft along the fuselage.
