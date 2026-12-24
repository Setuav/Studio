"""Debug Plugin for Setuav Studio."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from setuav_studio.api import (
    Component,
    ComponentTypeContribution,
    SceneContribution,
    StudioAPI,
    ToolbarContribution,
    ToolbarMenuItemContribution,
    ToolContribution,
)

from .components import (
    DEBUG_LAYER,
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
    debug_scene_objects,
    new_primitive,
    sync_debug_envelope,
)
from .demo import add_demo_script
from .marker import (
    MARKER_KIND,
    MARKERS,
    PICK_MARKER,
    marker_scene_objects,
    marker_type,
)
from .outputs import MAKE_FILES, OUTPUT_SOLVERS, start_output
from .probe import (
    ABOVE_BOX_ANCHOR,
    PROBE_KIND,
    PROBE_LOG_KIND,
    component_nodes,
    derive_summary,
    menu_provider,
    project_nodes,
    upgrade_probe_log,
)
from .solver import (
    SOLVER_ID_MOCK_FLIGHT,
    SOLVER_ID_MOCK_GENERATOR,
    MockFlightSolver,
    MockGeneratorSolver,
)

if TYPE_CHECKING:
    from setuav_studio.scene import SceneObject
    from setuav_studio.ui.viewport import StudioViewport

logger = logging.getLogger(__name__)

TOOLBAR_ADD_PRIMITIVE_ID = "debug.toolbar.add_primitive"
TOOLBAR_MOCK_ANALYSIS_ID = "debug.toolbar.mock_analysis"
TOOLBAR_SAMPLE_OUTPUT_ID = "debug.toolbar.sample_output"
PANEL_ID_DEBUG = "debug:panel"

# The primitives: model, name, icon and mass of a new one in g, in the toolbar's order.
_PRIMITIVES: tuple[tuple[type[Component], str, str, float], ...] = (
    (BoxComponent, "Box", "cube", 50.0),
    (CylinderComponent, "Cylinder", "data--base", 40.0),
    (RingComponent, "Ring", "circle-dash", 10.0),
    (PlaneComponent, "Plane", "checkbox", 5.0),
    (LineComponent, "Line", "move", 1.0),
    (TriangleComponent, "Triangle", "draw", 3.0),
    (LoftComponent, "Loft", "plane", 150.0),
    (PointComponent, "Point", "hexagon--outline", 5.0),
    (ArrowComponent, "Arrow", "location--current", 5.0),
)


class DebugPlugin:
    """Uses every part of Studio's plugin API, to try and measure them."""

    id = "org.setuav.studio.debug"
    icons = "assets/icons"
    name = "Debug"
    version = "0.2.0"

    def __init__(self) -> None:
        self._api: StudioAPI | None = None

    def activate(self, api: StudioAPI) -> None:
        """Register the primitives, the markers, the mock analysis and the probes; with a user
        interface also the panel, toolbar, probe page and settings page."""
        self._api = api
        self._register_component_types(api)
        api.register_record_type(
            marker_type(tuple(model.COMPONENT_TYPE for model, *_ in _PRIMITIVES))
        )
        api.register_operation(PICK_MARKER)
        api.register_catalog(MARKERS)
        api.register_solver(SOLVER_ID_MOCK_GENERATOR, MockGeneratorSolver)
        api.register_solver(SOLVER_ID_MOCK_FLIGHT, MockFlightSolver)
        for solver_id, solver in OUTPUT_SOLVERS.items():
            api.register_solver(solver_id, solver, icon="document--export")
        api.register_operation(MAKE_FILES)
        api.register_project_deriver(f"{self.id}.summary", derive_summary)
        api.register_project_upgrades(self.id, [upgrade_probe_log])
        api.register_attachment_anchor(ABOVE_BOX_ANCHOR)
        api.register_component_tree_provider(self.id, component_nodes(api))
        api.register_component_menu_provider(self.id, menu_provider(api))
        # Last: registering it redraws an open project's tree.
        api.register_scene_provider(SceneContribution(DEBUG_LAYER, "Debug", _scene_objects))
        api.register_project_tree_provider(self.id, project_nodes)
        api.derive_components()
        if api.has_ui:
            self._activate_ui(api)
        logger.info("DebugPlugin activated")

    def _activate_ui(self, api: StudioAPI) -> None:
        from setuav_studio.ui.api import SettingsPageContribution, ToolContribution

        from .marker_page import MarkerPage
        from .probe_page import DebugSettingsPage, ProbeLogPage, ProbePage, apply_debug_settings

        self._register_panel(api)
        api.ui.register_kind_editor(MARKER_KIND, lambda selection: MarkerPage(api, selection))
        api.ui.register_kind_icon(MARKER_KIND, "location--current")
        api.ui.register_kind_editor(PROBE_KIND, lambda selection: ProbePage(api, selection))
        api.ui.register_kind_icon(PROBE_KIND, "debug_panel")
        api.ui.register_kind_editor(PROBE_LOG_KIND, lambda selection: ProbeLogPage(api, selection))
        api.ui.register_kind_icon(PROBE_LOG_KIND, "debug_panel")
        api.ui.register_settings_page(
            SettingsPageContribution(
                id=f"{self.id}.settings",
                title="Debug",
                factory=DebugSettingsPage,
                icon="debug_panel",
                apply=apply_debug_settings,
            )
        )
        api.ui.register_tool(
            ToolContribution(
                title="Add Demo Script",
                callback=lambda: add_demo_script(api),
                group="Debug",
                icon="script_new",
            )
        )
        self._register_toolbar_tools(api)

    def deactivate(self, api: StudioAPI) -> None:
        """Drop the reference; Studio undoes the registrations."""
        self._api = None
        logger.info("DebugPlugin deactivated")

    def _register_component_types(self, api: StudioAPI) -> None:
        """Register the primitive component types with their models."""
        for model, name, icon, mass in _PRIMITIVES:
            api.register_component_type(
                ComponentTypeContribution(
                    id=model.COMPONENT_TYPE,
                    name=name,
                    icon=icon,
                    model=model,
                    derive=_derive_envelope,
                    category="Debug",
                    create=lambda _project, _target, model=model, mass=mass: new_primitive(
                        model, mass
                    ),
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
            *(
                ToolbarMenuItemContribution(
                    title=name,
                    callback=lambda type_id=model.COMPONENT_TYPE: self._add_component(type_id),
                    icon=icon,
                )
                for model, name, icon, _mass in _PRIMITIVES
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
                menu_items=(
                    ToolbarMenuItemContribution(
                        title="Mock Analysis",
                        callback=self._add_mock_analysis,
                        icon="chart--line",
                    ),
                    ToolbarMenuItemContribution(
                        title="Mock Flight",
                        callback=self._add_mock_flight,
                        icon="chart--line",
                    ),
                ),
                icon="chart--line",
                group="debug",
                order=20,
            )
        )
        api.ui.register_toolbar_item(
            ToolbarContribution(
                id=TOOLBAR_SAMPLE_OUTPUT_ID,
                title="Sample Output",
                menu_items=(
                    ToolbarMenuItemContribution(
                        title="Make Output",
                        callback=lambda: start_output(api),
                        icon="document--export",
                    ),
                    ToolbarMenuItemContribution(
                        title="Make Output That Fails",
                        callback=lambda: start_output(api, fail=True),
                        icon="document--export",
                    ),
                ),
                icon="document--export",
                group="debug",
                order=30,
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

    def _add_mock_analysis(self) -> None:
        """Add a mock analysis to the active project."""
        if self._has_project():
            self._require_api().add_analysis(SOLVER_ID_MOCK_GENERATOR)

    def _add_mock_flight(self) -> None:
        """Add a mock flight on the result of the project's last mock analysis, one
        added with it if there is none."""
        if not self._has_project():
            return
        api = self._require_api()
        with api.transaction("Add Mock Flight"):
            assert api.project is not None
            data = [
                config
                for config in api.project.solver_configs.values()
                if config.solver_id == SOLVER_ID_MOCK_GENERATOR
            ] or [api.add_analysis(SOLVER_ID_MOCK_GENERATOR)]
            flight = api.add_analysis(SOLVER_ID_MOCK_FLIGHT)
            api.set_analysis_inputs(flight.config_id, {"data": data[-1].config_id})

    def _require_api(self) -> StudioAPI:
        assert self._api is not None, "the plugin is active"
        return self._api

    def _has_project(self) -> bool:
        api = self._require_api()
        if api.project is None:
            api.show_status("Open or create a project first.", "warning", 3000)
        return api.project is not None


def _scene_objects(project: Any) -> list[SceneObject]:
    return [*debug_scene_objects(project), *marker_scene_objects(project)]


def _derive_envelope(component: dict[str, Any], _components: Mapping[str, dict[str, Any]]) -> None:
    sync_debug_envelope(component)
