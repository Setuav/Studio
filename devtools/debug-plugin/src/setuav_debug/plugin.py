"""Debug Plugin for Setuav Studio."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from setuav_studio.api import (
    ComponentTypeContribution,
    SceneContribution,
    StudioAPI,
    ToolbarContribution,
    ToolbarMenuItemContribution,
    ToolContribution,
)

from .components import (
    DEBUG_LAYER,
    TYPE_DEBUG_ARROW,
    TYPE_DEBUG_BOX,
    TYPE_DEBUG_CYLINDER,
    TYPE_DEBUG_LINE,
    TYPE_DEBUG_LOFT,
    TYPE_DEBUG_PLANE,
    TYPE_DEBUG_POINT,
    TYPE_DEBUG_RING,
    TYPE_DEBUG_TRIANGLE,
    ArrowComponent,
    BoxComponent,
    CylinderComponent,
    LineComponent,
    LoftComponent,
    PlaneComponent,
    PointComponent,
    RingComponent,
    TriangleComponent,
    add_debug_component,
    clear_debug_components,
    create_arrow_component,
    create_box_component,
    create_cylinder_component,
    create_line_component,
    create_loft_component,
    create_plane_component,
    create_point_component,
    create_ring_component,
    create_triangle_component,
    debug_envelope_types,
    debug_maker,
    debug_scene_objects,
    sync_debug_envelope,
)
from .probe import (
    ABOVE_BOX_ANCHOR,
    LOG_RESULT_ID,
    PROBE_KIND,
    component_nodes,
    derive_summary,
    log_result,
    menu_provider,
    project_nodes,
    upgrade_probe_log,
)
from .solver import SOLVER_ID_MOCK_GENERATOR, MockGeneratorSolver

if TYPE_CHECKING:
    from setuav_studio.ui.viewport import StudioViewport

logger = logging.getLogger(__name__)

TOOLBAR_ADD_PRIMITIVE_ID = "debug.toolbar.add_primitive"
TOOLBAR_MOCK_ANALYSIS_ID = "debug.toolbar.mock_analysis"
PANEL_ID_DEBUG = "debug:panel"

_MODELS: dict[str, Any] = {
    TYPE_DEBUG_BOX: BoxComponent,
    TYPE_DEBUG_CYLINDER: CylinderComponent,
    TYPE_DEBUG_RING: RingComponent,
    TYPE_DEBUG_PLANE: PlaneComponent,
    TYPE_DEBUG_LINE: LineComponent,
    TYPE_DEBUG_TRIANGLE: TriangleComponent,
    TYPE_DEBUG_LOFT: LoftComponent,
    TYPE_DEBUG_POINT: PointComponent,
    TYPE_DEBUG_ARROW: ArrowComponent,
}

_FACTORIES: dict[str, Any] = {
    TYPE_DEBUG_BOX: create_box_component,
    TYPE_DEBUG_CYLINDER: create_cylinder_component,
    TYPE_DEBUG_RING: create_ring_component,
    TYPE_DEBUG_PLANE: create_plane_component,
    TYPE_DEBUG_LINE: create_line_component,
    TYPE_DEBUG_TRIANGLE: create_triangle_component,
    TYPE_DEBUG_LOFT: create_loft_component,
    TYPE_DEBUG_POINT: create_point_component,
    TYPE_DEBUG_ARROW: create_arrow_component,
}

_NAMES_AND_ICONS: dict[str, tuple[str, str]] = {
    TYPE_DEBUG_BOX: ("Box", "cube"),
    TYPE_DEBUG_CYLINDER: ("Cylinder", "data--base"),
    TYPE_DEBUG_RING: ("Ring", "circle-dash"),
    TYPE_DEBUG_PLANE: ("Plane", "checkbox"),
    TYPE_DEBUG_LINE: ("Line", "move"),
    TYPE_DEBUG_TRIANGLE: ("Triangle", "draw"),
    TYPE_DEBUG_LOFT: ("Loft", "plane"),
    TYPE_DEBUG_POINT: ("Point", "hexagon--outline"),
    TYPE_DEBUG_ARROW: ("Arrow", "location--current"),
}


class DebugPlugin:
    """Uses every part of Studio's plugin API, to try and measure them."""

    id = "org.setuav.studio.debug"
    icons = "assets/icons"
    name = "Debug"
    version = "0.1.0"

    def __init__(self) -> None:
        self._api: StudioAPI | None = None
        self._component_type_ids: list[str] = []

    def activate(self, api: StudioAPI) -> None:
        """Register the primitives, the mock analysis and the probes; with a user
        interface also the panel, toolbar, probe page and settings page."""
        self._api = api
        self._register_component_types(api)
        api.register_solver(SOLVER_ID_MOCK_GENERATOR, MockGeneratorSolver)
        api.register_project_deriver(f"{self.id}.summary", derive_summary)
        api.register_project_upgrader(f"{self.id}.probe-log", upgrade_probe_log)
        api.register_attachment_anchor(ABOVE_BOX_ANCHOR)
        api.register_component_tree_provider(self.id, component_nodes)
        api.register_component_menu_provider(self.id, menu_provider(api))
        api.register_result_provider(
            f"{self.id}.log",
            lambda result_id: log_result(api.project) if result_id == LOG_RESULT_ID else None,
        )
        # Last: registering it redraws an open project's tree.
        api.register_scene_provider(SceneContribution(DEBUG_LAYER, "Debug", debug_scene_objects))
        api.register_project_tree_provider(self.id, project_nodes)
        api.derive_components()
        if api.has_ui:
            self._activate_ui(api)
        logger.info("DebugPlugin activated")

    def _activate_ui(self, api: StudioAPI) -> None:
        from setuav_studio.ui.api import SettingsPageContribution

        from .probe_page import DebugSettingsPage, ProbePage, apply_debug_settings

        self._register_panel(api)
        api.ui.register_kind_editor(PROBE_KIND, lambda selection: ProbePage(api, selection))
        api.ui.register_kind_icon(PROBE_KIND, "debug_panel")
        api.ui.register_settings_page(
            SettingsPageContribution(
                id=f"{self.id}.settings",
                title="Debug",
                factory=DebugSettingsPage,
                icon="debug_panel",
                apply=apply_debug_settings,
            )
        )
        self._register_toolbar_tools(api)

    def deactivate(self, api: StudioAPI) -> None:
        """Drop the reference; Studio undoes the registrations."""
        self._api = None
        logger.info("DebugPlugin deactivated")

    def _register_component_types(self, api: StudioAPI) -> None:
        """Register the primitive component types with their models."""
        self._component_type_ids = list(_MODELS)
        with_envelope = debug_envelope_types()
        for type_id, model in _MODELS.items():
            name, icon = _NAMES_AND_ICONS[type_id]
            api.register_component_type(
                ComponentTypeContribution(
                    id=type_id,
                    name=name,
                    icon=icon,
                    model=model,
                    derive=_derive_envelope if type_id in with_envelope else None,
                    category="Debug",
                    create=debug_maker(_FACTORIES[type_id]),
                )
            )

    # ------------------------------------------------------------------
    # Project & Viewport Synchronization
    # ------------------------------------------------------------------

    def _get_viewport(self) -> StudioViewport | None:
        """Get the StudioViewport instance, showing the panel if necessary."""
        if self._api is None:
            return None
        vp = self._api.ui.viewport
        if vp is None:
            self._api.ui.show_panel("studio:viewer-3d")
            vp = self._api.ui.viewport
        return vp

    def _add_component(self, type_id: str) -> None:
        """Add a primitive component to the active project and frame viewport."""
        if self._api is None:
            return
        comp = add_debug_component(self._api, type_id)
        if comp is not None:
            vp = self._get_viewport()
            if vp is not None:
                vp.fit_view()

    # ------------------------------------------------------------------
    # Toolbar Tools
    # ------------------------------------------------------------------

    def _register_toolbar_tools(self, api: StudioAPI) -> None:
        """Register debug component tools to the toolbar."""
        menu_items = (
            ToolbarMenuItemContribution(
                title="Box",
                callback=lambda: self._add_component(TYPE_DEBUG_BOX),
                icon="cube",
            ),
            ToolbarMenuItemContribution(
                title="Cylinder",
                callback=lambda: self._add_component(TYPE_DEBUG_CYLINDER),
                icon="data--base",
            ),
            ToolbarMenuItemContribution(
                title="Ring",
                callback=lambda: self._add_component(TYPE_DEBUG_RING),
                icon="circle-dash",
            ),
            ToolbarMenuItemContribution(
                title="Plane",
                callback=lambda: self._add_component(TYPE_DEBUG_PLANE),
                icon="checkbox",
            ),
            ToolbarMenuItemContribution(
                title="Line",
                callback=lambda: self._add_component(TYPE_DEBUG_LINE),
                icon="move",
            ),
            ToolbarMenuItemContribution(
                title="Triangle",
                callback=lambda: self._add_component(TYPE_DEBUG_TRIANGLE),
                icon="draw",
            ),
            ToolbarMenuItemContribution(
                title="Loft",
                callback=lambda: self._add_component(TYPE_DEBUG_LOFT),
                icon="plane",
            ),
            ToolbarMenuItemContribution(
                title="Point",
                callback=lambda: self._add_component(TYPE_DEBUG_POINT),
                icon="hexagon--outline",
            ),
            ToolbarMenuItemContribution(
                title="Arrow",
                callback=lambda: self._add_component(TYPE_DEBUG_ARROW),
                icon="location--current",
            ),
            ToolbarMenuItemContribution(
                title="Clear All",
                callback=lambda: clear_debug_components(api),
                icon="trash-can",
            ),
        )

        contribution = ToolbarContribution(
            id=TOOLBAR_ADD_PRIMITIVE_ID,
            title="Primitives",
            icon="cube",
            menu_items=menu_items,
            group="debug",
            order=10,
        )
        api.ui.register_toolbar_item(contribution)

        # Mock Analysis Toolbar & Menu Tools
        api.ui.register_toolbar_item(
            ToolbarContribution(
                id=TOOLBAR_MOCK_ANALYSIS_ID,
                title="Add Mock Analysis",
                callback=self._add_mock_analysis_config,
                icon="chart--line",
                group="debug",
                order=20,
            )
        )

        tool_panel = ToolContribution(
            title="Open Debug Panel",
            callback=lambda: api.ui.show_panel(PANEL_ID_DEBUG),
            group="Debug",
            icon="debug_panel",
        )
        api.ui.register_tool(tool_panel)

    # ------------------------------------------------------------------
    # Panel Registration
    # ------------------------------------------------------------------

    def _register_panel(self, api: StudioAPI) -> None:
        """Register the debug dock panel (hidden by default)."""
        from PySide6.QtCore import Qt

        from setuav_studio.ui.api import PanelContribution

        from .panel import DebugPanel

        api.ui.register_panel(
            PanelContribution(
                id=PANEL_ID_DEBUG,
                title="Debug",
                factory=lambda: DebugPanel(api),
                area=Qt.DockWidgetArea.RightDockWidgetArea,
                icon="debug_panel",
                default_visible=False,
            )
        )

    # ------------------------------------------------------------------
    # Mock analysis
    # ------------------------------------------------------------------

    def _add_mock_analysis_config(self) -> None:
        """Add a configurable mock analysis to the active project."""
        if self._api is None or self._api.project is None:
            if self._api is not None:
                self._api.show_status("Open or create a project first.", "warning", 3000)
            return

        from setuav_studio.solver import SolverConfig

        config = SolverConfig(
            solver_id=SOLVER_ID_MOCK_GENERATOR,
            name="Mock",
            parameters=MockGeneratorSolver.default_parameters(),
        )
        self._api.add_solver_config(config)
        self._api.show_status("Added Mock configuration.", "success", 3000)


def _derive_envelope(component: dict[str, Any], _components: Mapping[str, dict[str, Any]]) -> None:
    sync_debug_envelope(component)
