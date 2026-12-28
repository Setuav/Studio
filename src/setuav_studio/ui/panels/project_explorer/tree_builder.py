from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QTreeWidgetItem

from setuav_studio.model.expression import ExpressionEvaluator
from setuav_studio.project.scripts import is_registered, name_of
from setuav_studio.ui.language import shown
from setuav_studio.ui.panels.project_explorer.style import (
    format_component_name,
    format_component_type,
)
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.style.theme import status_color

# Selection of the vehicle node, which lists every component and shows their summary.
VEHICLE_SELECTION: dict[str, str] = {"kind": "vehicle", "id": "project:vehicle", "name": "Vehicle"}

if TYPE_CHECKING:
    from setuav_studio.api import (
        ProjectTreeNodeContribution,
        StudioAPI,
    )
    from setuav_studio.project import ProjectDocument
    from setuav_studio.solver.results import SolverResult
    from setuav_studio.ui.panels.project_explorer.tree import ProjectExplorer

translate = QCoreApplication.translate


class ProjectTreeBuilder:
    """Builds and populates the project explorer tree items from project data."""

    def __init__(self, tree: ProjectExplorer, api: StudioAPI) -> None:
        self._tree = tree
        self._api = api

    def rebuild_project(
        self,
        project: ProjectDocument,
        *,
        preserve_expansion: bool = True,
    ) -> None:
        selection_id = self._tree._selected_id()
        expanded_state = self._capture_expansion_state() if preserve_expansion else None
        fresh_selection: dict[str, Any] | None = None
        self._tree.blockSignals(True)
        try:
            self.reset_project_tree()
            top_level = self._tree.invisibleRootItem()
            vehicle_item = self.create_vehicle_item(top_level)
            components = self.project_elements(project)
            self.create_component_items(components, not self._api.can_edit_project)
            self.attach_component_items(vehicle_item, components)
            self.create_parameters_group(top_level, project)
            self.create_constraints_group(top_level, project)
            self.create_analysis_configs_group(top_level, project)
            self.create_outputs_group(top_level)
            self.create_scripts_group(top_level, project)
            for contribution in self._api.project_tree_nodes(project):
                self.append_project_contribution(top_level, contribution)
            self._apply_expansion_state(expanded_state)
            fresh_selection = self._tree._restore_tree_selection(selection_id)
        finally:
            self._tree.blockSignals(False)

        if (
            selection_id
            and fresh_selection is not None
            and self._api.current_selection is not fresh_selection
        ):
            self._api.set_selection(fresh_selection)

    def _item_key(self, item: QTreeWidgetItem) -> str | None:
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(key, str) and key:
            return key
        element = self._tree._element_map.get(item)
        if isinstance(element, dict):
            element_id = element.get("id")
            if isinstance(element_id, str) and element_id:
                return element_id
        return None

    def _capture_expansion_state(self) -> dict[str, bool]:
        state: dict[str, bool] = {}

        def visit(parent: QTreeWidgetItem) -> None:
            for index in range(parent.childCount()):
                child = parent.child(index)
                assert child is not None
                if child.childCount() > 0:
                    key = self._item_key(child)
                    if key is not None:
                        state[key] = child.isExpanded()
                    visit(child)

        visit(self._tree.invisibleRootItem())
        return state

    def _default_expanded(self, item: QTreeWidgetItem) -> bool:
        element = self._tree._element_map.get(item)
        return not (
            isinstance(element, dict)
            and element.get("kind")
            in (
                "analysis_tables_group",
                "analysis_plots_group",
            )
        )

    def _apply_expansion_state(self, expanded_state: dict[str, bool] | None) -> None:
        def apply(parent: QTreeWidgetItem) -> None:
            for index in range(parent.childCount()):
                child = parent.child(index)
                assert child is not None
                if child.childCount() > 0:
                    key = self._item_key(child)
                    if expanded_state is not None and key is not None and key in expanded_state:
                        child.setExpanded(expanded_state[key])
                    else:
                        child.setExpanded(self._default_expanded(child))
                    apply(child)

        apply(self._tree.invisibleRootItem())

    def reset_project_tree(self) -> None:
        self._tree.clear()
        self._tree._item_map.clear()
        self._tree._element_map.clear()
        self._tree._vehicle_item = None
        self._tree._parameters_group_item = None
        self._tree._constraints_group_item = None
        self._tree._analysis_group_item = None
        self._tree._scripts_group_item = None
        self._tree._virtual_items.clear()
        self._tree._project_contributions.clear()
        self._tree._component_contributions.clear()

    def create_vehicle_item(self, top_level: QTreeWidgetItem) -> QTreeWidgetItem:
        item = QTreeWidgetItem([translate("ProjectTreeBuilder", "Vehicle")])
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        item.setIcon(0, get_icon("vehicle"))
        item.setToolTip(
            0, translate("ProjectTreeBuilder", "Vehicle: every component of the project")
        )
        self._tree._element_map[item] = dict(VEHICLE_SELECTION)
        self._tree._item_map[VEHICLE_SELECTION["id"]] = item
        self._tree._vehicle_item = item
        top_level.addChild(item)
        return item

    @staticmethod
    def project_elements(
        project: ProjectDocument,
    ) -> list[dict[str, Any]]:
        components = project.data.get("components", [])
        return [item for item in components if isinstance(item, dict)]

    def create_parameters_group(
        self,
        top_level: QTreeWidgetItem,
        project: ProjectDocument,
    ) -> None:
        raw_params = project.data.get("parameters", {})
        constants: dict[str, Any] = {}
        equations: dict[str, Any] = {}

        for k, v in raw_params.items():
            raw_val = v.get("value") if isinstance(v, dict) and "value" in v else v
            if ExpressionEvaluator.is_expression(raw_val):
                equations[k] = v
            else:
                constants[k] = v

        # 1. Constants Group (if any exist)
        if constants:
            const_group = QTreeWidgetItem([translate("ProjectTreeBuilder", "Constants")])
            const_group.setIcon(0, get_icon("constant"))
            const_group.setToolTip(0, translate("ProjectTreeBuilder", "Constants"))
            const_group.setData(0, Qt.ItemDataRole.UserRole, "group:constants")
            self._tree._parameters_group_item = const_group
            top_level.addChild(const_group)

            from setuav_studio.units import get_quantity_for_unit, get_unit_manager

            um = get_unit_manager()
            for k, v in constants.items():
                item = QTreeWidgetItem([str(k)])
                item.setIcon(0, get_icon("constant"))
                if isinstance(v, dict):
                    raw_val = v.get("value", "")
                    qty = str(v.get("quantity") or "")
                    legacy_unit = str(v.get("unit") or "")
                    if not qty and legacy_unit:
                        qty = get_quantity_for_unit(legacy_unit) or ""
                    if qty and isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
                        number = um.format_result(um.to_display(float(raw_val), qty))
                        val_disp = f"{number} {um.get_unit_symbol(qty)}".rstrip()
                    elif legacy_unit:
                        val_disp = f"{raw_val} {legacy_unit}"
                    else:
                        val_disp = str(raw_val)
                else:
                    val_disp = str(v)
                item.setToolTip(
                    0,
                    translate("ProjectTreeBuilder", "Constant: {name}\nValue: {value}").format(
                        name=k, value=val_disp
                    ),
                )
                param_payload = {"kind": "parameter", "id": f"param_{k}", "key": k, "value": v}
                self._tree._element_map[item] = param_payload
                self._tree._item_map[f"param_{k}"] = item
                if project.modified and self._tree._saved_parameters.get(k) != v:
                    item.setForeground(0, QBrush(QColor(status_color("warning"))))
                const_group.addChild(item)

        # 2. Equations Group (if any exist)
        if equations:
            eq_group = QTreeWidgetItem([translate("ProjectTreeBuilder", "Equations")])
            eq_group.setIcon(0, get_icon("equation"))
            eq_group.setToolTip(0, translate("ProjectTreeBuilder", "Formulas"))
            eq_group.setData(0, Qt.ItemDataRole.UserRole, "group:equations")
            top_level.addChild(eq_group)

            for k, v in equations.items():
                item = QTreeWidgetItem([str(k)])
                item.setIcon(0, get_icon("equation"))
                raw_val = v.get("value") if isinstance(v, dict) and "value" in v else v
                item.setToolTip(
                    0,
                    translate("ProjectTreeBuilder", "Equation: {name}\nFormula: {formula}").format(
                        name=k, formula=raw_val
                    ),
                )
                param_payload = {"kind": "parameter", "id": f"param_{k}", "key": k, "value": v}
                self._tree._element_map[item] = param_payload
                self._tree._item_map[f"param_{k}"] = item
                if project.modified and self._tree._saved_parameters.get(k) != v:
                    item.setForeground(0, QBrush(QColor(status_color("warning"))))
                eq_group.addChild(item)

    def create_constraints_group(
        self,
        top_level: QTreeWidgetItem,
        project: ProjectDocument,
    ) -> None:
        from setuav_studio.model.constraint import constraint_records

        constraints = constraint_records(project.data)
        if not constraints:
            return

        constraint_group = QTreeWidgetItem([translate("ProjectTreeBuilder", "Constraints")])
        constraint_group.setIcon(0, get_icon("constraint"))
        constraint_group.setToolTip(0, translate("ProjectTreeBuilder", "Constraints"))
        constraint_group.setData(0, Qt.ItemDataRole.UserRole, "group:constraints")
        self._tree._constraints_group_item = constraint_group
        top_level.addChild(constraint_group)

        for record in constraints:
            cid = str(record.get("id") or "")
            name = str(record.get("name") or cid)
            rule = record.get("parameters")
            rule = rule if isinstance(rule, dict) else {}
            expr = str(rule.get("expression") or "")

            item = QTreeWidgetItem([name])
            item.setIcon(0, get_icon("constraint"))
            item.setToolTip(
                0,
                translate(
                    "ProjectTreeBuilder", "Constraint: {name}\nExpression: {expression}"
                ).format(name=name, expression=expr)
                if expr
                else translate("ProjectTreeBuilder", "Constraint: {name}").format(name=name),
            )
            self._tree._element_map[item] = {
                "kind": "constraint",
                "id": cid,
                "name": name,
                "enabled": bool(rule.get("enabled", True)),
            }
            self._tree._item_map[cid] = item
            if project.modified and self._tree._saved_records.get(cid) != record:
                item.setForeground(0, QBrush(QColor(status_color("warning"))))
            constraint_group.addChild(item)

    def create_analysis_configs_group(
        self,
        top_level: QTreeWidgetItem,
        project: ProjectDocument,
    ) -> None:
        configs = project.solver_configs
        if not configs:
            return

        analysis_group = QTreeWidgetItem([translate("ProjectTreeBuilder", "Analyses")])
        analysis_group.setIcon(0, get_icon("run_analysis"))
        analysis_group.setToolTip(0, translate("ProjectTreeBuilder", "Analysis Configurations"))
        analysis_group.setData(0, Qt.ItemDataRole.UserRole, "group:analyses")
        self._tree._analysis_group_item = analysis_group
        top_level.addChild(analysis_group)

        for cid, config in configs.items():
            name = config.name or translate("ProjectTreeBuilder", "New Analysis")
            item = QTreeWidgetItem([name])
            item.setIcon(0, get_icon(self._api.solver_icon(config.solver_id)))
            item.setToolTip(
                0,
                translate("ProjectTreeBuilder", "Analysis: {name}\nSolver: {solver}").format(
                    name=name, solver=config.solver_id
                ),
            )
            if self._api.can_edit_project:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            else:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)

            # Check if a SolverResult exists for this config
            matching_results = project.results_of_config(cid)
            res = matching_results[-1] if matching_results else None

            payload = {
                "kind": "analysis_config",
                "id": cid,
                "config_id": cid,
                "solver_id": config.solver_id,
                "result_id": res.id if res else None,
                "name": name,
            }
            self._tree._element_map[item] = payload
            self._tree._item_map[cid] = item
            if project.modified and self._tree._saved_solver_configs.get(cid) != config.to_dict():
                item.setForeground(0, QBrush(QColor(status_color("warning"))))
            analysis_group.addChild(item)

            if res is not None:
                self._add_result(item, res, cid)

    def _add_result(self, item: QTreeWidgetItem, res: SolverResult, config_id: str) -> None:
        """The tables and plots of ``res`` under ``item``, the analysis or the script
        they are of."""
        plugin = self._api._plugin_of(res)
        if res.tables:
            tables_group = QTreeWidgetItem([translate("ProjectTreeBuilder", "Tables")])
            tables_group.setIcon(0, get_icon("table"))
            tables_group.setToolTip(
                0, translate("ProjectTreeBuilder", "Tables (Right-click to add plot)")
            )
            tables_payload = {
                "kind": "analysis_tables_group",
                "id": f"{res.id}:tables",
                "result_id": res.id,
                "config_id": config_id,
                "name": tables_group.text(0),
            }
            self._tree._element_map[tables_group] = tables_payload
            self._tree._item_map[tables_payload["id"]] = tables_group
            item.addChild(tables_group)
            for t_id, tbl in res.tables.items():
                t_name = shown(tbl.title, plugin) or t_id
                t_item = QTreeWidgetItem([t_name])
                t_item.setIcon(0, get_icon("data-table"))
                t_payload = {
                    "kind": "analysis_table",
                    "id": f"{res.id}:table:{t_id}",
                    "result_id": res.id,
                    "table_id": t_id,
                    "config_id": config_id,
                    "name": t_name,
                }
                self._tree._element_map[t_item] = t_payload
                self._tree._item_map[t_payload["id"]] = t_item
                tables_group.addChild(t_item)

        # The Plots group is there without plots too, to add one.
        plots_group = QTreeWidgetItem([translate("ProjectTreeBuilder", "Plots")])
        plots_group.setIcon(0, get_icon("chart--line"))
        plots_group.setToolTip(
            0, translate("ProjectTreeBuilder", "Plots (Right-click to add plot)")
        )
        plots_payload = {
            "kind": "analysis_plots_group",
            "id": f"{res.id}:plots",
            "result_id": res.id,
            "config_id": config_id,
            "name": plots_group.text(0),
        }
        self._tree._element_map[plots_group] = plots_payload
        self._tree._item_map[plots_payload["id"]] = plots_group
        item.addChild(plots_group)

        if res.plots:
            for p_id, plt in res.plots.items():
                p_name = shown(plt.title, plugin) or p_id
                p_item = QTreeWidgetItem([p_name])
                p_item.setIcon(0, get_icon("chart--column"))
                p_payload = {
                    "kind": "analysis_plot",
                    "id": f"{res.id}:plot:{p_id}",
                    "result_id": res.id,
                    "plot_id": p_id,
                    "config_id": config_id,
                    "name": p_name,
                }
                self._tree._element_map[p_item] = p_payload
                self._tree._item_map[p_payload["id"]] = p_item
                plots_group.addChild(p_item)

    def create_scripts_group(self, top_level: QTreeWidgetItem, project: ProjectDocument) -> None:
        """The Scripts group: the project's scripts, then those whose results alone are
        here, as of registered ones; under each what it saved in the project. Without
        any there is no group."""
        results = {result.config.config_id: result for result in project.script_results.values()}
        scripts = self._api.scripts()
        if not scripts and not results:
            return
        group = QTreeWidgetItem([translate("ProjectTreeBuilder", "Scripts")])
        group.setIcon(0, get_icon("scripts"))
        group.setToolTip(
            0, translate("ProjectTreeBuilder", "Python scripts that run on the project")
        )
        group.setData(0, Qt.ItemDataRole.UserRole, "group:scripts")
        self._tree._scripts_group_item = group
        top_level.addChild(group)
        for script in [*scripts, *(each for each in results if each not in scripts)]:
            self._add_script(group, script, results.get(script))

    def _add_script(
        self, parent: QTreeWidgetItem, script: str, result: SolverResult | None
    ) -> None:
        name, missing = name_of(script), not self._api.has_script(script)
        item = QTreeWidgetItem([name])
        item.setIcon(0, get_icon("scripts"))
        if missing:
            item.setToolTip(
                0,
                translate("ProjectTreeBuilder", "What {name} saved; the script is not here").format(
                    name=name
                ),
            )
        elif is_registered(script):
            item.setToolTip(
                0,
                translate("ProjectTreeBuilder", "What the registered script {name} saved").format(
                    name=name
                ),
            )
        else:
            item.setToolTip(0, translate("ProjectTreeBuilder", "Script: {name}").format(name=name))
        if self._api.can_edit_project and script in self._api.scripts():
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
        else:
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self._tree._element_map[item] = {
            "kind": "script",
            "id": script,
            "name": name,
            "missing": missing,
        }
        self._tree._item_map[script] = item
        if self._tree._is_script_modified(script):
            item.setForeground(0, QBrush(QColor(status_color("warning"))))
        parent.addChild(item)
        if result is not None:
            self._add_result(item, result, script)

    def create_outputs_group(self, top_level: QTreeWidgetItem) -> None:
        """The Outputs group: each output, its results in the order they were made,
        and their tables."""
        outputs = self._api.outputs()
        if not outputs:
            return
        group = QTreeWidgetItem([translate("ProjectTreeBuilder", "Outputs")])
        group.setIcon(0, get_icon("outputs"))
        group.setToolTip(
            0, translate("ProjectTreeBuilder", "What output solvers made, files included")
        )
        group.setData(0, Qt.ItemDataRole.UserRole, "group:outputs")
        top_level.addChild(group)
        editable = self._tree._can_edit_project()
        for output_id, output in outputs.items():
            name = str(output.get("name") or translate("ProjectTreeBuilder", "Output"))
            results = self._api.output_results(output_id)
            item = QTreeWidgetItem([name])
            first = results[0].solver_id if results else ""
            item.setIcon(0, get_icon(self._api.output_icon(first)))
            item.setToolTip(0, translate("ProjectTreeBuilder", "Output: {name}").format(name=name))
            if editable:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            else:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            payload = {"kind": "output", "id": output_id, "output_id": output_id, "name": name}
            self._tree._element_map[item] = payload
            self._tree._item_map[output_id] = item
            group.addChild(item)
            for result in results:
                self._add_output_result(item, output_id, result)

    def _add_output_result(
        self, output_item: QTreeWidgetItem, output_id: str, result: SolverResult
    ) -> None:
        solver = self._api.get_solver_class(result.solver_id)
        plugin = self._api._plugin_of(result)
        label = shown((solver.LABEL if solver is not None else "") or result.solver_id, plugin)
        item = QTreeWidgetItem([label])
        item.setIcon(0, get_icon(self._api.solver_icon(result.solver_id)))
        item.setToolTip(
            0,
            translate("ProjectTreeBuilder", "{label}\nMade {time}").format(
                label=label, time=result.timestamp
            ),
        )
        # A result two outputs share shows under each: its node ids name the output.
        node_id = f"{output_id}:{result.id}"
        payload = {
            "kind": "output_result",
            "id": node_id,
            "result_id": result.id,
            "output_id": output_id,
            "name": label,
        }
        self._tree._element_map[item] = payload
        self._tree._item_map[node_id] = item
        output_item.addChild(item)
        # Its tables sit right under it: an output's tables take no plots.
        for table_id, table in result.tables.items():
            title = shown(table.title, plugin) or table_id
            table_item = QTreeWidgetItem([title])
            table_item.setIcon(0, get_icon("data-table"))
            table_payload = {
                "kind": "analysis_table",
                "id": f"{node_id}:table:{table_id}",
                "result_id": result.id,
                "table_id": table_id,
                "output_id": output_id,
                "name": title,
            }
            self._tree._element_map[table_item] = table_payload
            self._tree._item_map[table_payload["id"]] = table_item
            item.addChild(table_item)

    def create_component_items(
        self,
        components: list[dict[str, Any]],
        read_only: bool,
    ) -> None:
        for component in components:
            component_id = str(component.get("id") or "")
            name = format_component_name(component)
            component_type = format_component_type(component, components, api=self._api)
            item = QTreeWidgetItem([name])
            if not read_only:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            else:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            item.setIcon(0, self._api.ui.get_component_icon(component))
            item.setToolTip(0, f"{name} ({component_type})")
            item.setData(0, Qt.ItemDataRole.UserRole, component_id)
            self._tree._apply_modified_color(item, component, self._tree._saved_components)
            self._tree._item_map[component_id] = item
            self._tree._element_map[item] = component

    def append_component_contributions(
        self,
        parent: QTreeWidgetItem,
        component: dict[str, Any],
    ) -> None:
        for contribution in self._api.component_tree_nodes(component):
            child = QTreeWidgetItem([shown(contribution.title)])
            if contribution.rename is not None and self._tree._can_edit_project():
                child.setFlags(child.flags() | Qt.ItemFlag.ItemIsEditable)
            else:
                child.setFlags(child.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if contribution.icon is not None:
                child.setIcon(0, get_icon(contribution.icon))
            child.setToolTip(0, shown(contribution.tooltip or contribution.title))
            child.setData(0, Qt.ItemDataRole.UserRole, contribution.id)
            self._tree._item_map[contribution.id] = child
            self._tree._element_map[child] = contribution.selection
            if isinstance(contribution.selection, dict):
                sel_id = contribution.selection.get("id")
                if sel_id and isinstance(sel_id, str):
                    self._tree._item_map[sel_id] = child
            self._tree._virtual_items.add(child)
            self._tree._component_contributions[child] = contribution
            parent.addChild(child)

    def attach_component_items(
        self,
        vehicle_item: QTreeWidgetItem,
        components: list[dict[str, Any]],
    ) -> None:
        """List the components under the vehicle, each subpart under its component.

        Subparts are attached before plugin virtual nodes (e.g. 3D print features)
        so geometry features like Root Fairing, Winglet, and Control Surfaces appear
        at the top of their parent component.
        """
        subpart_types = self._api.subpart_types
        parameters_only_types = frozenset(
            type_id
            for type_id in subpart_types
            if (contrib := self._api.get_component_type(type_id)) is not None
            and contrib.parameters_only
        )
        deferred_subparts: list[tuple[QTreeWidgetItem, QTreeWidgetItem]] = []
        for component in components:
            item = self._tree._item_map[str(component["id"])]
            comp_type = component.get("type")
            owner_item = (
                self._tree._item_map.get(str(component.get("attach_to") or ""))
                if comp_type in subpart_types
                else None
            )
            if owner_item is None:
                vehicle_item.addChild(item)
            elif comp_type in parameters_only_types:
                owner_item.addChild(item)
            else:
                deferred_subparts.append((owner_item, item))
        for owner_item, item in deferred_subparts:
            owner_item.addChild(item)
        for component in components:
            item = self._tree._item_map[str(component["id"])]
            self.append_component_contributions(item, component)

    def append_project_contribution(
        self,
        parent: QTreeWidgetItem,
        contribution: ProjectTreeNodeContribution,
    ) -> None:
        item = QTreeWidgetItem([shown(contribution.title)])
        if contribution.rename is not None and self._tree._can_edit_project():
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
        else:
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        if contribution.icon is not None:
            item.setIcon(0, get_icon(contribution.icon))
        item.setToolTip(0, shown(contribution.tooltip or contribution.title))
        item.setData(0, Qt.ItemDataRole.UserRole, contribution.id)
        self._tree._item_map[contribution.id] = item
        self._tree._element_map[item] = contribution.selection
        if isinstance(contribution.selection, dict):
            sel_id = contribution.selection.get("id")
            if sel_id and isinstance(sel_id, str):
                self._tree._item_map[sel_id] = item
        self._tree._virtual_items.add(item)
        self._tree._project_contributions[item] = contribution

        parent.addChild(item)
        for child in contribution.children:
            self.append_project_contribution(item, child)
