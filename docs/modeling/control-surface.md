# Control Surface

A control surface is a movable part of a lifting surface: an aileron, flap,
elevator, rudder, elevon, or ruddervator. It is cut from its lifting surface
between two spanwise positions and hinged at a chordwise line. On a mirrored
surface it is built on both sides.

Select the control surface in the Project Explorer to edit it:

![The Parameters tab of a control surface, with four values numbered](images/control-surface.webp){ width="547" }

1. **Function** — with **Symmetry Mode** at **Auto**, also sets how the
   [mirrored side](#mirrored-side) deflects.
2. **Sizing Driver Mode** — which values you edit. The dimmed ones are calculated.
3. **Hinge Mode** — how the hinge line runs along the span.
4. **Deflection Angle** — turns the surface about its hinge.

## General

| Parameter | Unit | Description |
|---|---|---|
| Name | — | Name of the component. |
| Type | — | Component type. Read-only. |
| Lifting Surface | — | The lifting surface the control surface belongs to. Read-only. |
| Function | — | **Aileron**, **Flap**, **Elevator**, **Rudder**, **Elevon**, or **Ruddervator**. |

## Control Surface section

Span positions are measured along Y from the root profile of the lifting
surface. The semi-span \(s\) is the Y distance from the root profile to the tip
profile of one side. Fractions of the span are "eta" values: \(\eta = y / s\).

<figure>
--8<-- "docs/modeling/images/control-surface.svg"
</figure>

| Parameter | Unit | Description |
|---|---|---|
| Sizing Driver Mode | — | Which values you edit and which ones are kept when the lifting surface changes. See below. |
| Area | dm² | Area of the control surface on one side, behind the hinge line the 3D model cuts, integrated along the span. |
| Area Ratio | % | Area as a share of one side of the lifting surface, the sum of its section trapezoids. Read-only. |
| Span Start | mm | Inboard end, from the root profile. |
| Span End | mm | Outboard end, from the root profile. |
| Span Length | mm | Span End minus Span Start. Read-only. |
| Eta Start | — | Span Start as a fraction of \(s\). |
| Eta End | — | Span End as a fraction of \(s\). |
| Chord Fraction | c | Depth of the control surface as a fraction of the lifting surface's chord; see **Hinge Mode**. |
| Control Chord | mm | Depth of the control surface, from the hinge to the trailing edge. When calculated, the mean over the span. |
| Hinge Mode | — | How the hinge line runs along the span: **Constant %c**, **Constant Chord**, or **Fixed Sweep**. See below. |
| Hinge Sweep | ° | Sweep of the hinge line, from −85° to 85°. Editable in **Fixed Sweep** mode; calculated otherwise. 0° gives a hinge parallel to the Y axis. |
| Deflection Angle | ° | Deflection, from −90° to 90°. Positive moves the trailing edge down (−Z) on an unrotated surface. |
| Symmetry Mode | — | How the mirrored side deflects: **Auto**, **Antisymmetric**, **Symmetric**, or **None**. See [Mirrored side](#mirrored-side). |

The editable values depend on **Sizing Driver Mode**:

| Sizing Driver Mode | Editable values | Kept when the lifting surface changes |
|---|---|---|
| Ratio | Eta Start, Eta End, Chord Fraction | Eta values and chord fraction. |
| Dimension | Span Start, Span End, Control Chord | Span positions and chord in mm. |
| Area + Chord | Area, Span Start, Chord Fraction | The editable values. Span End follows. An Area the surface has no room for is refused. |
| Area + Span | Area, Span Start, Span End | The editable values. Chord Fraction follows, between 0.02 and 0.95; an Area outside that is refused. |

Changing the mode drops the formulas of the values it no longer edits. The control
surface must end beyond its start, within the half span of the lifting surface.

| Hinge Mode | Hinge line |
|---|---|
| Constant %c | Keeps the same fraction of the local chord: **Chord Fraction**, or **Control Chord** divided by the root chord. |
| Constant Chord | Keeps the same depth ahead of the local trailing edge: **Control Chord**, or **Chord Fraction** of the root chord. |
| Fixed Sweep | A straight line at **Hinge Sweep**. It has that depth at the root of the lifting surface. |

In all modes the hinge stays between 5 % and 95 % of the local chord.

## Mirrored side

**Symmetry Mode** sets how the mirrored side deflects, in the 3D Viewer and in
the [aerodynamic model](../analyses/aerodynamics.md#geometry-conversion):

| Symmetry Mode | Mirrored side |
|---|---|
| Auto | Opposite for ailerons and elevons, the same for the others. |
| Antisymmetric | Opposite. |
| Symmetric | The same. |
| None | No control surface. |

## Default shape

The **Model** group of the toolbar creates each part with a starting shape.
A new part is selected after it is created. Its name gets a number, such as
**Fuselage 2**, when the name is already taken.

The button is enabled when a lifting surface is selected.

| Property | Value |
|---|---|
| Name | Control Surface |
| Lifting Surface | The selected lifting surface |
| Mass | 25 g |
| Function | Aileron |
| Sizing Driver Mode | Ratio |
| Eta Start, Eta End | 0.40, 0.85 |
| Chord Fraction | 0.25 |
| Hinge Mode | Constant %c |
| Deflection Angle | 0° |
| Symmetry Mode | Auto |

**Add → Control Surface** in a lifting surface's right-click menu creates such
an aileron, named **Control Surface**, **Control Surface 2**, and so on.
