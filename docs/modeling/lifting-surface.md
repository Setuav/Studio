# Lifting Surface

A lifting surface is a wing, tail, or fin. It is a chain of **sections** that
starts at the **root profile**. Each section has a span, a sweep, a dihedral, a
twist, and a **tip profile** (chord and airfoil). The root profile of a section
is the tip profile of the section before it. Studio builds the profile stations
of the surface from this chain; the planform values and overall angles are
measured from it.

Select the surface to edit it in the **Parameters** tab. The editor has the
sections **General**, **Planform**, **Angles**, **Sections**, the selected
section (**Section 1**, **Section 2**, …), and **Airfoil Shaping**. The tip cap and the control surfaces are
components of their own under the surface in the Project Explorer. An
edit that would give a section a span or chord of zero or less is refused, and
the status bar says why. Its airfoils are described in [Airfoils](airfoils.md),
and the control surfaces cut into it in [Control Surface](control-surface.md).

## General

| Parameter | Unit | Description |
|---|---|---|
| Name | — | Name of the component. |
| Type | — | Component type. Read-only. |

## Sections

The **Sections** table lists the sections from root to tip: **#**, **Span**
(length along Y, not along the dihedral slope) and **Chord** (the chord of the
section's tip profile). The units in the column headers follow the display
units. Select a row to edit that section below the table.

The buttons under the table:

- **Split** divides the selected section into two at half its span. Each half
  gets half the twist. The new station between them gets the mean of the two
  chords and the section's root airfoil. A section whose span, twist, area,
  taper ratio or aspect ratio is a formula cannot be split.
- **Add** appends a section at the tip. It continues the tip section's sweep,
  dihedral, twist, and airfoil, with 0.8 × its span and 0.7 × its tip chord.
- **Remove** deletes the selected section. The sections after it move inboard.
  The last section cannot be deleted.

The root chord of each section is the tip chord of the section before it. The
root chord of section 1 is **Root Chord** in the [Planform](#planform) table.

The selected section is highlighted in the 3D Viewer.

## Selected section

The section below the table is titled with the selected section's number. Its
first table is the section's own planform, laid out as the wing's
[Planform](#planform) table. The root chord is fixed by the section before, so
two values set the section: check the box before a value's name to make it a
driver. **Tip Chord** and **Taper Ratio** both set the tip chord and cannot
both be drivers. The default drivers are **Span** and **Tip Chord**.

| Parameter | Unit | Description |
|---|---|---|
| Span | mm | Length of the section along Y. |
| Tip Chord | mm | Chord of the section's tip profile. |
| Area | dm² | Area of the section on one side, \(b_s (c_r + c_t)/2\). |
| Taper Ratio | — | Tip chord divided by the section's root chord. |
| Aspect Ratio | — | \(b_s^2\) divided by the section's area. |

A value typed into a driver changes the section's span or tip chord at once,
keeping the other driver. A formula on **Span** or **Tip Chord** is stored on
that value; a formula on **Area**, **Taper Ratio** or **Aspect Ratio** is stored
on the section and changes its span or tip chord whenever its value changes.
Unchecking a driver removes its formula; a driver change is stored once two
values are checked.

The second table holds the section's angles:

| Parameter | Unit | Description |
|---|---|---|
| Sweep | ° | Sweep of the section, measured on the line at **Sweep Location**. Positive moves the tip aft. |
| Dihedral | ° | Dihedral of the section. Positive raises the tip. |
| Twist | ° | Change of incidence from the section's root to its tip. Positive raises the leading edge. The twists add up from root to tip. |

The third table holds the airfoils:

| Parameter | Unit | Description |
|---|---|---|
| Root Airfoil | — | Airfoil of the wing's root profile. Shown for section 1 only; the root airfoil of every other section is the tip airfoil of the section before it. |
| Tip Airfoil | — | Airfoil of the section's tip profile. |

Each airfoil cell shows the airfoil's name. Type a NACA 4- or 5-digit code, such
as `2412` or `NACA 2412`, and press Enter or leave the field to set it, or click
**Load .dat…** to import a coordinate file. A code the generator cannot build
is rejected with an error on the cell, and the project does not change. Each
change is one undo step. Clicking or focusing a cell highlights that station in
the 3D Viewer. See [Airfoils](airfoils.md#choosing-an-airfoil) for the accepted
codes and file formats.

## Planform

**Symmetry / Mirror** leads the section. **Single (No Mirror)** builds one
panel along +Y; **Bilateral (Mirror XZ)** adds the mirror image on the −Y side.
Use **Single (No Mirror)** for a fin. A V-tail is a mirrored surface with a
large dihedral; use the **Ruddervator** control surface function on it.

For a mirrored surface, Position Y in the Transform tab moves both panels away
from the plane of symmetry. The gap between them counts toward the span and the
area (see below).

The **Planform** table shows eight values for the whole surface. Check the box
before a value's name to make it a driver; up to three can be checked. Driver
values are editable; the others are calculated and read-only.

| Parameter | Unit | Description |
|---|---|---|
| Planform Area | dm² | Area \(S\). See below. |
| Span | mm | Span \(b\). Tip to tip for a mirrored surface. |
| Aspect Ratio | — | \(b^2 / S\). |
| Taper Ratio | — | Tip chord divided by root chord. |
| Root Chord | mm | Chord \(c_r\) of the root profile. |
| Tip Chord | mm | Chord \(c_t\) of the last tip profile. |
| Average Chord | mm | Panel area divided by \(b_p\): \(S_p / b_p\). |
| MAC | mm | Mean aerodynamic chord: the area-weighted mean of the section MACs, each \(\tfrac{2}{3}\left(c_0 + c_1 - \dfrac{c_0 c_1}{c_0 + c_1}\right)\) for a section from chord \(c_0\) to \(c_1\). On a mirrored surface the centre strip counts with chord \(c_r\). |

The area adds up every section, so a surface with several sections has its
real area, not that of one straight-tapered panel from the root chord to the
tip chord. With \(b_p\) the sum of the section spans, \(S_p\) the sum of the
section areas \((c_0 + c_1)/2 \cdot \text{span}\), and \(y_0\) the Position Y of
the component:

| Surface | Span | Area |
|---|---|---|
| Single | \(b = b_p\) | \(S = S_p\) |
| Mirrored | \(b = 2(b_p + \lvert y_0 \rvert)\) | \(S = 2 S_p + 2\lvert y_0 \rvert c_r\) |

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
| Sweep Angle | ° | Sweep from the root to the tip profile, on the **Sweep Location** line. |
| Sweep Location | — | Chord line the sweep is measured on: **Leading Edge (0%)**, **Quarter Chord (25% MAC)**, **Half Chord (50%)**, or **Trailing Edge (100%)**. |
| Dihedral Angle | ° | Dihedral from the root to the tip profile. |
| Twist / Washout | ° | Tip incidence minus root incidence. A negative value is washout. |
| Twist Axis Location | — | Chord point the profiles twist about: **Leading Edge (0%)**, **Quarter Chord (25% c)**, **Half Chord (50%)**, **Hinge Line (75%)**, or **Trailing Edge (100%)**. |

A value typed into **Sweep Angle** or **Dihedral Angle** changes the slope of
every section by the same amount, so cranks are kept. A value typed into
**Twist / Washout** adds the difference to the sections in proportion to their
spans. A formula is stored and applied whenever its value changes, as for the
planform drivers.

**Sweep Location** also sets the line each section's **Sweep** is measured on.
Changing it keeps the section sweep values, so the shape of the surface changes.

## Tip Cap and Root Extension

Right-click a lifting surface in the Project Explorer to add a **Tip Cap** or
(when attached to a fuselage or body) a **Root Extension** subpart. Each
appears under the lifting surface in the tree and opens its own editor. A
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

**Root Extension** bridges the inboard root of a lifting surface into the
parent body or across the centerline with three **Shape** modes: **Straight**
(extrudes the root profile inboard), **Continuous** (continues the inboard
section's taper and sweep), and **Blend** (flares the leading edge, trailing
edge, and thickness into the fuselage).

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
| Symmetry / Mirror | Bilateral (Mirror XZ) |
| Sections | One section: span 500 mm, dihedral 0°, twist 0° |
| Chords | Root 220 mm, tip 110 mm |
| Airfoil | NACA 2412 at the root and the tip |
| Sweep | −3.15° on the quarter-chord line, which gives a straight leading edge |
| Sweep Location, Twist Axis Location | Quarter chord |
| Section Alignment | Planform Parallel |
| Tip Cap | None (flat tip profile) |
| Planform drivers | Span, Root Chord, Tip Chord |

The resulting planform has a span of 1000 mm, an area of 16.5 dm², an aspect
ratio of 6.06, and a MAC of 171.1 mm. Set Position X in the Transform tab to
move the surface aft along the fuselage.
