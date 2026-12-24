# Placement and Attachment

Every component sits in a frame: the vehicle's, or the frame of the component it is
attached to. This page explains the axes and units, and how parts are placed,
attached, and shown in the Vehicle tree.

## Coordinates and units

All geometry uses one right-handed axis system:

| Axis | Direction |
|---|---|
| +X | Aft, from the nose toward the tail. |
| +Y | Right (starboard), looking forward. A lifting surface is built along +Y. |
| +Z | Up. |

Each component has its own frame. A component that is not attached to another
one is placed in the vehicle frame. The fuselage created by **Add Fuselage** has
its nose at X = 0.

The project stores lengths in millimeters, angles in degrees, and areas in
square decimeters. The Properties panel shows values in the units chosen under
**Edit → Settings → Units**. The default preset, **Metric (SI Standard)**, uses
mm, dm², and degrees.

## Placing and attaching parts

Select a component and open its **Transform** tab.

| Section | Parameter | Unit | Description |
|---|---|---|---|
| Reference Frame | Attached to | — | **Vehicle**, or the component whose frame this component is placed in. |
| Reference Frame | Anchor | — | The place on that component the position is measured from. See [Anchors](#anchors). |
| Reference Frame | Symmetry | — | See [Mirroring](#mirroring). |
| Transform | Position X, Y, Z | mm | Origin of the component in the frame it is attached to, up to 100 m along each axis. With an anchor the row is **Offset**, measured from the anchor. |
| Transform | Rotation X | ° | Roll, about the X axis. |
| Transform | Rotation Y | ° | Pitch, about the Y axis. A positive value raises the nose or the leading edge. |
| Transform | Rotation Z | ° | Yaw, about the Z axis. |
| Appearance | Color | — | Color of the component in the 3D Viewer. **Default** restores the color of its type. |

The rotations are applied in the order yaw, pitch, roll: \(R = R_z R_y R_x\).
Use Rotation Y to set the incidence of a wing. Rotation X = 90° turns the +Y
span of a lifting surface to +Z, for example for a vertical fin.

The origin of each component is:

- **Fuselage**: the point its section positions are measured from.
- **Lifting surface**: the leading edge of the root profile.
- **Propulsor**: the center of the propeller.
- **Control surface**: placed by its lifting surface, which cannot be changed.

### Attachment

A component that is attached to another one moves and rotates with it. A
typical aircraft attaches its parts to the fuselage:

```mermaid
flowchart TD
    vehicle["Vehicle frame"] --> fuselage["Fuselage"]
    fuselage --> wing["Main Wing"]
    fuselage --> tail["V-Tail"]
    fuselage --> propulsor["Propulsor"]
    wing --> aileron["Aileron<br/>(control surface)"]
    vehicle --> battery["Battery"]
```

To change the attachment, pick another entry in **Attached to**. The component
keeps its place in the 3D Viewer; Studio recalculates its Position and Rotation
in the new frame. Components attach to fuselages, lifting surfaces, booms, and
pods. The list leaves out the component itself and the components attached to
it. A fuselage is always attached to **Vehicle**.

When the root of a lifting surface does not reach the body it is attached to,
add a [root extension](lifting-surface.md#tip-cap-and-root-extension).

### Anchors

With **Anchor** at **Origin (none)**, the position is measured from the origin of
the component it is attached to. Any other anchor is a place on that component
and follows it when its shape changes.

| Attached to | Anchor | Fields |
|---|---|---|
| Lifting surface | Wing Surface | **Span Mode**: **Fraction** or **Length**; **Span Fraction** or **Span Position** from the root; **Chord Anchor**: **Leading Edge**, **Chord Fraction**, or **Trailing Edge**; **Chord Fraction**; **Vertical Side**: **Upper**, **Mid**, or **Lower** |
| Fuselage | Fuselage Nose, Fuselage Tail | — |
| Pod | Pod Nose, Pod Tail | — |
| Pod | Pod Station | **Pod Fraction**: 0 at the nose, 1 at the tail |
| Boom | Boom Station | **Boom Fraction**: 0 at the front end, 1 at the aft end |
| Boom or pod mirrored across XZ | Between Booms, Between Pods | For lifting surfaces only; see below |

**Upper** and **Lower** put the origin of the component half its height above or
below the skin, so that it touches the lifting surface.

**Between Booms** and **Between Pods** place a lifting surface on the center plane
between the two copies, for example a tail on twin booms:

| Field | Description |
|---|---|
| Boom Fraction, Pod Fraction | Station along the boom or pod. |
| Span Fit | **Auto** fits the span to the distance between the two copies. **Manual** keeps the span of the surface. |
| Overhang | With **Auto**, how far the surface goes past the copies. |
| Chord Align | The part of the chord at the station: **Leading Edge**, **Mid Chord**, or **Trailing Edge**. |

A propulsor has further rules on anchors; see
[Mounting](propulsion-components.md#mounting).

### Mirroring

A lifting surface, boom, pod, or propulsor can stand for a mirrored pair. Set
**Symmetry** in its **Transform** tab:

| Symmetry | Mirrored copy |
|---|---|
| Single | None. |
| Mirror XZ (left and right) | Reflected across the vehicle's XZ plane: Y becomes −Y. |
| Mirror XY (top and bottom) | Reflected across the vehicle's XY plane: Z becomes −Z. |
| Mirror YZ (front and back) | Reflected across the vehicle's YZ plane: X becomes −X. |

The plane always passes through the vehicle origin, whatever the component is
attached to. Everything attached to a mirrored component is mirrored across
the same plane: a boom on a mirrored wing, a pod or propulsor on that boom, and
the control surfaces of the wing. Their **Symmetry** shows that plane and is
read-only; its tooltip names the component that sets it. A chain of attached
components mirrors across one plane, so Studio refuses a plane that differs
from one set further down the chain.

Batteries and point masses have no mirrored copy. On a mirrored component their
mass counts once, centered on the mirror plane, and the analyses use one battery
pack. For a pack in each of two mirrored pods, add two batteries attached to the
vehicle.

### Vehicle tree

In the Project Explorer, components are listed directly under **Vehicle**,
whatever they are attached to. Control surfaces, tip caps, and root extensions are
listed under their lifting surface and are deleted with it. Other components
attached to a deleted component are attached to the vehicle where they are.
