from collections.abc import Callable, Mapping
from typing import Any, ClassVar

from setuav_studio.api import (
    ComponentTypeContribution,
    SceneContribution,
    StudioAPI,
)

from .creation import AirframeCreationController
from .fields.boom import boom_fields, check_boom
from .fields.control_surface import check_control_surface, control_surface_fields
from .fields.fuselage import fuselage_fields
from .fields.lifting_surface import check_lifting_surface, lifting_surface_fields
from .fields.pod import pod_fields
from .fields.root_fairing import check_root_fairing, root_fairing_fields
from .fields.sections import check_section_profiles
from .fields.tip_cap import check_tip_cap, tip_cap_fields


class AirframeDesignPlugin:
    id = "org.setuav.studio.airframe_design"
    icons = "assets/icons"
    provides: ClassVar[dict[str, str]] = {"org.setuav.core": "1.0.0"}

    def __init__(self) -> None:
        self._api: StudioAPI | None = None
        self._creation_controller: AirframeCreationController | None = None

    def activate(self, api: StudioAPI) -> None:
        self._api = api
        from .upgrade import (
            upgrade_boom_lengths,
            upgrade_mirror_planes,
            upgrade_polygon_profiles,
            upgrade_root_fairings,
            upgrade_tip_caps,
        )

        api.register_project_upgrader(_TIP_CAP_TYPE, upgrade_tip_caps)
        api.register_project_upgrader(_BOOM_TYPE, upgrade_boom_lengths)
        api.register_project_upgrader(_ROOT_FAIRING_TYPE, upgrade_root_fairings)
        from .operations import OPERATIONS

        for operation in OPERATIONS:
            api.register_operation(operation)
        api.register_project_upgrader(_POLYGON_PROFILE_UPGRADE, upgrade_polygon_profiles)
        api.register_project_upgrader(_MIRROR_PLANE_UPGRADE, upgrade_mirror_planes)
        self._creation_controller = AirframeCreationController(api)
        if api.has_ui:
            for contribution in self._creation_controller.contributions():
                api.ui.register_toolbar_item(contribution)
        api.register_component_menu_provider(
            self.id,
            self._creation_controller.component_menu_items,
        )

        # Component Types (models, icons)
        from . import creators
        from .models import (
            BoomModel,
            ControlSurfaceModel,
            FuselageModel,
            LiftingSurfaceModel,
            PodModel,
            RootFairingModel,
            TipCapModel,
        )

        structural_targets = (
            _FUSELAGE_TYPE,
            _LIFTING_SURFACE_TYPE,
            _BOOM_TYPE,
            _POD_TYPE,
        )
        component_types = (
            ComponentTypeContribution(
                id=_FUSELAGE_TYPE,
                create=creators.new_fuselage,
                derive=_derive_fuselage,
                name="Fuselage",
                icon="geometry_add_fuselage",
                model=FuselageModel,
                category="Airframe Design",
                attachable_targets=(),
                fields=fuselage_fields,
                check=check_section_profiles,
            ),
            ComponentTypeContribution(
                id=_LIFTING_SURFACE_TYPE,
                create=creators.new_lifting_surface,
                derive=_derive_lifting_surface,
                name="Lifting Surface",
                icon="geometry_add_lifting_surface",
                model=LiftingSurfaceModel,
                category="Airframe Design",
                attachable_targets=structural_targets,
                describe=_describe_lifting_surface,
                mirrors=True,
                fields=lifting_surface_fields,
                check=check_lifting_surface,
            ),
            ComponentTypeContribution(
                id=_CONTROL_SURFACE_TYPE,
                create=creators.new_control_surface,
                derive=_derive_control_surface,
                name="Control Surface",
                icon="geometry_add_control_surface",
                model=ControlSurfaceModel,
                category="Airframe Design",
                subpart=True,
                describe=_describe_control_surface,
                fields=control_surface_fields,
                check=check_control_surface,
            ),
            ComponentTypeContribution(
                id=_ROOT_FAIRING_TYPE,
                create=creators.new_root_fairing,
                derive=_derive_wing_geometry_subpart,
                name="Root Extension",
                icon="geometry_add_root_fairing",
                model=RootFairingModel,
                category="Airframe Design",
                subpart=True,
                parameters_only=True,
                describe=_describe_root_fairing,
                fields=root_fairing_fields,
                check=check_root_fairing,
            ),
            ComponentTypeContribution(
                id=_TIP_CAP_TYPE,
                create=creators.new_tip_cap,
                derive=_derive_wing_geometry_subpart,
                name="Tip Cap",
                icon="geometry_add_winglet",
                model=TipCapModel,
                category="Airframe Design",
                subpart=True,
                parameters_only=True,
                describe=_describe_tip_cap,
                fields=tip_cap_fields,
                check=check_tip_cap,
            ),
            ComponentTypeContribution(
                id=_BOOM_TYPE,
                create=creators.new_boom,
                derive=_derive_envelope,
                name="Boom",
                icon="geometry_add_boom",
                model=BoomModel,
                category="Airframe Design",
                attachable_targets=structural_targets,
                describe=_describe_boom,
                mirrors=True,
                fields=boom_fields,
                check=check_boom,
            ),
            ComponentTypeContribution(
                id=_POD_TYPE,
                create=creators.new_pod,
                derive=_derive_pod,
                name="Pod",
                icon="geometry_add_pod",
                model=PodModel,
                category="Airframe Design",
                attachable_targets=structural_targets,
                describe=_describe_pod,
                mirrors=True,
                fields=pod_fields,
                check=check_section_profiles,
            ),
        )
        for contrib in component_types:
            api.register_component_type(contrib)
        if api.has_ui:
            for type_id, editor in _editors().items():
                api.ui.register_component_editor(
                    type_id, lambda component, editor=editor: editor(api, component)
                )

        # Geometry providers
        from .engine.boom_geometry import build_boom_geometry
        from .engine.fuselage_geometry import build_fuselage_geometry
        from .engine.lifting_surface_geometry import build_lifting_surface_geometry
        from .engine.pod_geometry import build_pod_geometry

        providers = {
            _FUSELAGE_TYPE: build_fuselage_geometry,
            _LIFTING_SURFACE_TYPE: build_lifting_surface_geometry,
            _BOOM_TYPE: build_boom_geometry,
            _POD_TYPE: build_pod_geometry,
        }

        # Attachment anchors contributed to core's Transform editor
        from .engine.anchor import airframe_anchor_contributions

        for anchor_contrib in airframe_anchor_contributions():
            api.register_attachment_anchor(anchor_contrib)

        api.derive_components()

        # The airframe's layer of the 3D Viewer, which Studio keeps up to date.
        from .engine.scene_objects import (
            GEOMETRY_LAYER,
            GEOMETRY_LAYER_NAME,
            airframe_scene_objects,
        )

        api.register_scene_provider(
            SceneContribution(
                GEOMETRY_LAYER,
                GEOMETRY_LAYER_NAME,
                lambda project: airframe_scene_objects(project, providers),
            )
        )

    def deactivate(self, api: StudioAPI) -> None:
        """Drop the references; Studio undoes the registrations."""
        self._creation_controller = None
        self._api = None


def _editors() -> dict[str, Callable[[StudioAPI, dict[str, Any]], Any]]:
    """The editor of each component type the plugin defines."""
    from .ui.editors.boom import BoomEditor
    from .ui.editors.control_surface import ControlSurfaceEditor
    from .ui.editors.fuselage import FuselageEditor
    from .ui.editors.lifting_surface import LiftingSurfaceEditor
    from .ui.editors.pod import PodEditor
    from .ui.editors.root_fairing import RootFairingEditor
    from .ui.editors.tip_cap import TipCapEditor

    return {
        _FUSELAGE_TYPE: FuselageEditor,
        _LIFTING_SURFACE_TYPE: LiftingSurfaceEditor,
        _CONTROL_SURFACE_TYPE: ControlSurfaceEditor,
        _ROOT_FAIRING_TYPE: RootFairingEditor,
        _TIP_CAP_TYPE: TipCapEditor,
        _BOOM_TYPE: BoomEditor,
        _POD_TYPE: PodEditor,
    }


def _describe_mirrored(name: str, component: dict[str, Any]) -> str:
    """``name``, with the plane the component mirrors across when it sets one."""
    from setuav_studio.model.mirror import own_plane

    plane = own_plane(component)
    return f"{name} (Mirror {plane})" if plane is not None else name


def _describe_lifting_surface(component: dict[str, Any]) -> str:
    return _describe_mirrored("Lifting Surface", component)


def _describe_control_surface(component: dict[str, Any]) -> str:
    kind = str(component["parameters"]["geometry"]["type"])
    return f"Control Surface ({kind.capitalize()})"


def _describe_root_fairing(component: dict[str, Any]) -> str:
    from .engine.lifting_surface_root_fairing import root_fairing_type

    try:
        kind = root_fairing_type(component["parameters"]["geometry"])
    except ValueError:
        kind = "fairing"
    labels = {
        "straight": "Straight",
        "continue_wing": "Continuous",
        "fairing": "Blend",
    }
    return f"Root Extension ({labels[kind]})"


def _describe_tip_cap(component: dict[str, Any]) -> str:
    tip_type = str(component["parameters"]["geometry"].get("type") or "")
    return f"Tip Cap ({tip_type.capitalize()})" if tip_type else "Tip Cap"


def _describe_boom(component: dict[str, Any]) -> str:
    return _describe_mirrored("Boom", component)


def _describe_pod(component: dict[str, Any]) -> str:
    return _describe_mirrored("Pod", component)


_FUSELAGE_TYPE = "org.setuav.core:fuselage"
_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"
_CONTROL_SURFACE_TYPE = "org.setuav.core:control-surface"
_ROOT_FAIRING_TYPE = "org.setuav.core:root-fairing"
_TIP_CAP_TYPE = "org.setuav.core:tip-cap"
_BOOM_TYPE = "org.setuav.core:boom"
_POD_TYPE = "org.setuav.core:pod"
# The project upgrader id of the polygon profiles given by their vertices.
_POLYGON_PROFILE_UPGRADE = "org.setuav.core:polygon-profile"
# The project upgrader id of the mirror planes of lifting surfaces, booms and pods.
_MIRROR_PLANE_UPGRADE = "org.setuav.core:mirror-plane"


def _derive_envelope(component: dict[str, Any], components: Mapping[str, dict[str, Any]]) -> None:
    from .engine.envelope import sync_component_envelope

    sync_component_envelope(component, components.get(str(component.get("attach_to"))))


def _sync_polygon_profiles(component: dict[str, Any]) -> None:
    """Rebuild the vertices of the component's polygon profiles from their sizes."""
    from .engine.polygon_profile import section_profiles, sync_polygon_vertices

    geometry = (component.get("parameters") or {}).get("geometry")
    if isinstance(geometry, dict):
        for profile in section_profiles(geometry):
            sync_polygon_vertices(profile)


def _derive_fuselage(component: dict[str, Any], components: Mapping[str, dict[str, Any]]) -> None:
    """Rebuild the polygon profiles, then derive the fuselage envelope."""
    _sync_polygon_profiles(component)
    _derive_envelope(component, components)


def _derive_pod(component: dict[str, Any], components: Mapping[str, dict[str, Any]]) -> None:
    """Rebuild the polygon profiles, then derive the pod envelope."""
    _sync_polygon_profiles(component)
    _derive_envelope(component, components)


def _child_wing_subpart(
    wing_id: str,
    components: Mapping[str, dict[str, Any]],
    subpart_type: str,
) -> dict[str, Any] | None:
    return next(
        (
            comp
            for comp in components.values()
            if comp.get("type") == subpart_type and str(comp.get("attach_to") or "") == wing_id
        ),
        None,
    )


def _sync_lifting_surface_envelope(
    surface: dict[str, Any],
    components: Mapping[str, dict[str, Any]],
) -> None:
    from .engine.anchor import spans_both_sides
    from .engine.envelope import sync_component_envelope
    from .engine.lifting_surface_root_fairing import resolve_parent_body

    wing_id = str(surface["id"])
    root_fairing = _child_wing_subpart(wing_id, components, _ROOT_FAIRING_TYPE)
    tip_cap = _child_wing_subpart(wing_id, components, _TIP_CAP_TYPE)
    body = resolve_parent_body(surface, components)
    sync_component_envelope(
        surface,
        root_fairing=root_fairing,
        tip_cap=tip_cap,
        parent_body=dict(body) if body is not None else None,
        symmetric=spans_both_sides(surface, components),
    )


def _derive_lifting_surface(
    component: dict[str, Any], components: Mapping[str, dict[str, Any]]
) -> None:
    """Build the profiles from the wing's sections, then derive its envelope."""
    from .engine.anchor import effective_wing_y_offset, spans_both_sides
    from .engine.lifting_surface_layout import derive_profiles

    geometry = component["parameters"]["geometry"]
    y_offset = effective_wing_y_offset(component, components)
    derive_profiles(geometry, symmetric=spans_both_sides(component, components), y_offset=y_offset)
    _sync_lifting_surface_envelope(component, components)


def _derive_wing_geometry_subpart(
    component: dict[str, Any], components: Mapping[str, dict[str, Any]]
) -> None:
    """Refresh parent wing envelope; geometry-only subparts hold no independent envelope."""
    component.pop("envelope", None)
    surface = components.get(str(component.get("attach_to")))
    if surface is not None and surface.get("type") == _LIFTING_SURFACE_TYPE:
        _sync_lifting_surface_envelope(surface, components)


def _derive_control_surface(
    component: dict[str, Any], components: Mapping[str, dict[str, Any]]
) -> None:
    """Size the control surface on its lifting surface, then derive its envelope."""
    from .engine.control_surface_geometry import surface_span_info, sync_sizing_values

    surface = components.get(str(component.get("attach_to")))
    if surface is not None and surface.get("type") == _LIFTING_SURFACE_TYPE:
        profiles = surface["parameters"]["geometry"]["profiles"]
        semi_span, root_chord, _tip_chord, _area = surface_span_info(profiles)
        sync_sizing_values(
            component["parameters"]["geometry"], semi_span, root_chord, profiles=profiles
        )
    _derive_envelope(component, components)
