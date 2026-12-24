"""AeroSandbox lifting-surface and control-surface conversion."""

from __future__ import annotations

import math
from copy import deepcopy
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from plugins.geometry.engine.control_surface_geometry import hinge_fraction_at, span_follows_ratio
from setuav_studio.model.mirror import PLANES
from setuav_studio.utilities.mass_balance import resolve_mirror_plane
from setuav_studio.utilities.transform import (
    Point3D,
    Rotation3D,
    euler_to_matrix,
    get_local_transform,
    resolve_world_transform,
)

from .aerosandbox_module import asb, np
from .base import AeroAnalysisError, ControlSurfaceType, FlightCondition

if TYPE_CHECKING:
    from plugins.geometry.engine.lifting_surface_root_fairing import RootExtensionReach

# A mirrored surface that AeroSandbox cannot mirror becomes two wings named with
# these suffixes.
SPLIT_RIGHT_SUFFIX = "_Right"
SPLIT_LEFT_SUFFIX = "_Left"


def split_surface_names(airplane: Any) -> list[str]:
    """Names of the mirrored surfaces that became two AeroSandbox wings."""
    return [
        str(wing.name).removesuffix(SPLIT_RIGHT_SUFFIX)
        for wing in airplane.wings
        if str(wing.name).endswith(SPLIT_RIGHT_SUFFIX)
    ]


def metric_frame(position_mm: Point3D, rotation_deg: Rotation3D) -> tuple[Any, Any]:
    """Convert a core transform (mm, roll/pitch/yaw degrees) to a metre position and 3x3 matrix."""
    return np.array(position_mm) / 1000.0, np.array(euler_to_matrix(*rotation_deg))


class AeroSandboxGeometryMixin:
    """Translate Setuav lifting surfaces into AeroSandbox geometry."""

    if TYPE_CHECKING:

        def _resolve_airfoil(self, spec: object, shaping: Any = None) -> Any: ...

    @staticmethod
    def _component_label(component: dict[str, Any]) -> str:
        """Return a component's display label: its name, or its id when it has no name."""
        if "name" in component:
            return str(component["name"])
        if "id" in component:
            return str(component["id"])
        raise AeroAnalysisError(
            f"Component of type {component.get('type')!r} has neither a name nor an id"
        )

    @staticmethod
    def _attach_frame(
        comp: dict[str, Any],
        comp_by_id: dict[str, dict[str, Any]],
    ) -> tuple[Any, Any]:
        """Return the world frame of the component ``comp`` attaches to (or the vehicle's)."""
        target_id = comp.get("attach_to")
        if not target_id:
            return np.zeros(3), np.eye(3)
        return metric_frame(*resolve_world_transform(str(target_id), comp_by_id))

    @staticmethod
    def _lifting_surface_geometry(
        comp: dict[str, Any],
    ) -> tuple[dict[str, Any], list[Any] | None]:
        parameters = comp.get("parameters")
        params = parameters if isinstance(parameters, dict) else {}
        geometry_value = params.get("geometry")
        geometry = geometry_value if isinstance(geometry_value, dict) else {}
        profiles = geometry.get("profiles")
        if not isinstance(profiles, list) or len(profiles) < 2:
            return geometry, None
        return geometry, profiles

    def _lifting_surface_frames(
        self,
        comp: dict[str, Any],
        comp_by_id: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        target_pos, target_rot = self._attach_frame(comp, comp_by_id)
        local_pos, local_rot = metric_frame(*get_local_transform(comp))
        right_pos = target_pos + target_rot @ local_pos
        right_rot = target_rot @ local_rot
        mirror = np.diag([1.0, -1.0, 1.0])
        plane = resolve_mirror_plane(comp, comp_by_id)
        if plane is not None:
            reflection = np.diag([-1.0 if axis == PLANES[plane] else 1.0 for axis in range(3)])
            left_pos = reflection @ right_pos
            left_rot = reflection @ right_rot
        else:
            left_pos = target_pos + target_rot @ (mirror @ local_pos)
            left_rot = target_rot @ mirror @ local_rot
        return {
            "right_pos": right_pos,
            "right_rot": right_rot,
            "left_pos": left_pos,
            "left_rot": left_rot,
        }

    def _lifting_surface_stations(
        self,
        profiles: list[Any],
        geometry: dict[str, Any],
        frames: dict[str, Any],
    ) -> list[dict[str, Any]]:
        stations: list[dict[str, Any]] = []
        for profile in profiles:
            if isinstance(profile, dict):
                stations.append(self._lifting_surface_station(profile, geometry, frames))
        return stations

    def _lifting_surface_station(
        self,
        profile: dict[str, Any],
        geometry: dict[str, Any],
        frames: dict[str, Any],
    ) -> dict[str, Any]:
        position = profile.get("position")
        profile_position = position if isinstance(position, dict) else {}
        rotation = profile.get("rotation")
        profile_rotation = rotation if isinstance(rotation, dict) else {}
        raw_xyz = np.array(
            [
                float(profile_position.get("x", 0.0)) / 1000.0,
                float(profile_position.get("y", 0.0)) / 1000.0,
                float(profile_position.get("z", 0.0)) / 1000.0,
            ]
        )
        profile_pitch = float(profile_rotation.get("y", 0.0))
        attach_pitch = np.degrees(np.arcsin(-np.clip(frames["right_rot"][2, 0], -1.0, 1.0)))
        return {
            "local_y": float(profile_position.get("y", 0.0)),
            "xyz_le": frames["right_rot"] @ raw_xyz + frames["right_pos"],
            "xyz_le_left": frames["left_rot"] @ raw_xyz + frames["left_pos"],
            "chord": max(float(profile.get("chord", 100.0)) / 1000.0, 1e-4),
            "twist": profile_pitch + attach_pitch,
            "airfoil": self._resolve_airfoil(
                profile.get("airfoil"), shaping=geometry.get("airfoil_shaping")
            ),
        }

    @staticmethod
    def _assign_span_coordinates(
        stations: list[dict[str, Any]],
        *,
        tip_station_index: int | None = None,
    ) -> float:
        tip_idx = len(stations) - 1 if tip_station_index is None else tip_station_index
        y_start = stations[0]["local_y"]
        y_delta = stations[tip_idx]["local_y"] - y_start
        if abs(y_delta) > 1e-9:
            params: list[float] = [
                abs(station["local_y"] - y_start) for station in stations[: tip_idx + 1]
            ]
        else:
            params = [0.0]
            for idx in range(1, tip_idx + 1):
                step_mm = (
                    float(np.linalg.norm(stations[idx]["xyz_le"] - stations[idx - 1]["xyz_le"]))
                    * 1000.0
                )
                params.append(params[-1] + step_mm)

        # Extend span coordinate monotonically along any winglet using 3D arc length
        # so canted or 90-deg vertical winglets never collapse onto a single eta.
        for idx in range(tip_idx + 1, len(stations)):
            step_mm = (
                float(np.linalg.norm(stations[idx]["xyz_le"] - stations[idx - 1]["xyz_le"]))
                * 1000.0
            )
            params.append(params[-1] + step_mm)

        total_param = params[-1]
        if total_param > 1e-9:
            for station, param in zip(stations, params, strict=True):
                station["eta"] = float(np.clip(param / total_param, 0.0, 1.0))
            return max(total_param / 1000.0, 1e-4)

        total_span = max(
            float(np.linalg.norm(stations[-1]["xyz_le"] - stations[0]["xyz_le"])),
            1e-4,
        )
        for index, station in enumerate(stations):
            station["eta"] = float(index / max(len(stations) - 1, 1))
        return total_span

    @staticmethod
    def _wing_span_m(
        stations: list[dict[str, Any]],
        root_station_index: int,
        tip_station_index: int | None = None,
    ) -> float:
        tip_idx = len(stations) - 1 if tip_station_index is None else tip_station_index
        root = stations[root_station_index]
        tip = stations[tip_idx]
        y_delta = tip["local_y"] - root["local_y"]
        if abs(y_delta) > 1e-9:
            return max(abs(y_delta) / 1000.0, 1e-4)
        return max(float(np.linalg.norm(tip["xyz_le"] - root["xyz_le"])), 1e-4)

    def _collect_control_surfaces(
        self,
        comp: dict[str, Any],
        comp_by_id: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        return self._child_control_surfaces(str(comp["id"]), comp_by_id)

    @staticmethod
    def _child_control_surfaces(
        component_id: str, comp_by_id: dict[str, dict[str, Any]]
    ) -> list[dict[str, Any]]:
        controls: list[dict[str, Any]] = []
        for other in comp_by_id.values():
            if (
                not isinstance(other, dict)
                or other.get("type") != "org.setuav.core:control-surface"
            ):
                continue
            if str(other.get("attach_to")) != component_id:
                continue
            parameters = other.get("parameters")
            geometry = parameters.get("geometry", {}) if isinstance(parameters, dict) else {}
            control = deepcopy(geometry)
            if "id" in other:
                control["id"] = other["id"]
            if "name" in other:
                control["name"] = other["name"]
            controls.append(control)
        return controls

    def _parse_control_surfaces(
        self,
        controls: list[dict[str, Any]],
        condition: FlightCondition | None,
        total_span: float,
        profiles: list[dict[str, Any]],
        *,
        root_eta: float = 0.0,
        tip_eta: float = 1.0,
    ) -> list[dict[str, Any]]:
        return [
            self._parse_control_surface(
                control,
                condition,
                total_span,
                profiles,
                root_eta=root_eta,
                tip_eta=tip_eta,
            )
            for control in controls
        ]

    def _parse_control_surface(
        self,
        control: dict[str, Any],
        condition: FlightCondition | None,
        total_span: float,
        profiles: list[dict[str, Any]],
        *,
        root_eta: float = 0.0,
        tip_eta: float = 1.0,
    ) -> dict[str, Any]:
        control_type = ControlSurfaceType.from_str(control.get("type")) or ControlSurfaceType.FLAP
        control_id = str(control["id"])
        control_name = self._component_label(control)
        inputs = self._control_inputs(condition, control_name, control_id, control_type)
        symmetry_mode = str(control.get("symmetry_mode") or "auto").lower()
        delta_right, delta_left = self._surface_deflections(
            control_type,
            float(control.get("deflection", 0.0)),
            inputs,
            symmetry_mode,
        )
        wing_eta_start, wing_eta_end = self._control_span_range(control, total_span)
        eta_scale = max(tip_eta - root_eta, 0.0)
        eta_start = root_eta + eta_scale * wing_eta_start
        eta_end = root_eta + eta_scale * wing_eta_end
        return {
            "id": control_id,
            "name": control_name,
            "type": control_type.value,
            "symmetry_mode": symmetry_mode,
            "eta_start": eta_start,
            "eta_end": eta_end,
            "root_eta": root_eta,
            "tip_eta": tip_eta,
            # The control's own sizing on its lifting surface gives the hinge line.
            "geometry": control,
            "profiles": profiles,
            "semi_span": total_span * 1000.0,
            "delta_r": delta_right,
            "delta_l": delta_left,
            "include_left": symmetry_mode != "none",
        }

    @staticmethod
    def _control_inputs(
        condition: FlightCondition | None,
        control_name: str,
        control_id: str,
        control_type: ControlSurfaceType,
    ) -> dict[str, float]:
        inputs = {"elevator": 0.0, "rudder": 0.0, "aileron": 0.0, "direct": 0.0}
        if not condition or not condition.control_deflections:
            return inputs
        direct_names = (control_name.lower(), control_type.value, control_id.lower())
        for key, value in condition.control_deflections.items():
            normalized = key.strip().lower()
            if normalized in ("elevator", "rudder", "aileron"):
                inputs[normalized] = float(value)
            elif normalized in direct_names:
                inputs["direct"] = float(value)
        return inputs

    @classmethod
    def _surface_deflections(
        cls,
        control_type: ControlSurfaceType,
        base_deflection: float,
        inputs: dict[str, float],
        symmetry_mode: str,
    ) -> tuple[float, float]:
        direct = base_deflection + inputs["direct"]
        differential = control_type in (ControlSurfaceType.AILERON, ControlSurfaceType.ELEVON)
        right = direct
        left = cls._mirrored_control_command(direct, differential, symmetry_mode)
        if control_type == ControlSurfaceType.ELEVATOR:
            right += inputs["elevator"]
            left += cls._mirrored_control_command(inputs["elevator"], False, symmetry_mode)
        elif control_type == ControlSurfaceType.RUDDER:
            right += inputs["rudder"]
            left += cls._mirrored_control_command(inputs["rudder"], True, symmetry_mode)
        elif control_type == ControlSurfaceType.AILERON:
            right += inputs["aileron"]
            left += cls._mirrored_control_command(inputs["aileron"], True, symmetry_mode)
        elif control_type == ControlSurfaceType.ELEVON:
            right += inputs["elevator"] + inputs["aileron"]
            left += cls._mirrored_control_command(inputs["elevator"], False, symmetry_mode)
            left += cls._mirrored_control_command(inputs["aileron"], True, symmetry_mode)
        elif control_type == ControlSurfaceType.RUDDERVATOR:
            right += inputs["elevator"] + inputs["rudder"]
            left += cls._mirrored_control_command(inputs["elevator"], False, symmetry_mode)
            left += cls._mirrored_control_command(inputs["rudder"], True, symmetry_mode)
        return right, left

    @staticmethod
    def _mirrored_control_command(
        value: float, auto_antisymmetric: bool, symmetry_mode: str
    ) -> float:
        if symmetry_mode == "symmetric":
            return value
        if symmetry_mode in ("antisymmetric", "anti-symmetric"):
            return -value
        if symmetry_mode == "none":
            return 0.0
        return -value if auto_antisymmetric else value

    @staticmethod
    def _control_span_range(control: dict[str, Any], total_span: float) -> tuple[float, float]:
        if span_follows_ratio(control):
            eta_start = float(control["eta_start"])
            eta_end = float(control["eta_end"])
        else:
            eta_start = float(control["span_start"]) / 1000.0 / total_span
            eta_end = float(control["span_end"]) / 1000.0 / total_span
        eta_start = float(np.clip(eta_start, 0.0, 1.0))
        eta_end = float(np.clip(eta_end, 0.0, 1.0))
        return (eta_end, eta_start) if eta_start > eta_end else (eta_start, eta_end)

    @staticmethod
    def _hinge_point(control: dict[str, Any], eta: float) -> float:
        """Hinge as a fraction of the local chord, on the hinge line of the 3D model."""
        root_eta = float(control.get("root_eta", 0.0))
        tip_eta = float(control.get("tip_eta", 1.0))
        wing_eta = float(np.clip((eta - root_eta) / max(tip_eta - root_eta, 1e-9), 0.0, 1.0))
        return hinge_fraction_at(
            control["geometry"], control["profiles"], wing_eta * control["semi_span"]
        )

    @staticmethod
    def _station_breakpoints(
        stations: list[dict[str, Any]], controls: list[dict[str, Any]]
    ) -> list[float]:
        raw = sorted(
            [float(station["eta"]) for station in stations]
            + [float(control["eta_start"]) for control in controls]
            + [float(control["eta_end"]) for control in controls]
        )
        deduped: list[float] = []
        for val in raw:
            if not deduped or abs(val - deduped[-1]) > 1e-6:
                deduped.append(val)
        return deduped

    @staticmethod
    def _interpolate_station(
        stations: list[dict[str, Any]], eta: float, side: str
    ) -> dict[str, Any]:
        xyz_key = "xyz_le_left" if side == "left" else "xyz_le"
        for start, end in pairwise(stations):
            in_interval = start["eta"] <= eta <= end["eta"]
            near_boundary = math.isclose(eta, start["eta"], abs_tol=1e-4) or math.isclose(
                eta, end["eta"], abs_tol=1e-4
            )
            if in_interval or near_boundary:
                fraction = float(
                    np.clip(
                        (eta - start["eta"]) / max(end["eta"] - start["eta"], 1e-6),
                        0.0,
                        1.0,
                    )
                )
                return {
                    "xyz_le": (1.0 - fraction) * start[xyz_key] + fraction * end[xyz_key],
                    "chord": (1.0 - fraction) * start["chord"] + fraction * end["chord"],
                    "twist": (1.0 - fraction) * start["twist"] + fraction * end["twist"],
                    "airfoil": start["airfoil"] if fraction < 0.5 else end["airfoil"],
                    "eta": eta,
                }
        last = stations[-1]
        return {
            "xyz_le": last[xyz_key],
            "chord": last["chord"],
            "twist": last["twist"],
            "airfoil": last["airfoil"],
            "eta": eta,
        }

    @staticmethod
    def _control_applies(control: dict[str, Any], eta: float, side: str) -> bool:
        in_span = control["eta_start"] <= eta <= control["eta_end"]
        return in_span and (side != "left" or control["include_left"])

    @staticmethod
    def _deflection(control: dict[str, Any], side: str) -> float:
        return float(control["delta_l"] if side == "left" else control["delta_r"])

    @staticmethod
    def _control_is_symmetric(control: dict[str, Any]) -> bool:
        """Whether the left surface deflects like the right one, not opposite to it."""
        return abs(float(control["delta_l"]) - float(control["delta_r"])) <= 1e-4

    @classmethod
    def _controls_mirror(cls, controls: list[dict[str, Any]], control_encoding: str) -> bool:
        """Whether a mirrored AeroSandbox wing reproduces every left surface's deflection.

        Native control surfaces always can: each deflection is split into a symmetric
        and an antisymmetric part (see ``_controls_for_interval``). A deflection built
        into the airfoil is mirrored unchanged, so it needs equal deflections.
        """
        if control_encoding != "airfoil":
            return True
        return all(
            control["include_left"] and cls._control_is_symmetric(control) for control in controls
        )

    def _controls_for_interval(
        self,
        controls: list[dict[str, Any]],
        eta_start: float,
        eta_end: float,
        side: str,
        control_encoding: str,
        *,
        mirrored: bool = False,
    ) -> list[Any]:
        eta_mid = 0.5 * (eta_start + eta_end)
        surfaces: list[Any] = []
        for control in controls:
            if not self._control_applies(control, eta_mid, side):
                continue
            hinge_point = self._hinge_point(control, eta_mid)
            if control_encoding == "airfoil":
                deflections = [(True, 0.0)]
            elif mirrored:
                # AeroSandbox gives the left half of a symmetric wing the same
                # deflection for a symmetric surface and the opposite one for an
                # asymmetric surface, so the sum of the two parts reproduces both
                # sides. A surface on the right half only has a left deflection of 0.
                right = float(control["delta_r"])
                left = float(control["delta_l"]) if control["include_left"] else 0.0
                symmetric_part = 0.5 * (right + left)
                antisymmetric_part = 0.5 * (right - left)
                deflections = (
                    [(False, antisymmetric_part)] if abs(antisymmetric_part) > 1e-9 else []
                )
                if abs(symmetric_part) > 1e-9 or not deflections:
                    deflections.insert(0, (True, symmetric_part))
            else:
                deflections = [(True, self._deflection(control, side))]
            surfaces.extend(
                asb.ControlSurface(
                    name=control["name"],
                    symmetric=symmetric,
                    deflection=deflection,
                    hinge_point=hinge_point,
                )
                for symmetric, deflection in deflections
            )
        return surfaces

    def _airfoils_at_station(
        self,
        stations: list[dict[str, Any]],
        index: int,
        controls: list[dict[str, Any]],
        side: str,
        control_encoding: str,
    ) -> list[Any]:
        """The airfoils of the sections that end and start at a station, once if the same.

        They differ where a deflection built into the airfoils starts or ends. An airfoil
        for each keeps the deflection from fading out over the section next to it.
        """
        station = stations[index]
        eta = float(station["eta"])
        if control_encoding != "airfoil":
            return [station["airfoil"]]
        deflected: list[list[int]] = []
        for neighbor in stations[max(index - 1, 0) : index] + stations[index + 1 : index + 2]:
            eta_mid = 0.5 * (eta + float(neighbor["eta"]))
            section = [
                number
                for number, control in enumerate(controls)
                if self._control_applies(control, eta_mid, side)
                and abs(self._deflection(control, side)) > 1e-4
            ]
            if section not in deflected:
                deflected.append(section)
        airfoils = []
        for section in deflected:
            airfoil = station["airfoil"]
            for number in section:
                airfoil = airfoil.add_control_surface(
                    deflection=self._deflection(controls[number], side),
                    hinge_point_x=self._hinge_point(controls[number], eta),
                )
            airfoils.append(airfoil)
        return airfoils

    def _build_wing_xsecs(
        self,
        stations: list[dict[str, Any]],
        controls: list[dict[str, Any]],
        side: str,
        control_encoding: str,
        *,
        reverse: bool = False,
        mirrored: bool = False,
    ) -> list[Any]:
        ordered = list(reversed(stations)) if reverse else list(stations)
        sections: list[Any] = []
        for index, station in enumerate(ordered):
            interval_controls = []
            if index + 1 < len(ordered):
                interval_controls = self._controls_for_interval(
                    controls,
                    float(station["eta"]),
                    float(ordered[index + 1]["eta"]),
                    side,
                    control_encoding,
                    mirrored=mirrored,
                )
            xyz = station["xyz_le"]
            airfoils = self._airfoils_at_station(ordered, index, controls, side, control_encoding)
            sections.extend(
                asb.WingXSec(
                    xyz_le=[float(xyz[0]), float(xyz[1]), float(xyz[2])],
                    chord=float(station["chord"]),
                    twist=float(station["twist"]),
                    airfoil=airfoil,
                    control_surfaces=interval_controls if airfoil is airfoils[-1] else [],
                )
                for airfoil in airfoils
            )
        return sections

    @staticmethod
    def _resample_aero_fairing_stations(inboard: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Downsample a dense CAD fairing station list into a few evenly spaced aero profiles.

        Preserves any constant-chord carry-through segment from ``Y = 0`` to the body wall,
        then resamples the curved blend into 1..3 uniform-span segments so VLM/LiftingLine
        do not inherit sub-millimetre cosine-clustered CAD panels.
        """
        if len(inboard) <= 4:
            return inboard

        def _pos(station: dict[str, Any]) -> tuple[float, float, float]:
            pos = station.get("position")
            pos_d = pos if isinstance(pos, dict) else {}
            return (
                float(pos_d.get("x", 0.0)),
                float(pos_d.get("y", 0.0)),
                float(pos_d.get("z", 0.0)),
            )

        def _rot(station: dict[str, Any]) -> tuple[float, float, float]:
            rot = station.get("rotation")
            rot_d = rot if isinstance(rot, dict) else {}
            return (
                float(rot_d.get("x", 0.0)),
                float(rot_d.get("y", 0.0)),
                float(rot_d.get("z", 0.0)),
            )

        p0, p1 = _pos(inboard[0]), _pos(inboard[1])
        c0 = float(inboard[0].get("chord", 100.0))
        c1 = float(inboard[1].get("chord", 100.0))
        has_carry_through = (
            abs(p1[1] - p0[1]) > 1e-3
            and math.isclose(p0[0], p1[0], abs_tol=1e-3)
            and math.isclose(c0, c1, abs_tol=1e-3)
        )
        prefix = [inboard[0]] if has_carry_through else []
        blend = inboard[1:] if has_carry_through else inboard
        if len(blend) <= 2:
            return inboard

        ys = [_pos(s)[1] for s in blend]
        y_start, y_end = ys[0], ys[-1]
        blend_span = abs(y_end - y_start)
        if blend_span <= 1e-3:
            return [*prefix, blend[0], blend[-1]]

        n_segments = max(1, min(3, round(blend_span / 15.0)))

        def _interp(y_target: float) -> dict[str, Any]:
            for left, right in pairwise(blend):
                yl, yr = _pos(left)[1], _pos(right)[1]
                lo, hi = (yl, yr) if yl <= yr else (yr, yl)
                if lo - 1e-6 <= y_target <= hi + 1e-6:
                    denom = yr - yl
                    t = (
                        float(np.clip((y_target - yl) / denom, 0.0, 1.0))
                        if abs(denom) > 1e-9
                        else 0.0
                    )
                    pl, pr = _pos(left), _pos(right)
                    rl, rr = _rot(left), _rot(right)
                    cl = float(left.get("chord", 100.0))
                    cr = float(right.get("chord", 100.0))
                    return {
                        "position": {
                            "x": (1.0 - t) * pl[0] + t * pr[0],
                            "y": (1.0 - t) * pl[1] + t * pr[1],
                            "z": (1.0 - t) * pl[2] + t * pr[2],
                        },
                        "chord": (1.0 - t) * cl + t * cr,
                        "rotation": {
                            "x": (1.0 - t) * rl[0] + t * rr[0],
                            "y": (1.0 - t) * rl[1] + t * rr[1],
                            "z": (1.0 - t) * rl[2] + t * rr[2],
                        },
                        "airfoil": left.get("airfoil"),
                    }
            return blend[-1]

        sampled: list[dict[str, Any]] = [blend[0]]
        for step in range(1, n_segments):
            y_target = y_start + (step / n_segments) * (y_end - y_start)
            sampled.append(_interp(y_target))
        sampled.append(blend[-1])
        return [*prefix, *sampled]

    @staticmethod
    def _station_pos(station: dict[str, Any]) -> tuple[float, float, float]:
        pos = station.get("position")
        pos_d = pos if isinstance(pos, dict) else {}
        return (
            float(pos_d.get("x", 0.0)),
            float(pos_d.get("y", 0.0)),
            float(pos_d.get("z", 0.0)),
        )

    @staticmethod
    def _station_rot(station: dict[str, Any]) -> tuple[float, float, float]:
        rot = station.get("rotation")
        rot_d = rot if isinstance(rot, dict) else {}
        return (
            float(rot_d.get("x", 0.0)),
            float(rot_d.get("y", 0.0)),
            float(rot_d.get("z", 0.0)),
        )

    @classmethod
    def _interp_station_by_y(
        cls,
        stations: list[dict[str, Any]],
        y_target: float,
    ) -> dict[str, Any]:
        for left, right in pairwise(stations):
            yl, yr = cls._station_pos(left)[1], cls._station_pos(right)[1]
            lo, hi = (yl, yr) if yl <= yr else (yr, yl)
            if lo - 1e-6 <= y_target <= hi + 1e-6:
                denom = yr - yl
                t = float(np.clip((y_target - yl) / denom, 0.0, 1.0)) if abs(denom) > 1e-9 else 0.0
                pl, pr = cls._station_pos(left), cls._station_pos(right)
                rl, rr = cls._station_rot(left), cls._station_rot(right)
                cl = float(left.get("chord", 100.0))
                cr = float(right.get("chord", 100.0))
                return {
                    "position": {
                        "x": (1.0 - t) * pl[0] + t * pr[0],
                        "y": (1.0 - t) * pl[1] + t * pr[1],
                        "z": (1.0 - t) * pl[2] + t * pr[2],
                    },
                    "chord": (1.0 - t) * cl + t * cr,
                    "rotation": {
                        "x": (1.0 - t) * rl[0] + t * rr[0],
                        "y": (1.0 - t) * rl[1] + t * rr[1],
                        "z": (1.0 - t) * rl[2] + t * rr[2],
                    },
                    "airfoil": left.get("airfoil"),
                }
        return stations[-1]

    @staticmethod
    def _carry_through_station(
        root_profile: dict[str, Any],
        reach: RootExtensionReach,
    ) -> dict[str, Any]:
        """A constant-chord carry-through station of ``root_profile`` where its root
        extension closes, ``reach`` away."""
        pos0 = root_profile.get("position")
        pos0_d = pos0 if isinstance(pos0, dict) else {}
        rot0 = root_profile.get("rotation")
        rot0_d = rot0 if isinstance(rot0, dict) else {}
        dx, dy, dz = reach.delta
        return {
            "position": {
                "x": float(pos0_d.get("x", 0.0)) + dx,
                "y": float(pos0_d.get("y", 0.0)) + dy,
                "z": float(pos0_d.get("z", 0.0)) + dz,
            },
            "chord": float(root_profile.get("chord", 100.0)),
            "rotation": dict(rot0_d),
            "airfoil": root_profile.get("airfoil"),
        }

    @classmethod
    def _build_option_a_fairing_stations(
        cls,
        inboard: list[dict[str, Any]],
        root_profile: dict[str, Any],
        reach: RootExtensionReach,
    ) -> list[dict[str, Any]]:
        """Keep constant main-wing root chord inside the body wall and exposed fairing outside."""
        length = reach.length
        inside = length - reach.exposed
        if length <= 1e-3 or inside <= 1e-3:
            return cls._resample_aero_fairing_stations(inboard)

        carry_through = cls._carry_through_station(root_profile, reach)
        if inside >= length - 1e-3:
            return [carry_through, inboard[-1]]

        y0_local = cls._station_pos(inboard[0])[1]
        y_root_local = cls._station_pos(inboard[-1])[1]
        wall_frac = inside / length
        y_wall_local = y0_local + wall_frac * (y_root_local - y0_local)
        n_segments = max(1, min(3, round(reach.exposed / 15.0)))

        sampled_exposed: list[dict[str, Any]] = [cls._interp_station_by_y(inboard, y_wall_local)]
        for step in range(1, n_segments):
            y_target = y_wall_local + (step / n_segments) * (y_root_local - y_wall_local)
            sampled_exposed.append(cls._interp_station_by_y(inboard, y_target))
        sampled_exposed.append(inboard[-1])
        return [carry_through, *sampled_exposed]

    @staticmethod
    def _wing_world_matrix_mm(
        frames: dict[str, Any],
    ) -> tuple[tuple[float, float, float, float], ...]:
        rot = frames["right_rot"]
        pos = frames["right_pos"]
        return (
            (float(rot[0, 0]), float(rot[0, 1]), float(rot[0, 2]), float(pos[0]) * 1000.0),
            (float(rot[1, 0]), float(rot[1, 1]), float(rot[1, 2]), float(pos[1]) * 1000.0),
            (float(rot[2, 0]), float(rot[2, 1]), float(rot[2, 2]), float(pos[2]) * 1000.0),
            (0.0, 0.0, 0.0, 1.0),
        )

    def _build_wing_from_profiles(
        self,
        name: str,
        profiles: list[dict[str, Any]],
        geometry: dict[str, Any],
        frames: dict[str, Any],
        *,
        mirror: bool,
    ) -> list[Any]:
        """Build minimal AeroSandbox wing(s) from raw profiles (used for clean reference dims)."""
        stations = self._lifting_surface_stations(profiles, geometry, frames)
        if len(stations) < 2:
            return []
        self._assign_span_coordinates(stations)
        right = [
            {
                "xyz_le": st["xyz_le"],
                "chord": st["chord"],
                "twist": st["twist"],
                "airfoil": st["airfoil"],
                "eta": st["eta"],
            }
            for st in stations
        ]
        if not mirror:
            return [
                asb.Wing(
                    name=name,
                    xsecs=self._build_wing_xsecs(right, [], "right", "native"),
                    symmetric=False,
                )
            ]
        left = [
            {
                "xyz_le": st["xyz_le_left"],
                "chord": st["chord"],
                "twist": st["twist"],
                "airfoil": st["airfoil"],
                "eta": st["eta"],
            }
            for st in stations
        ]
        global_reflection_matches = all(
            np.allclose(
                lf["xyz_le"],
                [rt["xyz_le"][0], -rt["xyz_le"][1], rt["xyz_le"][2]],
                atol=1e-9,
            )
            for rt, lf in zip(right, left, strict=True)
        )
        if global_reflection_matches:
            return [
                asb.Wing(
                    name=name,
                    xsecs=self._build_wing_xsecs(right, [], "right", "native", mirrored=True),
                    symmetric=True,
                )
            ]
        return [
            asb.Wing(
                name=f"{name}{SPLIT_RIGHT_SUFFIX}",
                xsecs=self._build_wing_xsecs(right, [], "right", "native"),
                symmetric=False,
            ),
            asb.Wing(
                name=f"{name}{SPLIT_LEFT_SUFFIX}",
                xsecs=self._build_wing_xsecs(left, [], "left", "native", reverse=True),
                symmetric=False,
            ),
        ]

    def _convert_lifting_surface_with_reference(
        self,
        comp: dict[str, Any],
        comp_by_id: dict[str, dict[str, Any]],
        condition: FlightCondition | None = None,
        control_encoding: str = "native",
    ) -> tuple[list[Any], list[Any]]:
        """Convert a lifting surface into ``(aero_wings, base_reference_wings)``."""
        geometry, profiles = self._lifting_surface_geometry(comp)
        if profiles is None:
            return [], []
        mirror = resolve_mirror_plane(comp, comp_by_id) is not None
        frames = self._lifting_surface_frames(comp, comp_by_id)
        twist_location = float(geometry.get("twist_location", 0.25))

        # 1. Inboard root transition (straight / continue_wing / Option-A fairing).
        effective_profiles = list(profiles)
        base_ref_profiles = list(profiles)
        root_station_index = 0
        wing_id = str(comp.get("id") or "")
        fairing = next(
            (
                other
                for other in comp_by_id.values()
                if isinstance(other, dict)
                and other.get("type") == "org.setuav.core:root-fairing"
                and str(other.get("attach_to") or "") == wing_id
            ),
            None,
        )
        if fairing is not None:
            from plugins.geometry.engine.lifting_surface_root_fairing import (
                compute_root_transition_stations,
                resolve_parent_body,
                root_extension_reach,
                root_fairing_type,
            )

            parent_body = resolve_parent_body(comp, comp_by_id)
            wing_mat = self._wing_world_matrix_mm(frames)
            # The extension of a surface with a left and a right half closes on its plane.
            spans_both_sides = resolve_mirror_plane(comp, comp_by_id) == "XZ"
            inboard = compute_root_transition_stations(
                comp,
                profiles,
                fairing,
                mirror=spans_both_sides,
                parent_body=parent_body,
                wing_world_matrix=wing_mat,
                twist_location=twist_location,
            )
            f_params = fairing.get("parameters")
            f_geom = f_params.get("geometry") if isinstance(f_params, dict) else None
            if len(inboard) >= 2 and isinstance(f_geom, dict):
                reach = root_extension_reach(
                    comp,
                    profiles,
                    f_geom,
                    mirror=spans_both_sides,
                    parent_body=parent_body,
                    wing_world_matrix=wing_mat,
                    twist_location=twist_location,
                )
                if root_fairing_type(f_geom) == "fairing" and reach is not None:
                    inboard = self._build_option_a_fairing_stations(inboard, profiles[0], reach)
                    # Reference planform uses straight root carry-through (no fairing bulge).
                    base_ref_profiles = [
                        self._carry_through_station(profiles[0], reach),
                        *profiles,
                    ]
                else:
                    inboard = self._resample_aero_fairing_stations(inboard)
                    base_ref_profiles = [*inboard[:-1], *profiles]

                # Drop trailing duplicate of profiles[0] and keep clean monotonic inboard stations.
                inboard_prefix = inboard[:-1]
                root_station_index = sum(1 for p in inboard_prefix if isinstance(p, dict))
                effective_profiles = [*inboard_prefix, *profiles]

        tip_station_index = root_station_index + sum(1 for p in profiles if isinstance(p, dict)) - 1

        # 2. Outboard winglet (tip-cap with type == "winglet").
        tip_cap = next(
            (
                other
                for other in comp_by_id.values()
                if isinstance(other, dict)
                and other.get("type") == "org.setuav.core:tip-cap"
                and str(other.get("attach_to") or "") == wing_id
            ),
            None,
        )
        if tip_cap is not None:
            tip_params = tip_cap.get("parameters")
            tip_geom = tip_params.get("geometry") if isinstance(tip_params, dict) else None
            if isinstance(tip_geom, dict) and tip_geom.get("type") == "winglet":
                from plugins.geometry.engine.lifting_surface_tips import (
                    compute_winglet_aero_stations,
                    winglet_parameters,
                )

                try:
                    wl_params = winglet_parameters(tip_geom)
                except ValueError:
                    wl_params = None
                if wl_params is not None:
                    wl_stations = compute_winglet_aero_stations(
                        profiles,
                        wl_params,
                        twist_location=twist_location,
                    )
                    if wl_stations:
                        effective_profiles = [*effective_profiles, *wl_stations]

        station_raw = self._lifting_surface_stations(effective_profiles, geometry, frames)
        if len(station_raw) < 2:
            return [], []

        self._assign_span_coordinates(station_raw, tip_station_index=tip_station_index)
        root_eta = float(station_raw[root_station_index]["eta"])
        tip_eta = float(station_raw[tip_station_index]["eta"])
        wing_span = self._wing_span_m(station_raw, root_station_index, tip_station_index)

        cs_list = self._collect_control_surfaces(comp, comp_by_id)

        parsed_cs = self._parse_control_surfaces(
            cs_list, condition, wing_span, profiles, root_eta=root_eta, tip_eta=tip_eta
        )

        breakpoints = self._station_breakpoints(station_raw, parsed_cs)
        right_stations = [
            self._interpolate_station(station_raw, eta, "right") for eta in breakpoints
        ]
        name = self._component_label(comp)
        ref_wings = self._build_wing_from_profiles(
            name, base_ref_profiles, geometry, frames, mirror=mirror
        )
        if not mirror:
            xsecs = self._build_wing_xsecs(right_stations, parsed_cs, "right", control_encoding)
            aero_wings = [asb.Wing(name=name, xsecs=xsecs, symmetric=False)]
            return aero_wings, (ref_wings or aero_wings)

        left_stations = [self._interpolate_station(station_raw, eta, "left") for eta in breakpoints]
        # Wing.symmetric mirrors in the global XZ plane: the plane of a surface
        # mirrored across XZ, not of one mirrored across XY or YZ.
        global_reflection_matches = all(
            np.allclose(
                left["xyz_le"],
                [right["xyz_le"][0], -right["xyz_le"][1], right["xyz_le"][2]],
                atol=1e-9,
            )
            for right, left in zip(right_stations, left_stations, strict=True)
        )
        if global_reflection_matches and self._controls_mirror(parsed_cs, control_encoding):
            xsecs = self._build_wing_xsecs(
                right_stations, parsed_cs, "right", control_encoding, mirrored=True
            )
            aero_wings = [asb.Wing(name=name, xsecs=xsecs, symmetric=True)]
            return aero_wings, (ref_wings or aero_wings)

        xsecs_right = self._build_wing_xsecs(right_stations, parsed_cs, "right", control_encoding)
        xsecs_left = self._build_wing_xsecs(
            left_stations, parsed_cs, "left", control_encoding, reverse=True
        )
        aero_wings = [
            asb.Wing(name=f"{name}{SPLIT_RIGHT_SUFFIX}", xsecs=xsecs_right, symmetric=False),
            asb.Wing(name=f"{name}{SPLIT_LEFT_SUFFIX}", xsecs=xsecs_left, symmetric=False),
        ]
        return aero_wings, (ref_wings or aero_wings)

    def _convert_lifting_surface(
        self,
        comp: dict[str, Any],
        comp_by_id: dict[str, dict[str, Any]],
        condition: FlightCondition | None = None,
        control_encoding: str = "native",
    ) -> Any:
        """Convert a single lifting surface and its control surfaces into AeroSandbox Wing(s)."""
        aero_wings, _ref_wings = self._convert_lifting_surface_with_reference(
            comp,
            comp_by_id=comp_by_id,
            condition=condition,
            control_encoding=control_encoding,
        )
        if not aero_wings:
            return None
        return aero_wings[0] if len(aero_wings) == 1 else aero_wings
