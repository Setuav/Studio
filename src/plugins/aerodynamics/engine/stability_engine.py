"""Linear stability derivatives, neutral point and static margin of the aircraft."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import numpy as np

from .base import AeroAnalysisError, ReferenceValues
from .stability_models import StabilityDerivatives
from .wing_body import WingBodySolver


class StabilityAnalysisEngine:
    """Computes longitudinal and lateral-directional stability derivatives and the neutral point."""

    def compute_stability(
        self,
        ref: ReferenceValues,
        *,
        pitch: WingBodySolver,
        lateral: Any,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> StabilityDerivatives:
        """Compute the 6-DoF linear stability derivatives at the solvers' operating point.

        Args:
            ref: ReferenceValues for aerodynamic normalization (s_ref, b_ref, c_ref, x_cg).
            pitch: The solver of the longitudinal derivatives.
            lateral: The AeroSandbox solver of the lateral-directional derivatives.
        """
        check_cancelled()
        result = pitch.run_with_stability_derivatives()
        check_cancelled()
        sideways = lateral.run_with_stability_derivatives(alpha=False, q=False)
        check_cancelled()
        for key in ("CYb", "Clb", "Cnb", "Clp", "Cnp", "Clr", "Cnr"):
            result[key] = float(np.ravel(sideways[key])[0])
        for key, value in result.items():
            if not math.isfinite(value):
                raise AeroAnalysisError(f"The stability run returned a non-finite '{key}'.")
        if abs(result["CLa"]) <= 1e-4:
            raise AeroAnalysisError("The lift does not change with the angle of attack.")

        per_degree = math.pi / 180.0
        x_cg = float(ref.x_cg)
        margin = -result["Cma"] / result["CLa"]
        return StabilityDerivatives(
            c_L_alpha_rad=result["CLa"],
            c_L_alpha_deg=result["CLa"] * per_degree,
            c_m_alpha_rad=result["Cma"],
            c_m_alpha_deg=result["Cma"] * per_degree,
            c_L_q=result["CLq"],
            c_m_q=result["Cmq"],
            c_Y_beta_rad=result["CYb"],
            c_Y_beta_deg=result["CYb"] * per_degree,
            c_l_beta_rad=result["Clb"],
            c_l_beta_deg=result["Clb"] * per_degree,
            c_n_beta_rad=result["Cnb"],
            c_n_beta_deg=result["Cnb"] * per_degree,
            c_l_p=result["Clp"],
            c_n_p=result["Cnp"],
            c_l_r=result["Clr"],
            c_n_r=result["Cnr"],
            x_cg=x_cg,
            x_np=x_cg + margin * float(ref.c_ref),
            static_margin=margin * 100.0,
            is_pitch_stable=(result["Cma"] < 0 and margin > 0.0),
            is_pitch_damped=(result["Cmq"] < 0),
            is_roll_stable=(result["Clb"] < 0),
            is_roll_damped=(result["Clp"] < 0),
            is_yaw_stable=(result["Cnb"] > 0),
            is_yaw_damped=(result["Cnr"] < 0),
        )
