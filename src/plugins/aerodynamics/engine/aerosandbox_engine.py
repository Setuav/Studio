"""AeroSandbox engine implementation for Setuav Studio."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from plugins.geometry.engine.airfoil import (
    airfoil_label,
    airfoil_surfaces,
    apply_airfoil_shaping,
    sample_airfoil_points,
)
from plugins.geometry.engine.boom_geometry import boom_parameters, boom_to_fuselage_segments
from plugins.geometry.engine.fuselage_geometry import sample_fuselage_segment_loft
from plugins.geometry.engine.pod_geometry import pod_to_fuselage_segments
from setuav_studio.model.mirror import PLANES
from setuav_studio.utilities.mass_balance import resolve_mirror_plane
from setuav_studio.utilities.transform import euler_to_matrix, resolve_world_transform

from .aerosandbox_analysis import AeroSandboxAnalysisMixin
from .aerosandbox_geometry import AeroSandboxGeometryMixin, metric_frame
from .aerosandbox_module import asb, np
from .base import (
    AeroEngine,
    AnalysisMethod,
    AnalysisType,
    EngineCapabilities,
    FlightCondition,
)


class AeroSandboxEngine(AeroSandboxAnalysisMixin, AeroSandboxGeometryMixin, AeroEngine):
    """AeroSandbox engine for buildup, vortex, and lifting-line analyses."""

    @property
    def name(self) -> str:
        return "AeroSandbox"

    def capabilities(self) -> EngineCapabilities:
        return EngineCapabilities(
            methods=frozenset(
                {
                    AnalysisMethod.AERO_BUILDUP,
                    AnalysisMethod.VLM,
                    AnalysisMethod.LIFTING_LINE,
                }
            ),
            analysis_types=frozenset(
                {
                    AnalysisType.SINGLE_POINT,
                    AnalysisType.ALPHA_SWEEP,
                    AnalysisType.BETA_SWEEP,
                    AnalysisType.MULTI_SWEEP,
                    AnalysisType.STABILITY_DERIVATIVES,
                    AnalysisType.CONTROL_CHANNEL,
                }
            ),
            supports_fuselage=True,
            supports_control_surfaces=True,
        )

    def _build_airplane(
        self,
        components: list[dict[str, Any]],
        condition: FlightCondition | None = None,
        xyz_ref: tuple[float, float, float] | None = None,
        control_encoding: str = "native",
    ) -> Any:
        """Convert Setuav Studio components list to AeroSandbox Airplane object with attachment hierarchy and control surfaces."""
        wings: list[Any] = []
        fuselages: list[Any] = []
        # Each entry pairs the aerodynamic wing(s) built from one lifting surface
        # with the base reference wing(s) (excluding root-fairing bulge and winglets).
        surfaces: list[tuple[list[Any], list[Any]]] = []

        comp_by_id = {
            str(comp.get("id")): comp
            for comp in components
            if isinstance(comp, dict) and comp.get("id")
        }

        for comp in components:
            if not isinstance(comp, dict):
                continue
            comp_type = comp.get("type", "")
            if comp_type == "org.setuav.core:lifting-surface":
                surface, ref_surface = self._convert_lifting_surface_with_reference(
                    comp,
                    comp_by_id=comp_by_id,
                    condition=condition,
                    control_encoding=control_encoding,
                )
                if surface:
                    wings.extend(surface)
                    surfaces.append((surface, ref_surface or surface))
            elif comp_type == "org.setuav.core:fuselage":
                fuselage = self._convert_fuselage(comp, comp_by_id=comp_by_id)
                if isinstance(fuselage, list):
                    fuselages.extend(fuselage)
                elif fuselage is not None:
                    fuselages.append(fuselage)
            elif comp_type in ("org.setuav.core:boom", "org.setuav.core:pod"):
                fuselages.extend(self._convert_body_component(comp, comp_by_id=comp_by_id))

        if not wings:
            return asb.Airplane(name="Studio Aircraft", wings=[], fuselages=fuselages)

        # The lifting surface with the largest base planform area is the reference. Its
        # wings come first, so per-wing results such as the Oswald efficiency of
        # ``wing_aero_components[0]`` belong to it whatever the component order.
        main_entry = max(surfaces, key=lambda entry: sum(w.area() for w in entry[1]))
        main_surface, main_ref_surface = main_entry
        wings = [
            *main_surface,
            *(
                wing
                for surface, _ref in surfaces
                if surface is not main_surface
                for wing in surface
            ),
        ]
        s_ref, b_ref, c_ref = self._surface_reference(main_ref_surface)

        # Without a mass CG, moments are taken about the main surface's root quarter chord.
        root_xsec = main_ref_surface[0].xsecs[0]
        reference_xyz = xyz_ref or (
            float(root_xsec.xyz_le[0]) + 0.25 * float(root_xsec.chord),
            0.0,
            float(root_xsec.xyz_le[2]),
        )

        return asb.Airplane(
            name="Studio Aircraft",
            wings=wings,
            fuselages=fuselages,
            s_ref=s_ref,
            c_ref=c_ref,
            b_ref=b_ref,
            xyz_ref=reference_xyz,
        )

    @staticmethod
    def _surface_reference(surface: list[Any]) -> tuple[float, float, float]:
        """Return the planform area, span and mean aerodynamic chord of one lifting surface.

        A surface split into right and left wings is measured as one surface: the
        areas and spans add up, and the chord is the area-weighted mean.
        """
        areas = [float(wing.area()) for wing in surface]
        area = sum(areas)
        span = sum(float(wing.span(include_centerline_distance=True)) for wing in surface)
        chord = (
            sum(
                a * float(wing.mean_aerodynamic_chord())
                for a, wing in zip(areas, surface, strict=True)
            )
            / area
            if area > 0.0
            else 0.0
        )
        return area, span, chord

    def _convert_body_component(
        self,
        comp: dict[str, Any],
        comp_by_id: dict[str, dict[str, Any]],
    ) -> list[Any]:
        """Convert a Boom or Pod component (including mirrored halves) to AeroSandbox Fuselages."""
        params = comp.get("parameters")
        geometry = params.get("geometry") if isinstance(params, dict) else None
        if not isinstance(geometry, dict):
            return []

        comp_type = comp.get("type", "")
        try:
            if comp_type == "org.setuav.core:boom":
                segments = boom_to_fuselage_segments(boom_parameters(geometry))
            else:
                segments = pod_to_fuselage_segments(geometry)
        except ValueError:
            return []

        return self._convert_segments_to_fuselages(
            comp, segments, comp_by_id=comp_by_id, include_mirror=True
        )

    def _convert_fuselage(
        self,
        comp: dict[str, Any],
        comp_by_id: dict[str, dict[str, Any]],
    ) -> Any:
        """Convert fuselage sections while preserving segment order and section orientation.

        AeroSandbox represents fuselage sections as superellipses, so arbitrary Setuav
        polygon profiles are retained as bounded/superellipse approximations with the source
        profile metadata attached for downstream consumers.
        """
        params = comp.get("parameters")
        params = params if isinstance(params, dict) else {}
        geometry = params.get("geometry")
        geometry = geometry if isinstance(geometry, dict) else {}
        segments = geometry.get("segments")

        if not isinstance(segments, list) or not segments:
            return None

        fuselages = self._convert_segments_to_fuselages(
            comp, segments, comp_by_id=comp_by_id, include_mirror=False
        )
        if not fuselages:
            return None
        return fuselages[0] if len(fuselages) == 1 else fuselages

    def _convert_segments_to_fuselages(
        self,
        comp: dict[str, Any],
        segments: list[dict[str, Any]],
        *,
        comp_by_id: dict[str, dict[str, Any]],
        include_mirror: bool,
    ) -> list[Any]:
        """Build AeroSandbox ``Fuselage`` objects from segment dicts, optionally mirroring."""
        base_pos, base_rot = metric_frame(*resolve_world_transform(str(comp["id"]), comp_by_id))
        plane = resolve_mirror_plane(comp, comp_by_id) if include_mirror else None
        normal = PLANES[plane] if plane is not None else None
        reflection = (
            np.diag([-1.0 if axis == normal else 1.0 for axis in range(3)])
            if normal is not None
            else None
        )

        fuselages: list[Any] = []
        base_name = self._component_label(comp)
        for segment_index, seg in enumerate(segments):
            if not isinstance(seg, dict):
                continue
            station_specs = self._fuselage_segment_stations(seg, base_pos, base_rot)
            xsecs: list[Any] = []
            mirrored_xsecs: list[Any] = []
            max_mirror_y = 0.0
            for xyz_c, w, h, shape, xyz_normal, meta in station_specs:
                xsecs.append(
                    asb.FuselageXSec(
                        xyz_c=[float(xyz_c[0]), float(xyz_c[1]), float(xyz_c[2])],
                        width=max(w, 1e-4),
                        height=max(h, 1e-4),
                        shape=float(shape),
                        xyz_normal=[
                            float(xyz_normal[0]),
                            float(xyz_normal[1]),
                            float(xyz_normal[2]),
                        ],
                        analysis_specific_options=meta,
                    )
                )
                if reflection is not None and normal is not None:
                    max_mirror_y = max(max_mirror_y, abs(float(xyz_c[normal])))
                    mir_c = reflection @ xyz_c
                    mir_n = reflection @ xyz_normal
                    mirrored_xsecs.append(
                        asb.FuselageXSec(
                            xyz_c=[float(mir_c[0]), float(mir_c[1]), float(mir_c[2])],
                            width=max(w, 1e-4),
                            height=max(h, 1e-4),
                            shape=float(shape),
                            xyz_normal=[float(mir_n[0]), float(mir_n[1]), float(mir_n[2])],
                            analysis_specific_options=deepcopy(meta),
                        )
                    )

            if xsecs:
                segment_tag = str(seg.get("tag") or "").strip()
                if len(segments) > 1:
                    segment_name = f"{base_name} - {segment_tag or f'Segment {segment_index + 1}'}"
                else:
                    segment_name = base_name
                if mirrored_xsecs and max_mirror_y > 1e-4:
                    fuselages.append(asb.Fuselage(name=f"{segment_name} (Right)", xsecs=xsecs))
                    fuselages.append(
                        asb.Fuselage(name=f"{segment_name} (Left)", xsecs=mirrored_xsecs)
                    )
                else:
                    fuselages.append(asb.Fuselage(name=segment_name, xsecs=xsecs))

        return fuselages

    @staticmethod
    def _interp_fuselage_shape(
        rec_a: tuple[Any, float, float, float, Any, str, dict[str, Any]],
        rec_b: tuple[Any, float, float, float, Any, str, dict[str, Any]],
        frac: float,
    ) -> float:
        if rec_a[5] == "point" and rec_b[5] != "point":
            return rec_b[3]
        if rec_b[5] == "point" and rec_a[5] != "point":
            return rec_a[3]
        return (1.0 - frac) * rec_a[3] + frac * rec_b[3]

    @staticmethod
    def _interp_fuselage_normal(n_a: Any, n_b: Any, frac: float) -> Any:
        blended = (1.0 - frac) * n_a + frac * n_b
        length = float(np.linalg.norm(blended))
        return blended / length if length > 1e-9 else n_a

    @classmethod
    def _sample_fuselage_ring_span(
        cls,
        sub_rings: Any,
        rec_a: tuple[Any, float, float, float, Any, str, dict[str, Any]],
        rec_b: tuple[Any, float, float, float, Any, str, dict[str, Any]],
        n_mid: int,
        base_pos: Any,
        base_rot: Any,
        loft_meta: dict[str, Any],
    ) -> list[tuple[Any, float, float, float, Any, dict[str, Any]]]:
        if n_mid <= 0 or len(sub_rings) <= 2:
            return []
        xs = sub_rings[:, :, 0].mean(axis=1)
        ys_min = sub_rings[:, :, 1].min(axis=1)
        ys_max = sub_rings[:, :, 1].max(axis=1)
        zs_min = sub_rings[:, :, 2].min(axis=1)
        zs_max = sub_rings[:, :, 2].max(axis=1)
        cy = 0.5 * (ys_min + ys_max)
        cz = 0.5 * (zs_min + zs_max)
        w_mm = ys_max - ys_min
        h_mm = zs_max - zs_min

        ds = np.sqrt(
            np.diff(xs) ** 2
            + np.diff(cy) ** 2
            + np.diff(cz) ** 2
            + (0.5 * np.diff(w_mm)) ** 2
            + (0.5 * np.diff(h_mm)) ** 2
        )
        cum_s = np.concatenate(([0.0], np.cumsum(ds)))
        total_s = float(cum_s[-1])
        if total_s <= 1e-4:
            return []

        mid_specs: list[tuple[Any, float, float, float, Any, dict[str, Any]]] = []
        prev_xyz = rec_a[0]
        for step in range(1, n_mid + 1):
            frac = step / (n_mid + 1)
            s_target = frac * total_s
            raw_xyz = np.array(
                [
                    float(np.interp(s_target, cum_s, xs)) / 1000.0,
                    float(np.interp(s_target, cum_s, cy)) / 1000.0,
                    float(np.interp(s_target, cum_s, cz)) / 1000.0,
                ]
            )
            xyz_c = base_rot @ raw_xyz + base_pos
            if float(np.linalg.norm(xyz_c - prev_xyz)) <= 1e-4:
                continue
            if float(np.linalg.norm(xyz_c - rec_b[0])) <= 1e-4:
                continue
            w_m = max(float(np.interp(s_target, cum_s, w_mm)) / 1000.0, 1e-4)
            h_m = max(float(np.interp(s_target, cum_s, h_mm)) / 1000.0, 1e-4)
            shape = cls._interp_fuselage_shape(rec_a, rec_b, frac)
            normal = cls._interp_fuselage_normal(rec_a[4], rec_b[4], frac)
            meta = {"setuav": {"profile_type": "interpolated", "loft": deepcopy(loft_meta)}}
            mid_specs.append((xyz_c, w_m, h_m, shape, normal, meta))
            prev_xyz = xyz_c
        return mid_specs

    @staticmethod
    def _fuselage_interval_mid_count(
        sub: Any,
        seg_len_mm: float,
        *,
        is_end_curve: bool,
    ) -> int:
        if len(sub) <= 2:
            return 0
        if is_end_curve:
            xs = sub[:, :, 0].mean(axis=1)
            w_mm = sub[:, :, 1].max(axis=1) - sub[:, :, 1].min(axis=1)
            h_mm = sub[:, :, 2].max(axis=1) - sub[:, :, 2].min(axis=1)
            curve_len = float(
                np.sum(
                    np.sqrt(
                        np.diff(xs) ** 2 + (0.5 * np.diff(w_mm)) ** 2 + (0.5 * np.diff(h_mm)) ** 2
                    )
                )
            )
            return min(len(sub) - 2, max(4, min(8, round(curve_len / 12.0))))
        if seg_len_mm >= 15.0:
            return min(len(sub) - 2, max(1, min(4, round(seg_len_mm / 50.0))))
        return 0

    def _fuselage_segment_stations(
        self,
        seg: dict[str, Any],
        base_pos: Any,
        base_rot: Any,
    ) -> list[tuple[Any, float, float, float, Any, dict[str, Any]]]:
        """Build ordered ``(xyz_c, width, height, shape, normal, meta)`` for one segment.

        Smooth lofts, ``point_tangent`` domes, and rolling end fillets are resampled along
        Studio's exact spline rings so AeroSandbox receives rounded noses and smooth body
        transitions rather than polygonal chords between raw user stations.
        """
        sections = seg.get("sections", [])
        if not isinstance(sections, list):
            return []

        loft_meta = deepcopy(seg.get("loft", {}))
        user_records: list[tuple[Any, float, float, float, Any, str, dict[str, Any]]] = []
        for sec in sections:
            if not isinstance(sec, dict):
                continue
            sec_pos = sec.get("position")
            sec_pos = sec_pos if isinstance(sec_pos, dict) else {}
            sec_prof = sec.get("profile")
            sec_prof = sec_prof if isinstance(sec_prof, dict) else {}

            raw_xyz = np.array(
                [
                    float(sec_pos.get("x", 0.0)) / 1000.0,
                    float(sec_pos.get("y", 0.0)) / 1000.0,
                    float(sec_pos.get("z", 0.0)) / 1000.0,
                ]
            )
            xyz_c = base_rot @ raw_xyz + base_pos
            p_type = str(sec_prof.get("type", "circle")).lower()
            w, h, shape = self._fuselage_profile_parameters(sec_prof)
            xyz_normal = self._fuselage_section_normal(sec, base_rot)
            meta = {
                "setuav": {
                    "profile_type": p_type,
                    "source_profile": deepcopy(sec_prof),
                    "loft": deepcopy(loft_meta),
                }
            }
            user_records.append((xyz_c, w, h, shape, xyz_normal, p_type, meta))

        if len(user_records) < 2:
            return [(c, w, h, s, n, m) for c, w, h, s, n, _pt, m in user_records]

        try:
            sampled = sample_fuselage_segment_loft(seg)
        except ValueError:
            sampled = None
        if sampled is None:
            return [(c, w, h, s, n, m) for c, w, h, s, n, _pt, m in user_records]

        rings_mm, station_indices, has_front_curve, has_rear_curve = sampled
        out: list[tuple[Any, float, float, float, Any, dict[str, Any]]] = []
        if len(station_indices) == len(user_records):
            last_interval = len(user_records) - 2
            for idx in range(len(user_records) - 1):
                rec_a, rec_b = user_records[idx], user_records[idx + 1]
                out.append((rec_a[0], rec_a[1], rec_a[2], rec_a[3], rec_a[4], rec_a[6]))
                sub = rings_mm[station_indices[idx] : station_indices[idx + 1] + 1]
                n_mid = self._fuselage_interval_mid_count(
                    sub,
                    float(np.linalg.norm(rec_b[0] - rec_a[0])) * 1000.0,
                    is_end_curve=(idx == 0 and has_front_curve)
                    or (idx == last_interval and has_rear_curve),
                )
                out.extend(
                    self._sample_fuselage_ring_span(
                        sub, rec_a, rec_b, n_mid, base_pos, base_rot, loft_meta
                    )
                )
            last = user_records[-1]
            out.append((last[0], last[1], last[2], last[3], last[4], last[6]))
            return out

        # Fallback when rolling end fillets span across an interior user station.
        first, last = user_records[0], user_records[-1]
        out.append((first[0], first[1], first[2], first[3], first[4], first[6]))
        total_len_mm = float(np.linalg.norm(last[0] - first[0])) * 1000.0
        n_mid = min(len(rings_mm) - 2, max(8, min(24, round(total_len_mm / 35.0))))
        out.extend(
            self._sample_fuselage_ring_span(
                rings_mm, first, last, n_mid, base_pos, base_rot, loft_meta
            )
        )
        out.append((last[0], last[1], last[2], last[3], last[4], last[6]))
        return out

    def _fuselage_section_normal(self, section: dict[str, Any], base_rotation: Any) -> Any:
        rotation = section.get("rotation")
        rotation = rotation if isinstance(rotation, dict) else {}
        local_rotation = np.array(
            euler_to_matrix(
                float(rotation.get("x", 0.0)),
                float(rotation.get("y", 0.0)),
                float(rotation.get("z", 0.0)),
            )
        )
        normal = base_rotation @ local_rotation @ np.array([1.0, 0.0, 0.0])
        length = float(np.linalg.norm(normal))
        return normal / length if length > 1e-9 else normal

    @staticmethod
    def _fuselage_profile_parameters(profile: dict[str, Any]) -> tuple[float, float, float]:
        """Map a Setuav section profile to AeroSandbox width, height and shape."""
        p_type = str(profile.get("type", "circle")).lower()
        if p_type == "point":
            return 1e-4, 1e-4, 2.0
        if p_type == "circle":
            diameter = float(profile.get("diameter", 100.0)) / 1000.0
            return max(diameter, 1e-4), max(diameter, 1e-4), 2.0
        if p_type == "ellipse":
            return (
                max(float(profile.get("width", 100.0)) / 1000.0, 1e-4),
                max(float(profile.get("height", 100.0)) / 1000.0, 1e-4),
                2.0,
            )
        if p_type == "super_ellipse":
            width = max(float(profile.get("width", 100.0)) / 1000.0, 1e-4)
            height = max(float(profile.get("height", 100.0)) / 1000.0, 1e-4)
            n = float(profile.get("n", 2.0))
            top_n = float(profile["top_n"]) if profile.get("top_n") is not None else n
            bot_n = float(profile["bottom_n"]) if profile.get("bottom_n") is not None else n
            shape = max(0.5 * (top_n + bot_n), 1e-3)
            return width, height, shape

        if p_type == "rectangle":
            width = float(profile.get("width", 100.0))
            height = float(profile.get("height", 100.0))
            corner_radius = max(float(profile.get("corner_radius", 0.0)), 0.0)
            shape = AeroSandboxEngine._rounded_profile_shape(width, height, corner_radius)
            return max(width / 1000.0, 1e-4), max(height / 1000.0, 1e-4), shape

        if p_type == "trapezoid":
            top = float(profile.get("top_width", 100.0))
            bottom = float(profile.get("bottom_width", top))
            height = float(profile.get("height", 100.0))
            # FuselageXSec cannot taper its Y extent within one section.  Keep
            # the exact envelope and use a square-ish superellipse.
            return max(max(top, bottom) / 1000.0, 1e-4), max(height / 1000.0, 1e-4), 1000.0

        if p_type == "triangle":
            width = float(profile.get("base_width", 100.0))
            height = float(profile.get("height", 100.0))
            # A superellipse cannot be triangular; shape just above one keeps
            # the section's pointed character while retaining its envelope.
            return max(width / 1000.0, 1e-4), max(height / 1000.0, 1e-4), 1.05

        if p_type == "polygon":
            vertices = profile.get("vertices")
            if isinstance(vertices, list) and vertices:
                ys = [float(v.get("y", 0.0)) for v in vertices if isinstance(v, dict)]
                zs = [float(v.get("z", 0.0)) for v in vertices if isinstance(v, dict)]
                if ys and zs:
                    return (
                        max((max(ys) - min(ys)) / 1000.0, 1e-4),
                        max((max(zs) - min(zs)) / 1000.0, 1e-4),
                        1.05,
                    )

        width = float(profile.get("width", 100.0)) / 1000.0
        height = float(profile.get("height", 100.0)) / 1000.0
        return max(width, 1e-4), max(height, 1e-4), 2.0

    @staticmethod
    def _rounded_profile_shape(width_mm: float, height_mm: float, corner_radius_mm: float) -> float:
        """Approximate a rounded rectangle with a superellipse exponent."""
        min_dim = max(min(width_mm, height_mm), 1e-6)
        radius_fraction = float(np.clip(2.0 * corner_radius_mm / min_dim, 0.0, 1.0))
        # r=0 is a square; r=min/2 is a circle.  The native fuselage model
        # cannot encode the straight/arc transition, so retain that continuum.
        if radius_fraction <= 1e-9:
            return 1000.0
        # A moderate exponent better matches the long straight portions and
        # rounded corners than a linear interpolation from square to circle.
        return max(2.01, 2.0 + 12.0 * (1.0 - radius_fraction) ** 2)

    def _resolve_airfoil(
        self,
        spec: object,
        shaping: dict[str, Any] | None = None,
        z_scale: float = 1.0,
    ) -> Any:
        """Resolve a canonical airfoil spec to an asb.Airfoil with standard Selig coordinates,
        ``z_scale`` times as high."""
        name = airfoil_label(spec)
        # AeroSandbox generates NACA 4-digit sections analytically; keep that
        # native representation when no geometric shaping is requested.
        # Re-sampling it through Studio's display mesh perturbs the lower
        # trailing-edge endpoint and measurably changes the pitching moment
        # relative to a direct AeroSandbox model. NACA 5-digit sections use
        # Studio's generator, the same coordinates the geometry is built from.
        shaping_is_active = abs(z_scale - 1.0) >= 1e-6 or (
            isinstance(shaping, dict)
            and (
                abs(float(shaping.get("te_thickness", 0.0))) >= 1e-6
                or abs(float(shaping.get("thickness_scale", 1.0)) - 1.0) >= 1e-6
                or abs(float(shaping.get("camber_scale", 1.0)) - 1.0) >= 1e-6
            )
        )
        if isinstance(spec, str) and len(spec) == 4 and not shaping_is_active:
            return asb.Airfoil(f"naca{spec}")

        # 1. Sample 2D normalized coordinates of the spec
        raw_coords = sample_airfoil_points(spec)

        # 2. Apply airfoil shaping (TE blunting, thickness scale, camber scale) if present
        if isinstance(shaping, dict):
            te_thickness = float(shaping.get("te_thickness", 0.0))
            thickness_scale = float(shaping.get("thickness_scale", 1.0))
            camber_scale = float(shaping.get("camber_scale", 1.0))
            raw_coords = apply_airfoil_shaping(
                raw_coords,
                te_thickness=te_thickness,
                thickness_scale=thickness_scale,
                camber_scale=camber_scale,
            )

        # 3. Normalize to Selig format (Upper TE [x~1, y>=0] -> LE [x=min] -> Lower TE [x~1, y<=0])
        coords_arr = np.array([[float(x), float(z) * z_scale] for x, z in raw_coords], dtype=float)
        coords_arr = self._to_selig_format(coords_arr)

        # 4. Construct asb.Airfoil directly from 2D coordinates array
        return asb.Airfoil(name=name, coordinates=coords_arr)

    @staticmethod
    def _to_selig_format(coords: Any) -> Any:
        """Order airfoil coordinates as AeroSandbox expects: upper TE -> LE -> lower TE."""
        upper, lower = airfoil_surfaces([(float(x), float(z)) for x, z in coords])
        return np.array([*reversed(upper), *lower[1:]], dtype=float)
