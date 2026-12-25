"""Independent native AeroSandbox models used by aerodynamic validation tests.

This module deliberately does not import or call the Setuav aerodynamic engine.
Its geometry is an explicit AeroSandbox representation of the fixed-wing test
aircraft, so it can expose regressions in Setuav's project-to-AeroSandbox adapter.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import cast

import aerosandbox as asb
import numpy as np


def build_fixed_wing_reference(
    clark_y_coordinates: Sequence[Sequence[float]],
) -> asb.Airplane:
    """Build the fixed-wing fixture directly with native AeroSandbox objects."""
    # The project schema treats coordinate profiles as normalized airfoil
    # shapes, regardless of the source DAT file's exact x-origin/chord.
    source_coordinates = [(float(point[0]), float(point[1])) for point in clark_y_coordinates]
    min_x = min(point[0] for point in source_coordinates)
    max_x = max(point[0] for point in source_coordinates)
    source_chord = max(max_x - min_x, 1e-12)
    normalized_coordinates = [
        ((x - min_x) / source_chord, y / source_chord) for x, y in source_coordinates
    ]
    leading_edge_index = min(
        range(len(normalized_coordinates)),
        key=lambda index: normalized_coordinates[index][0],
    )
    normalized_coordinates[leading_edge_index] = (
        0.0,
        normalized_coordinates[leading_edge_index][1],
    )

    clark_y = asb.Airfoil(name="Clark-Y", coordinates=np.array(normalized_coordinates))
    naca0012 = asb.Airfoil("naca0012")

    main_root = (0.280, 0.075, 0.040)
    # The tip is twisted 3 degrees about its quarter chord.
    main_tip = (0.32103829, 0.75119048, 0.05415807)
    main_etas = (0.0, 0.08, 0.425, 0.45, 0.95, 1.0)

    main_xsecs: list[asb.WingXSec] = []
    for eta in main_etas:
        controls: list[asb.ControlSurface] = []
        if eta == 0.08:
            controls.append(
                asb.ControlSurface(
                    name="flap",
                    symmetric=True,
                    deflection=0.0,
                    hinge_point=0.68,
                )
            )
        if eta == 0.45:
            controls.append(
                asb.ControlSurface(
                    name="Aileron",
                    symmetric=True,
                    deflection=0.0,
                    hinge_point=0.732,
                )
            )

        main_xsecs.append(
            asb.WingXSec(
                xyz_le=[
                    start + eta * (end - start)
                    for start, end in zip(main_root, main_tip, strict=True)
                ],
                chord=0.240 + eta * (0.180 - 0.240),
                twist=3.0 * eta,
                airfoil=clark_y,
                control_surfaces=controls,
            )
        )

    base_main_wing = asb.Wing(
        name="Main Wing Base",
        symmetric=True,
        xsecs=list(main_xsecs),
    )

    # Measured on the winglet the 3D model draws: leading edge, chord, twist about the
    # span there, and height against the airfoil's.
    winglet_stations = (
        ((0.347826110, 0.780163460, 0.057693910), 0.155696, 3.492049, 0.6604),
        ((0.385958580, 0.793915810, 0.065042610), 0.119652, 3.455939, 0.4667),
        ((0.425700000, 0.802335850, 0.072358620), 0.082061, 3.504182, 0.3218),
        ((0.465952020, 0.809183270, 0.078459620), 0.045000, 3.719861, 0.2000),
    )
    for xyz_le, chord, twist, height in winglet_stations:
        main_xsecs.append(
            asb.WingXSec(
                xyz_le=list(xyz_le),
                chord=chord,
                twist=twist,
                airfoil=asb.Airfoil(
                    name="Clark-Y", coordinates=np.array(normalized_coordinates) * [1.0, height]
                ),
            )
        )

    main_wing = asb.Wing(
        name="Main Wing",
        symmetric=True,
        xsecs=main_xsecs,
    )

    vtail_root = (0.645, 0.038, 0.058)
    vtail_tip = (0.7039964122553721, 0.1915802670214772, 0.186869146057733)
    vtail_etas = (0.0, 0.1107, 0.8855, 1.0)

    vtail_xsecs: list[asb.WingXSec] = []
    for eta in vtail_etas:
        controls = []
        if eta == 0.1107:
            controls.append(
                asb.ControlSurface(
                    name="Ruddervator",
                    symmetric=True,
                    deflection=0.0,
                    hinge_point=0.697,
                )
            )

        vtail_xsecs.append(
            asb.WingXSec(
                xyz_le=[
                    start + eta * (end - start)
                    for start, end in zip(vtail_root, vtail_tip, strict=True)
                ],
                chord=0.16382052424974758 + eta * (0.09829231454984856 - 0.16382052424974758),
                twist=0.0,
                airfoil=naca0012,
                control_surfaces=controls,
            )
        )

    vtail = asb.Wing(
        name="V-Tail",
        symmetric=True,
        xsecs=vtail_xsecs,
    )

    # Between the fixture's own sections, as measured on the solid setuav-cad builds from it.
    fuselage_sections = (
        ((0.000000000, 0.0, -0.007000000), 0.020000000, 0.020000000, 3.080000000000),
        ((0.007000000, 0.0, -0.005000000), 0.040000000, 0.036000000, 4.370370370370),
        ((0.021913980, 0.0, -0.000170000), 0.062174000, 0.058937000, 4.287226001512),
        ((0.040000000, 0.0, 0.003000000), 0.080000000, 0.077000000, 4.204081632653),
        ((0.050000000, 0.0, 0.004000000), 0.087000000, 0.084000000, 3.965986394558),
        ((0.084421572, 0.0, 0.007746000), 0.101347000, 0.101380000, 4.222662618767),
        ((0.120000000, 0.0, 0.011000000), 0.110000000, 0.113000000, 4.479338842975),
        ((0.154903257, 0.0, 0.013324000), 0.114852000, 0.119395000, 4.232487577190),
        ((0.190000000, 0.0, 0.015000000), 0.118000000, 0.123000000, 3.985636311405),
        ((0.218311826, 0.0, 0.015936000), 0.119917000, 0.124570000, 4.050443915567),
        ((0.246651161, 0.0, 0.016535000), 0.121272000, 0.125047000, 4.115251519729),
        ((0.275000000, 0.0, 0.017000000), 0.122000000, 0.125000000, 4.180059123891),
        ((0.303341498, 0.0, 0.017363000), 0.122091000, 0.124526000, 4.324483860372),
        ((0.331680051, 0.0, 0.017632000), 0.121536000, 0.123618000, 4.468908596853),
        ((0.360000000, 0.0, 0.018000000), 0.120000000, 0.122000000, 4.613333333333),
        ((0.386712947, 0.0, 0.018525000), 0.117499000, 0.119697000, 4.441726354454),
        ((0.413374563, 0.0, 0.019223000), 0.113981000, 0.116643000, 4.270119375574),
        ((0.440000000, 0.0, 0.020000000), 0.110000000, 0.113000000, 4.098512396694),
        ((0.466668100, 0.0, 0.020723000), 0.106353000, 0.108989000, 3.917408264463),
        ((0.493334842, 0.0, 0.021389000), 0.103053000, 0.104619000, 3.736304132231),
        ((0.520000000, 0.0, 0.022000000), 0.100000000, 0.100000000, 3.555200000000),
        ((0.555986603, 0.0, 0.022752000), 0.095653000, 0.094106000, 3.340160000000),
        ((0.591982578, 0.0, 0.023422000), 0.090974000, 0.088672000, 3.125120000000),
        ((0.627985549, 0.0, 0.024009000), 0.085964000, 0.083698000, 2.910080000000),
        ((0.663993096, 0.0, 0.024515000), 0.080623000, 0.079189000, 2.695040000000),
        ((0.700000000, 0.0, 0.025000000), 0.075000000, 0.075000000, 2.480000000000),
        ((0.732543947, 0.0, 0.025741000), 0.069924000, 0.070786000, 2.384793388430),
        ((0.765062309, 0.0, 0.026822000), 0.064898000, 0.066047000, 2.289586776860),
        ((0.797549506, 0.0, 0.028242000), 0.059923000, 0.060784000, 2.194380165289),
        ((0.830000000, 0.0, 0.030000000), 0.055000000, 0.055000000, 2.099173553719),
    )
    fuselage = asb.Fuselage(
        name="Fuselage",
        xsecs=[
            asb.FuselageXSec(
                xyz_c=xyz_c,
                width=width,
                height=height,
                shape=shape,
                xyz_normal=[1.0, 0.0, 0.0],
            )
            for xyz_c, width, height, shape in fuselage_sections
        ],
    )

    return asb.Airplane(
        name="Fixed-Wing Native Reference",
        wings=[main_wing, vtail],
        fuselages=[fuselage],
        # The base main wing (excluding winglets) is the reference surface:
        # planform area, tip-to-tip span and mean aerodynamic chord.
        s_ref=cast(float, base_main_wing.area()),
        b_ref=cast(float, base_main_wing.span(include_centerline_distance=True)),
        c_ref=base_main_wing.mean_aerodynamic_chord(),
        # Moment reference at the fixture's mass-balance CG. The aircraft is
        # symmetric, so the CG lies on the centre plane.
        xyz_ref=[0.395319, 0.0, 0.02688],
    )
