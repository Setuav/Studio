from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QApplication, QWidget

from setuav_studio.api.events import StudioEvents
from setuav_studio.api.native import POINT_MASS_TYPE
from setuav_studio.ui.api import PanelContribution
from setuav_studio.ui.editor.component import BaseComponentEditor
from setuav_studio.ui.launch import run_analysis
from setuav_studio.ui.panels.project_explorer import ProjectExplorerPanel
from setuav_studio.ui.panels.project_explorer.dialog_actions import (
    new_script_action,
    save_script_as_action,
    selected_script,
)
from setuav_studio.ui.panels.properties import PropertiesPanel
from setuav_studio.ui.shell.project_controller import keep_typed_text

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

translate = QCoreApplication.translate


def _on_add_constant_triggered(api: StudioAPI) -> None:
    from setuav_studio.ui.panels.project_explorer.dialog_actions import (
        add_parameter_action,
    )

    add_parameter_action(api, is_constant=True)


def _on_add_constraint_triggered(api: StudioAPI) -> None:
    from setuav_studio.ui.panels.project_explorer.dialog_actions import (
        add_constraint_action,
    )

    add_constraint_action(api)


def _on_save_script_as_triggered(api: StudioAPI) -> None:
    script = selected_script(api)
    if script is not None:
        save_script_as_action(api, script, QApplication.activeWindow())


def _can_open_expression_assistant(api: StudioAPI) -> bool:
    if not api.can_edit_project:
        return False
    from setuav_studio.ui.widget.table import ExpressionFocusTracker

    return ExpressionFocusTracker.has_active_editor()


def _on_open_expression_assistant(api: StudioAPI) -> None:
    from setuav_studio.ui.widget.table import ExpressionFocusTracker

    editor = ExpressionFocusTracker.get_active_editor()
    if editor is not None:
        editor.open_assistant()
    else:
        from PySide6.QtWidgets import QApplication

        from setuav_studio.ui.dialog.expression_dialog import AdvancedExpressionDialog

        dlg = AdvancedExpressionDialog(
            api=api,
            initial_expression="",
            title=translate("native_registrations", "Formula Assistant"),
            is_boolean_constraint=False,
            parent=QApplication.activeWindow(),
        )
        dlg.exec()


def _on_run_analysis_triggered(api: StudioAPI) -> None:
    keep_typed_text()
    run_analysis(api)


def _on_run_script_triggered(api: StudioAPI) -> None:
    keep_typed_text()
    api.publish(StudioEvents.SCRIPT_RUN_ASKED, selected_script(api))


def _on_add_point_mass_triggered(api: StudioAPI) -> None:
    """Add a point mass at the vehicle origin and select it."""
    if api.can_edit_project:
        api.set_selection(api.add_component(POINT_MASS_TYPE))


def register_native_contributions(api: StudioAPI) -> None:
    """Register built-in native panels, tree providers, and kind editors into the StudioAPI."""
    from setuav_studio.api import ToolbarContribution
    from setuav_studio.ui.viewport import StudioViewport

    # 1. Native Panels
    api.ui.register_panel(
        PanelContribution(
            id="studio:project-explorer",
            title=translate("native_registrations", "Project Explorer"),
            factory=lambda: ProjectExplorerPanel(api),
            area=Qt.DockWidgetArea.LeftDockWidgetArea,
            icon="tree-view--alt",
        )
    )
    api.ui.register_panel(
        PanelContribution(
            id="studio:viewer-3d",
            title=translate("native_registrations", "3D Viewer"),
            factory=lambda: StudioViewport(api=api),
            icon="viewer_3d",
            central=True,
        )
    )
    api.ui.register_panel(
        PanelContribution(
            id="studio:properties",
            title=translate("native_registrations", "Properties"),
            factory=lambda: PropertiesPanel(api),
            area=Qt.DockWidgetArea.RightDockWidgetArea,
            icon="settings--adjust",
        )
    )

    # 2. Native Toolbar Contributions
    api.ui.register_toolbar_item(
        ToolbarContribution(
            id="org.setuav.studio.toolbar.add_constant",
            title=translate("native_registrations", "Add Constant"),
            callback=lambda: _on_add_constant_triggered(api),
            icon="constant",
            enabled_when=lambda: api.can_edit_project,
            group="parameters",
            order=10,
        )
    )
    api.ui.register_toolbar_item(
        ToolbarContribution(
            id="org.setuav.studio.toolbar.expression_assistant",
            title=translate("native_registrations", "Formula Assistant"),
            callback=lambda: _on_open_expression_assistant(api),
            icon="formula",
            enabled_when=lambda: _can_open_expression_assistant(api),
            group="parameters",
            order=15,
        )
    )
    api.ui.register_toolbar_item(
        ToolbarContribution(
            id="org.setuav.studio.toolbar.add_constraint",
            title=translate("native_registrations", "Add Constraint"),
            callback=lambda: _on_add_constraint_triggered(api),
            icon="constraint",
            enabled_when=lambda: api.can_edit_project,
            group="parameters",
            order=20,
        )
    )
    api.ui.register_toolbar_item(
        ToolbarContribution(
            id="org.setuav.studio.toolbar.add_point_mass",
            title=translate("native_registrations", "Add Point Mass"),
            callback=lambda: _on_add_point_mass_triggered(api),
            icon="point_mass",
            enabled_when=lambda: api.can_edit_project,
            group="model",
            order=170,
        )
    )
    api.ui.register_toolbar_item(
        ToolbarContribution(
            id="org.setuav.studio.toolbar.run_analysis",
            title=translate("native_registrations", "Run Analysis"),
            callback=lambda: _on_run_analysis_triggered(api),
            icon="run_analysis",
            group="analysis",
            order=290,
        )
    )

    api.ui.register_toolbar_item(
        ToolbarContribution(
            id="org.setuav.studio.toolbar.new_script",
            title=translate("native_registrations", "New Script"),
            callback=lambda: new_script_action(api),
            icon="script_new",
            enabled_when=lambda: api.can_edit_project,
            group="scripts",
            order=300,
        )
    )
    api.ui.register_toolbar_item(
        ToolbarContribution(
            id="org.setuav.studio.toolbar.run_script",
            title=translate("native_registrations", "Run Script"),
            callback=lambda: _on_run_script_triggered(api),
            icon="script_run",
            enabled_when=lambda: api.can_edit_project and selected_script(api) is not None,
            group="scripts",
            order=301,
        )
    )
    api.ui.register_toolbar_item(
        ToolbarContribution(
            id="org.setuav.studio.toolbar.save_script_as",
            title=translate("native_registrations", "Save Script As…"),
            callback=lambda: _on_save_script_as_triggered(api),
            icon="script_save",
            enabled_when=lambda: selected_script(api) is not None,
            group="scripts",
            order=302,
        )
    )


def register_native_editors(api: StudioAPI) -> None:
    """Register the point mass editor and the fallback editors of the standard kinds,
    leaving any a plugin registered first in place."""
    from setuav_studio.ui.editor import (
        AnalysisPlotPropertyEditor,
        AnalysisTablePropertyEditor,
        ConstraintPropertyEditor,
        OutputPropertyEditor,
        OutputResultPropertyEditor,
        ParameterPropertyEditor,
        ScriptPropertyEditor,
        SolverConfigPropertyEditor,
        VehicleSummaryEditor,
    )

    def owner_editor(selection: dict[str, Any]) -> QWidget:
        """The editor of what the selected Tables or Plots are of: an output's step, an
        analysis or a script."""
        if "output_id" in selection:
            return OutputResultPropertyEditor(api, selection)
        owner = selection["config_id"]
        if api.project is not None and owner in api.project.solver_configs:
            return SolverConfigPropertyEditor(api, selection)
        return ScriptPropertyEditor(api, {"id": owner})

    defaults = {
        "vehicle": lambda _selection: VehicleSummaryEditor(api),
        "parameter": lambda selection: ParameterPropertyEditor(api, selection),
        "constraint": lambda selection: ConstraintPropertyEditor(api, selection),
        "analysis_config": lambda selection: SolverConfigPropertyEditor(api, selection),
        "analysis_plot": lambda selection: AnalysisPlotPropertyEditor(api, selection),
        "analysis_table": lambda selection: AnalysisTablePropertyEditor(api, selection),
        "analysis_plots_group": owner_editor,
        "analysis_tables_group": owner_editor,
        "script": lambda selection: ScriptPropertyEditor(api, selection),
        "output": lambda selection: OutputPropertyEditor(api, selection),
        "output_result": lambda selection: OutputResultPropertyEditor(api, selection),
    }
    for kind, factory in defaults.items():
        if not api.ui.has_kind_editor(kind):
            api.ui.register_kind_editor(kind, factory)
    if not api.ui.has_component_editor(POINT_MASS_TYPE):
        api.ui.register_component_editor(
            POINT_MASS_TYPE, lambda component: BaseComponentEditor(api, component)
        )
