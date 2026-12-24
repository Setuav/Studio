"""Data model of the linear stability derivatives."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class StabilityDerivatives:
    """6-DoF linear stability derivatives, neutral point and static margin."""

    # Longitudinal derivatives
    c_L_alpha_rad: float = 0.0  # ∂CL/∂α per radian
    c_L_alpha_deg: float = 0.0  # ∂CL/∂α per degree
    c_m_alpha_rad: float = 0.0  # ∂Cm/∂α per radian (pitch stiffness)
    c_m_alpha_deg: float = 0.0  # ∂Cm/∂α per degree
    c_L_q: float = 0.0  # ∂CL/∂q̂ (pitch rate lift derivative)
    c_m_q: float = 0.0  # ∂Cm/∂q̂ (pitch damping derivative)

    # Lateral-Directional derivatives
    c_Y_beta_rad: float = 0.0  # ∂CY/∂β per radian
    c_Y_beta_deg: float = 0.0  # ∂CY/∂β per degree
    c_l_beta_rad: float = 0.0  # ∂Cl/∂β per radian (dihedral roll stability)
    c_l_beta_deg: float = 0.0  # ∂Cl/∂β per degree
    c_n_beta_rad: float = 0.0  # ∂Cn/∂β per radian (weathercock yaw stability)
    c_n_beta_deg: float = 0.0  # ∂Cn/∂β per degree
    c_l_p: float = 0.0  # ∂Cl/∂p̂ (roll damping)
    c_n_p: float = 0.0  # ∂Cn/∂p̂ (roll-yaw cross coupling)
    c_l_r: float = 0.0  # ∂Cl/∂r̂ (yaw-roll cross coupling)
    c_n_r: float = 0.0  # ∂Cn/∂r̂ (yaw damping)

    # Longitudinal balance and static stability
    x_cg: float = 0.0  # m center of gravity X position
    x_np: float = 0.0  # m aerodynamic neutral point X position
    static_margin: float = 0.0  # % MAC static margin ((x_np - x_cg)/c_ref * 100)
    is_pitch_stable: bool = True  # True if Cm_alpha < 0 and static margin > 0
    is_pitch_damped: bool = True  # True if Cm_q < 0 (pitch damping)

    # Lateral-directional balance
    is_roll_stable: bool = True  # True if Cl_beta < 0 (dihedral effect)
    is_roll_damped: bool = True  # True if Cl_p < 0 (roll damping)
    is_yaw_stable: bool = True  # True if Cn_beta > 0 (weathercock directional stability)
    is_yaw_damped: bool = True  # True if Cn_r < 0 (yaw damping)

    rate_derivative_convention: str = "normalized_body_rates"

    def to_dict(self) -> dict[str, Any]:
        return {
            "c_L_alpha_rad": self.c_L_alpha_rad,
            "c_L_alpha_deg": self.c_L_alpha_deg,
            "c_m_alpha_rad": self.c_m_alpha_rad,
            "c_m_alpha_deg": self.c_m_alpha_deg,
            "c_L_q": self.c_L_q,
            "c_m_q": self.c_m_q,
            "c_Y_beta_rad": self.c_Y_beta_rad,
            "c_Y_beta_deg": self.c_Y_beta_deg,
            "c_l_beta_rad": self.c_l_beta_rad,
            "c_l_beta_deg": self.c_l_beta_deg,
            "c_n_beta_rad": self.c_n_beta_rad,
            "c_n_beta_deg": self.c_n_beta_deg,
            "c_l_p": self.c_l_p,
            "c_n_p": self.c_n_p,
            "c_l_r": self.c_l_r,
            "c_n_r": self.c_n_r,
            "x_cg": self.x_cg,
            "x_np": self.x_np,
            "static_margin": self.static_margin,
            "is_pitch_stable": self.is_pitch_stable,
            "is_pitch_damped": self.is_pitch_damped,
            "is_roll_stable": self.is_roll_stable,
            "is_roll_damped": self.is_roll_damped,
            "is_yaw_stable": self.is_yaw_stable,
            "is_yaw_damped": self.is_yaw_damped,
            "rate_derivative_convention": self.rate_derivative_convention,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StabilityDerivatives:
        return cls(
            c_L_alpha_rad=float(data["c_L_alpha_rad"]),
            c_L_alpha_deg=float(data["c_L_alpha_deg"]),
            c_m_alpha_rad=float(data["c_m_alpha_rad"]),
            c_m_alpha_deg=float(data["c_m_alpha_deg"]),
            c_L_q=float(data["c_L_q"]),
            c_m_q=float(data["c_m_q"]),
            c_Y_beta_rad=float(data["c_Y_beta_rad"]),
            c_Y_beta_deg=float(data["c_Y_beta_deg"]),
            c_l_beta_rad=float(data["c_l_beta_rad"]),
            c_l_beta_deg=float(data["c_l_beta_deg"]),
            c_n_beta_rad=float(data["c_n_beta_rad"]),
            c_n_beta_deg=float(data["c_n_beta_deg"]),
            c_l_p=float(data["c_l_p"]),
            c_n_p=float(data["c_n_p"]),
            c_l_r=float(data["c_l_r"]),
            c_n_r=float(data["c_n_r"]),
            x_cg=float(data["x_cg"]),
            x_np=float(data["x_np"]),
            static_margin=float(data["static_margin"]),
            is_pitch_stable=bool(data["is_pitch_stable"]),
            is_pitch_damped=bool(data["is_pitch_damped"]),
            is_roll_stable=bool(data["is_roll_stable"]),
            is_roll_damped=bool(data["is_roll_damped"]),
            is_yaw_stable=bool(data["is_yaw_stable"]),
            is_yaw_damped=bool(data["is_yaw_damped"]),
            rate_derivative_convention=str(data["rate_derivative_convention"]),
        )
