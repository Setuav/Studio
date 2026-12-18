from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from setuav_studio.api import (
    ComponentTypeContribution,
    StudioAPI,
)

from .creation import AirframeCreationController

if TYPE_CHECKING:
    from .ui.scene_controller import AirframeSceneController


class AirframeDesignPlugin:
    id = "org.setuav.studio.airframe_design"
    provides: ClassVar[dict[str, str]] = {"org.setuav.core": "1.0.0"}

    def __init__(self) -> None:
        self._api: StudioAPI | None = None
        self._providers: dict[str, Any] = {}
        self._scene_controller: AirframeSceneController | None = None
        self._unsubscribers: list[Callable[[], None]] = []
        self._component_types: list[ComponentTypeContribution] = []
        self._anchor_ids: list[str] = []
        self._creation_controller: AirframeCreationController | None = None

    def activate(self, api: StudioAPI) -> None:
        if api.has_ui:
            from setuav_studio.ui.style.icons import register_plugin_icons

            register_plugin_icons(
                "org.setuav.studio.airframe_design", Path(__file__).parent / "assets" / "icons"
            )
        self._api = api
        from .upgrade import upgrade_polygon_profiles, upgrade_tip_caps

        api.register_project_upgrader(_TIP_CAP_TYPE, upgrade_tip_caps)
        api.register_project_upgrader(_POLYGON_PROFILE_UPGRADE, upgrade_polygon_profiles)
        self._creation_controller = AirframeCreationController(api)
        if api.has_ui:
            for contribution in self._creation_controller.contributions():
                api.ui.register_toolbar_item(contribution)
        api.register_component_menu_provider(
            self.id,
            self._creation_controller.component_menu_items,
        )

        # Component Types (models, icons)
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
        self._component_types = [
            ComponentTypeContribution(
                id=_FUSELAGE_TYPE,
                name="Fuselage",
                icon="geometry_add_fuselage",
                model=FuselageModel,
                category="Airframe Design",
                attachable_targets=(),
            ),
            ComponentTypeContribution(
                id=_LIFTING_SURFACE_TYPE,
                name="Lifting Surface",
                icon="geometry_add_lifting_surface",
                model=LiftingSurfaceModel,
                category="Airframe Design",
                attachable_targets=structural_targets,
                describe=_describe_lifting_surface,
            ),
            ComponentTypeContribution(
                id=_CONTROL_SURFACE_TYPE,
                name="Control Surface",
                icon="geometry_add_control_surface",
                model=ControlSurfaceModel,
                category="Airframe Design",
                subpart=True,
                describe=_describe_control_surface,
            ),
            ComponentTypeContribution(
                id=_ROOT_FAIRING_TYPE,
                name="Root Extension",
                icon="geometry_add_root_fairing",
                model=RootFairingModel,
                category="Airframe Design",
                subpart=True,
                parameters_only=True,
                describe=_describe_root_fairing,
            ),
            ComponentTypeContribution(
                id=_TIP_CAP_TYPE,
                name="Tip Cap",
                icon="geometry_add_winglet",
                model=TipCapModel,
                category="Airframe Design",
                subpart=True,
                parameters_only=True,
                describe=_describe_tip_cap,
            ),
            ComponentTypeContribution(
                id=_BOOM_TYPE,
                name="Boom",
                icon="geometry_add_boom",
                model=BoomModel,
                category="Airframe Design",
                attachable_targets=structural_targets,
                describe=_describe_boom,
            ),
            ComponentTypeContribution(
                id=_POD_TYPE,
                name="Pod",
                icon="geometry_add_pod",
                model=PodModel,
                category="Airframe Design",
                attachable_targets=structural_targets,
                describe=_describe_pod,
            ),
        ]
        for contrib in self._component_types:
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

        self._providers = {
            _FUSELAGE_TYPE: build_fuselage_geometry,
            _LIFTING_SURFACE_TYPE: build_lifting_surface_geometry,
            _BOOM_TYPE: build_boom_geometry,
            _POD_TYPE: build_pod_geometry,
        }

        # Central Viewport Synchronization
        if api.has_ui:
            from .ui.scene_controller import AirframeSceneController

            self._scene_controller = AirframeSceneController(api, self._providers)
            self._unsubscribers.append(
                api.on_project_changed(self._scene_controller.on_project_changed)
            )
            self._unsubscribers.append(
                api.on_project_content_changed(self._scene_controller.on_project_content_changed)
            )
            if api.project is not None:
                self._scene_controller.sync(api.project)

        # Attachment anchors contributed to core's Transform editor
        from .engine.anchor import airframe_anchor_contributions

        self._anchor_ids = []
        for anchor_contrib in airframe_anchor_contributions():
            api.register_attachment_anchor(anchor_contrib)
            self._anchor_ids.append(anchor_contrib.id)

        # Data derived from each geometry component's parameters
        api.register_component_deriver(_FUSELAGE_TYPE, _derive_fuselage)
        api.register_component_deriver(_LIFTING_SURFACE_TYPE, _derive_lifting_surface)
        api.register_component_deriver(_CONTROL_SURFACE_TYPE, _derive_control_surface)
        api.register_component_deriver(_ROOT_FAIRING_TYPE, _derive_wing_geometry_subpart)
        api.register_component_deriver(_TIP_CAP_TYPE, _derive_wing_geometry_subpart)
        api.register_component_deriver(_BOOM_TYPE, _derive_boom)
        api.register_component_deriver(_POD_TYPE, _derive_pod)
        api.derive_components()

    def deactivate(self, api: StudioAPI) -> None:
        if self._creation_controller is not None:
            api.unregister_component_menu_provider(self.id)
            if api.has_ui:
                for contribution_id in self._creation_controller.toolbar_ids:
                    api.ui.unregister_toolbar_item(contribution_id)
            self._creation_controller = None
        for contrib in self._component_types:
            api.unregister_component_type(contrib.id)
            if api.has_ui:
                api.ui.unregister_component_editor(contrib.id)
        self._component_types = []
        for anchor_id in self._anchor_ids:
            api.unregister_attachment_anchor(anchor_id)
        self._anchor_ids = []
        self._providers = {}
        if self._scene_controller is not None:
            self._scene_controller.dispose()
            self._scene_controller = None
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers = []
        self._api = None
        for type_id in _GEOMETRY_TYPES:
            api.unregister_component_deriver(type_id)
        api.unregister_project_upgrader(_TIP_CAP_TYPE)
        api.unregister_project_upgrader(_POLYGON_PROFILE_UPGRADE)
        if api.has_ui:
            from setuav_studio.ui.style.icons import unregister_plugin_icons

            unregister_plugin_icons("org.setuav.studio.airframe_design")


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


def _describe_lifting_surface(component: dict[str, Any]) -> str:
    bilateral = component["parameters"]["geometry"].get("mirror") is True
    return "Lifting Surface (Bilateral)" if bilateral else "Lifting Surface"


def _describe_control_surface(component: dict[str, Any]) -> str:
    kind = str(component["parameters"]["geometry"]["type"])
    return f"Control Surface ({kind.capitalize()})"


def _describe_root_fairing(component: dict[str, Any]) -> str:
    from .engine.lifting_surface_root_fairing import normalize_root_fairing_type

    try:
        kind = normalize_root_fairing_type(
            component["parameters"]["geometry"].get("type", "fairing")
        )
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
    bilateral = component["parameters"]["geometry"].get("mirror") is True
    return "Boom (Bilateral)" if bilateral else "Boom"


def _describe_pod(component: dict[str, Any]) -> str:
    bilateral = component["parameters"]["geometry"].get("mirror") is True
    return "Pod (Bilateral)" if bilateral else "Pod"


_FUSELAGE_TYPE = "org.setuav.core:fuselage"
_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"
_CONTROL_SURFACE_TYPE = "org.setuav.core:control-surface"
_ROOT_FAIRING_TYPE = "org.setuav.core:root-fairing"
_TIP_CAP_TYPE = "org.setuav.core:tip-cap"
_BOOM_TYPE = "org.setuav.core:boom"
_POD_TYPE = "org.setuav.core:pod"
# The project upgrader id of the polygon profiles given by their vertices.
_POLYGON_PROFILE_UPGRADE = "org.setuav.core:polygon-profile"
_GEOMETRY_TYPES = (
    _FUSELAGE_TYPE,
    _LIFTING_SURFACE_TYPE,
    _CONTROL_SURFACE_TYPE,
    _ROOT_FAIRING_TYPE,
    _TIP_CAP_TYPE,
    _BOOM_TYPE,
    _POD_TYPE,
)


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


def _derive_boom(component: dict[str, Any], components: Mapping[str, dict[str, Any]]) -> None:
    """Sync follow-parent symmetry, then derive the boom envelope."""
    from .engine.anchor import resolve_symmetry

    resolve_symmetry(component, components)
    _derive_envelope(component, components)


def _derive_pod(component: dict[str, Any], components: Mapping[str, dict[str, Any]]) -> None:
    """Sync follow-parent symmetry, rebuild the polygon profiles, then derive the pod
    envelope."""
    from .engine.anchor import resolve_symmetry

    resolve_symmetry(component, components)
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
    )


def _derive_lifting_surface(
    component: dict[str, Any], components: Mapping[str, dict[str, Any]]
) -> None:
    """Build the profiles from the wing's sections, then derive its envelope."""
    from .engine.anchor import effective_wing_y_offset
    from .engine.lifting_surface_layout import derive_profiles

    geometry = component["parameters"]["geometry"]
    y_offset = effective_wing_y_offset(component, components)
    derive_profiles(geometry, symmetric=geometry.get("mirror") is True, y_offset=y_offset)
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
