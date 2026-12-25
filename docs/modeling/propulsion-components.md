# Propulsion Components

A **Propulsor** is a motor with its propeller; a **Battery** is a pack of cells.
Motors and propellers come from the [Component Database](#component-database).
The analyses of the powertrain are described in
[Propulsion Analyses](../analyses/propulsion.md).

## Propulsor

Click **Add Propulsor** in the toolbar. A new propulsor has no motor and no
propeller; you pick both from the catalogs.

In the Project Explorer the propulsor has two nodes below it, **Motor** and
**Propeller**. Each opens its own page in the Properties panel.

The 3D Viewer draws the propulsor at its position, which is the center of the
propeller. Its axis is the propulsor's local x axis, with the motor behind the
propeller along +x:

- the **propeller**, once picked: a ring with its diameter, and blades shaped from
  its diameter, pitch and blade count. The catalog has no blade shapes, so the
  chord and the airfoil are those of a typical propeller. The blades of a pusher
  are reversed.
- the **motor**, once its [geometry](#motor-geometry) is set.

The colors of the motor (**Body Color**, **Top Color**) and of the propeller
(**Color**) are in the **Appearance** section of their own pages. The propulsor's
own color applies to the ring only.

### Assembly

Select the propulsor itself to see its **Assembly** section.

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Mass [Motor + Propeller] | g | 0 | Sum of the motor **Mass** and the propeller **Mass** (doubled when mirrored; see [Mirroring](placement.md#mirroring)). Read-only. This is the component mass used in [Mass and Balance](mass-balance.md). |
| Motor | — | Not selected | Model name of the picked motor. Read-only. |
| Propeller | — | Not selected | Catalog entry of the picked propeller. Read-only. |
| Thrust Direction | — | -X (Forward) | Direction of the thrust: along ±X, ±Y, or ±Z. Setting it rotates the propulsor. |
| Configuration | — | Puller | **Puller** has the propeller ahead of the motor, **Pusher** behind it. Setting it rotates the propulsor. |
| Rotation | — | CCW | Direction of rotation, seen from the tip of the shaft toward the motor: **CCW** or **CW**. |
| Mirror Spin | — | Counter-Rotating | **Counter-Rotating** or **Co-Rotating** mirrored copy. For a mirrored propulsor only. |
| Show Arrows | — | On | Shows the thrust and rotation arrows in the 3D Viewer. |

Thrust Direction and Rotation do not enter the analyses, which take the thrust of
every propulsor as forward.

### Mounting

On some [anchors](placement.md#anchors) the propulsor is placed by the mounting
face of its motor instead of its origin:

| Anchor | Placement |
|---|---|
| Fuselage Nose, Pod Nose | The mounting face sits on the nose. Choosing the anchor makes the propulsor a forward puller. |
| Fuselage Tail, Pod Tail | The mounting face sits on the tail. Choosing the anchor makes it a forward pusher. |
| Boom Station | The motor stands 5 mm clear of the boom. Choosing the anchor turns the thrust to +Z. |

At either end of a boom (**Boom Fraction** 0 or 1), **End Placement** is
**Over / Under Boom**, or **Boom End (Inline)**, which puts the motor past the end
of the boom by **End Offset** (default 5 mm).

### Motor

Select the **Motor** node, then click **Choose Motor from Catalog…**:

![The motor catalog, with its parts numbered](images/motor-catalog.webp)

1. Search by name, or choose a manufacturer.
2. Pick a motor.
3. Click **Apply**, or double-click the row.

All values come from the catalog entry and are read-only, except **Mass**.

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Manufacturer | — | — | Motor manufacturer. |
| Model | — | — | Motor model name. |
| Velocity Constant (KV) | RPM/V | — | Motor velocity constant in revolutions per minute per volt. |
| Winding Resistance (Rm) | Ω | — | Phase-to-phase winding resistance. |
| No-Load Current (I0) | A | — | No-load current at the catalog's test voltage. |
| Max Current | A | — | Maximum continuous motor current. A point above it is not feasible. |
| Mass | g | — | Motor mass from the catalog. Editable after a motor is picked. |

Some catalog motors have no maximum current (0 A). The analyses stop with an
error for such a motor.

#### Motor geometry

The catalog has no motor dimensions. Pick a **Motor Type** in the **Geometry**
section and enter the dimensions from the motor's datasheet. A type starts with
the dimensions of a common motor of that type, and changing the type starts over.
Picking another motor from the catalog keeps the geometry. With **Not Set**, the
default, no motor is drawn.

- **Closed Can**: a long can on a flat base, such as the SunnySky X2820.
- **Open Bell**: a short bell on a base with four feet, such as the BrotherHobby
  Avenger V3 2812.

| Parameter | Unit | Closed Can | Open Bell | Description |
|---|---|---|---|---|
| Body Diameter | mm | 35 | 33.9 | Outer diameter of the can or bell. |
| Body Length | mm | 40 | 19.5 | Length of the can or bell, without shaft and base. |
| Base Height | mm | — | 6.5 | From the back of the bell to the mounting face. |
| Shaft Diameter | mm | 5 | 5 | Diameter of the shaft. |
| Shaft Length | mm | 18.5 | 16 | From the front of the body to the shaft's tip. |
| Rear Boss Diameter | mm | 11 | — | Bearing boss under the motor base. |
| Rear Boss Height | mm | 2 | — | 0 for no boss. |
| Bolt Spacing A, Bolt Spacing B | mm | 19, 25 | — | Between the two bolts on each diagonal. |
| Bolt Circle | mm | — | 19 | Diameter of the circle through the four bolts. |
| Bolt Diameter | mm | 3 | 3 | Thread of the mounting bolts: 3 for M3. |
| X Mount | — | True | False | The X-shaped adapter plate between the motor and the airframe. |
| X Mount Hole Span | mm | 44 | 44 | Between opposite airframe holes. Shown with **X Mount** on, as are the next three. |
| X Mount Thickness | mm | 3 | 3 | Thickness of the plate. |
| X Mount Arm Width | mm | 7.5 | 7.5 | Width of each arm. |
| X Mount Hole | mm | 3.2 | 3.2 | Diameter of the airframe holes. |

### Propeller

Select the **Propeller** node, then click **Choose Propeller from Catalog…**.
Pick a propeller and click **Apply**, or double-click the row. The
catalog has no propeller masses, so enter **Mass** yourself. The other fields are
read-only.

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Catalog Entry | — | — | PyThrust catalog ID of the propeller's thrust and power data, for example `APC_10x10`. |
| Diameter | mm | — | Propeller diameter from the catalog. |
| Pitch | mm | — | Propeller pitch from the catalog. |
| Blades | — | — | Number of blades from the catalog. |
| Mass | g | — | Propeller mass. Enter it by hand. |

Picking a new motor or propeller replaces all catalog values of that part. You
can undo a pick.

## Battery

Click **Add Battery** in the toolbar. A new battery is a 6S1P LiPo pack of
5000 mAh cells. The cell properties are derived from the chemistry and the cell
capacity, and each can be overridden. The component mass is the **Pack Mass**.

A battery counts as one pack, also on a mirrored component; see
[Mirroring](placement.md#mirroring).

### General

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Name | — | Battery | Name of the component. Editable. |
| Type | — | — | Component type. Read-only. |
| Chemistry | — | LiPo | Cell chemistry: **LiPo** or **Li-Ion**. It selects the discharge curves and the scaling rules. Changing it clears all overrides in **Cell Properties**. |

### Pack Configuration

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Manufacturer | — | empty | Free text. Not used in analyses. |
| Model | — | empty | Free text. Not used in analyses. |
| Series Count (S) | S | 6 | Cells in series. Sets the pack voltage. Whole number, 1 to 32. |
| Parallel Count (P) | P | 1 | Cells in parallel. Sets the pack capacity. Whole number, 1 to 64. |
| Cell Capacity | mAh | 5000 | Rated capacity of one cell. Range 100 to 200000. |

### Cell Properties

Each row has a check box on its label. Unchecked, the field shows the value
derived from the chemistry and is read-only. Check the box to override it; the
override starts from the derived value. Uncheck it to return to the derived
value.

| Parameter | Unit | Default | Description |
|---|---|---|---|
| Charge Voltage | V | 4.20 (LiPo and Li-Ion) | Cell voltage at full charge. Allowed from the cell's nominal voltage to its maximum charge voltage: 3.70 to 4.35 V for LiPo, 3.60 to 4.20 V for Li-Ion. A lower charge voltage starts the discharge further down the same open-circuit voltage curve. |
| Cell Resistance (50% DoD) | Ω | derived | Cell DC resistance at half the usable depth of discharge. Derived as a specific resistance divided by the cell capacity in Ah: 25.0 mΩ·Ah for LiPo, 55.2 mΩ·Ah for Li-Ion. Override range 0.00001 to 10 Ω. |
| Continuous C-Rate | C | 15.0 (LiPo), 10.7 (Li-Ion) | Continuous discharge rate. Override range 0.1 to 500. |
| Pack Mass | g | derived | Pack mass with wiring and packaging. Derived as \(S \cdot P \cdot a \cdot C^{\,b}\), with the cell capacity \(C\) in Ah. LiPo: \(a = 28.76\) g, \(b = 0.859\). Li-Ion: \(a = 16.67\) g, \(b = 1\); this is the cell mass alone, without pack hardware. Override range 1 to 1000000 g. |

### Geometry

The shape is drawn in the 3D Viewer and gives the battery's CG and inertia. It
does not enter the propulsion analyses.

| Parameter | Unit | Description |
|---|---|---|
| Pack Format | — | **Auto (from Chemistry)**, the default: a pouch for LiPo, cylindrical cells for Li-Ion. **Pouch (LiPo)**, **Cylindrical (Li-Ion)**, or **None**, which draws nothing. |

A pouch pack is a block:

| Parameter | Unit | Description |
|---|---|---|
| Length (X), Width (Y), Height (Z) | mm | Derived from the pack mass. Check the box to override one. |
| Corner Radius | mm | Radius of the edges. Default 4. |

A cylindrical pack is a grid of cells, with the cells in series along X and those in
parallel along Y:

| Parameter | Unit | Description |
|---|---|---|
| Cell Size | — | **18650**, **21700**, or **26650**. **Auto (from Capacity)**, the default, takes 18650 up to 3600 mAh, 21700 up to 6000 mAh, and 26650 above. |
| Cell Diameter, Cell Height | mm | Derived from the cell size. Check the box to override one. |
| Cell Spacing | mm | Gap between the cells. Default 1. |
| Length (X), Width (Y), Height (Z) | mm | Size of the pack. Read-only. |

### Pack Performance

These values are read-only and follow from the fields above.

| Parameter | Unit | Description |
|---|---|---|
| Pack Capacity | mAh | Cell Capacity × P. |
| Nominal Voltage | V | Cell nominal voltage × S. The cell nominal voltage is 3.7 V for LiPo and 3.6 V for Li-Ion. |
| Full-Charge Voltage | V | Charge Voltage × S. |
| Cut-Off Voltage | V | Cell cut-off voltage × S. The cell cut-off voltage is 3.0 V for LiPo and 2.5 V for Li-Ion. |
| Internal Resistance (50% DoD) | Ω | Cell Resistance × S / P. |
| Max Continuous Current | A | Continuous C-Rate × cell capacity in Ah × P. |
| Energy | Wh | Open-circuit voltage averaged over the usable discharge × Pack Capacity × S. |

### Chemistry data

Each chemistry has a profile file in the plugin. It holds the open-circuit
voltage and the resistance shape against depth of discharge, and the rules
above for resistance, C-rate, and mass.

- **LiPo**: open-circuit voltage and resistance shape from the SINTEF discharge
  rate test of a Melasta SLPBA842124HV LCO pouch cell (Clark, Guldahl,
  Tolchard, 2025, [doi:10.5281/zenodo.15077312](https://doi.org/10.5281/zenodo.15077312),
  CC BY 4.0). Specific resistance and C-rate come from the same cell. The pack
  mass rule is fitted to 26 Tattu LCO packs of 3.7 Ah to 40 Ah, with an rms
  error of 6 %.
- **Li-Ion**: open-circuit voltage and resistance from the Molicel
  INR-21700-P42A fit in R. A. McDonald's
  [bat-perf](https://github.com/ramcdona/bat-perf). Specific resistance, C-rate,
  and mass come from the same cell and its datasheet (4.2 Ah, 45 A, 70 g).

## Component Database

The motor and propeller catalogs come with the PyThrust package. **Tools →
Electrical Propulsion → Component Database…** opens both for browsing; the
buttons on the **Motor** and **Propeller** pages open one to pick from.

Click a column header to sort. Type in the search box to filter; every word
you type must appear in the manufacturer, name, or ID.

| Catalog | Columns | Filters |
|---|---|---|
| Motors | Manufacturer, Model / Name, KV (RPM/V), Max Current (A), Max Power (W), Mass (g), Rm (Ω) | Search box and a manufacturer list (**All Manufacturers**). The list shows at most 500 matches. |
| Propellers | Manufacturer, Model, Diameter (in), Diameter (mm), Pitch (in), Blades | Search box. |

They contain 7,880 motors from 129 manufacturers and 441 APC propellers. Each propeller entry has a table of
thrust and power coefficients against RPM and advance ratio. There is no
battery catalog; batteries are defined by their chemistry.

To use another dataset, set the `PYTHRUST_DATA_DIR` environment variable to a
folder with `motors` and `propellers` subfolders in the PyThrust format.
