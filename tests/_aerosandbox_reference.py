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
    main_tip = (0.3209766178455207, 0.7511904761904761, 0.05180294866574713)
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

    winglet_stations = (
        ((0.347716157739, 0.780321414829, 0.054939086630), 0.155719873899, 3.636659606868),
        ((0.385816067869, 0.794262661508, 0.062302215250), 0.119705624360, 3.998949242069),
        ((0.425580519171, 0.802682312329, 0.069711431198), 0.082096204198, 4.270880761401),
        ((0.465876803839, 0.809412128396, 0.075919627104), 0.045000000000, 4.500000000000),
    )
    for xyz_le, chord, twist in winglet_stations:
        main_xsecs.append(
            asb.WingXSec(
                xyz_le=list(xyz_le),
                chord=chord,
                twist=twist,
                airfoil=clark_y,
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

    fuselage_sections = (
        ((0.000000000, 0.0, -0.007000000), 0.020000000, 0.020000000, 3.080000000000),
        ((0.007000000, 0.0, -0.005000000), 0.040000000, 0.036000000, 4.370370370370),
        ((0.021068569, 0.0, -0.000995858), 0.065007400, 0.059356242, 4.287226001512),
        ((0.040000000, 0.0, 0.003000000), 0.080000000, 0.077000000, 4.204081632653),
        ((0.050000000, 0.0, 0.004000000), 0.087000000, 0.084000000, 3.965986394558),
        ((0.084266805, 0.0, 0.007420244), 0.102954548, 0.101896249, 4.222662618767),
        ((0.120000000, 0.0, 0.011000000), 0.110000000, 0.113000000, 4.479338842975),
        ((0.154905912, 0.0, 0.013437727), 0.114594292, 0.119420101, 4.232487577190),
        ((0.190000000, 0.0, 0.015000000), 0.118000000, 0.123000000, 3.985636311405),
        ((0.218313486, 0.0, 0.015890884), 0.119970545, 0.124464784, 4.050443915567),
        ((0.246651506, 0.0, 0.016544170), 0.121263650, 0.125035290, 4.115251519729),
        ((0.275000000, 0.0, 0.017000000), 0.122000000, 0.125000000, 4.180059123891),
        ((0.303343011, 0.0, 0.017314187), 0.122227186, 0.124572149, 4.324483860372),
        ((0.331681865, 0.0, 0.017603647), 0.121675505, 0.123636569, 4.468908596853),
        ((0.360000000, 0.0, 0.018000000), 0.120000000, 0.122000000, 4.613333333333),
        ((0.386705172, 0.0, 0.018559412), 0.117256593, 0.119687656, 4.441726354454),
        ((0.413367736, 0.0, 0.019251637), 0.113758151, 0.116664302, 4.270119375574),
        ((0.440000000, 0.0, 0.020000000), 0.110000000, 0.113000000, 4.098512396694),
        ((0.466667633, 0.0, 0.020735725), 0.106544229, 0.108831133, 3.917408264463),
        ((0.493332286, 0.0, 0.021414408), 0.103273177, 0.104404270, 3.736304132231),
        ((0.520000000, 0.0, 0.022000000), 0.100000000, 0.100000000, 3.555200000000),
        ((0.555998270, 0.0, 0.022610815), 0.095427321, 0.094548518, 3.340160000000),
        ((0.592006481, 0.0, 0.023100898), 0.090616158, 0.089531072, 3.125120000000),
        ((0.628015126, 0.0, 0.023585370), 0.085589728, 0.084739089, 2.910080000000),
        ((0.664016077, 0.0, 0.024180203), 0.080376619, 0.079965818, 2.695040000000),
        ((0.700000000, 0.0, 0.025000000), 0.075000000, 0.075000000, 2.480000000000),
        ((0.732521551, 0.0, 0.026006892), 0.070074174, 0.070262387, 2.384793388430),
        ((0.765025211, 0.0, 0.027222168), 0.065084686, 0.065299800, 2.289586776860),
        ((0.797515981, 0.0, 0.028576302), 0.060052914, 0.060187408, 2.194380165289),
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
