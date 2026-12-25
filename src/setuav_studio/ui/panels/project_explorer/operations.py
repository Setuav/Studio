from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QTreeWidgetItem, QWidget

from setuav_studio.project.scripts import is_registered, name_of
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.panels.project_explorer.style import (
    format_component_name,
)

if TYPE_CHECKING:
    from setuav_studio.api import (
        ComponentTreeNodeContribution,
        ProjectTreeNodeContribution,
        StudioAPI,
    )
    from setuav_studio.ui.panels.project_explorer.tree import ProjectExplorer

_FILES_LEAVE = "Its files leave the project file when it is saved; this is not undone."


def delete_component_with_confirmation(
    api: StudioAPI,
    element: dict[str, Any],
    parent: QWidget | None = None,
    *,
    tree: ProjectExplorer | None = None,
    confirm: Callable[[str, list[str]], bool] | None = None,
) -> bool:
    """Confirm and delete a component (plus dependents), returning True if confirmed."""
    project = api.project
    if project is None:
        return False
    if not api.can_edit_project:
        api.show_status(api.edit_refusal, "warning", 3000)
        return False
    element_id = str(element.get("id") or "")
    if not element_id:
        return False
    element_name = str(element.get("name") or element_id)
    component_ids = api.component_deletion_scope({element_id})
    details = ProjectExplorerOperations.deletion_details(component_ids)

    pdata = project.data
    from setuav_studio.model.expression import find_symbol_usages_in_project

    all_usages: list[tuple[str, str]] = []
    for cid in component_ids:
        all_usages.extend(find_symbol_usages_in_project(pdata, cid))

    if all_usages:
        details.append(f"WARNING: Referenced in {len(all_usages)} expression(s):")
        for loc, expr in all_usages[:5]:
            details.append(f"• {loc}: {expr}")
        if len(all_usages) > 5:
            details.append(f"... and {len(all_usages) - 5} more")
        details.append("Deleting will break these expressions (#REF!).")

    if confirm is not None:
        confirmed = confirm(element_name, details)
    else:
        detail_text = "\n\n" + "\n".join(details) if details else ""
        answer = MessageDialog.question(
            parent or tree,
            "Delete Project Item",
            f'Delete "{element_name}"?{detail_text}\n\nThis action can be undone.',
            MessageDialog.StandardButton.Yes | MessageDialog.StandardButton.Cancel,
            MessageDialog.StandardButton.Cancel,
            button_labels={MessageDialog.StandardButton.Yes: "Delete"},
        )
        confirmed = answer == MessageDialog.StandardButton.Yes
    if not confirmed:
        return False

    # The components leave the tree, the editor and the 3D view at once;
    # the edit, with the listeners it runs, follows once those repainted.
    api.set_selection(None)
    if tree is not None:
        tree.hide_components(component_ids)
    viewport = api.ui.viewport
    if viewport is not None:
        viewport.remove_components(component_ids)
    api.show_status(f'Deleted "{element_name}"', "success", 3000)
    QTimer.singleShot(0, lambda: api.delete_components(component_ids, f"Delete {element_name}"))
    return True


class ProjectExplorerOperations:
    """Handles project explorer data mutations, deletions, renaming, and dialogs."""

    def __init__(self, tree: ProjectExplorer, api: StudioAPI) -> None:
        self._tree = tree
        self._api = api

    def can_edit_project(self) -> bool:
        return self._api.can_edit_project

    def find_component(self, component_id: str) -> dict[str, Any] | None:
        project = self._api.project
        return project.get_component(component_id) if project is not None else None

    @staticmethod
    def deletion_details(component_ids: frozenset[str]) -> list[str]:
        details: list[str] = []
        dependent_count = max(0, len(component_ids) - 1)
        if dependent_count:
            details.append(f"{dependent_count} subpart(s) and instance(s) will also be deleted.")
        return details

    def confirm_delete(
        self,
        title: str,
        details: list[str],
        parent: QWidget | None = None,
        *,
        undoable: bool = True,
    ) -> bool:
        if undoable:
            details = [*details, "\nThis action can be undone."]
        detail_text = "\n\n" + "\n".join(details).lstrip() if details else ""
        widget = parent or self._tree
        answer = MessageDialog.question(
            widget,
            "Delete Project Item",
            f'Delete "{title}"?{detail_text}',
            MessageDialog.StandardButton.Yes | MessageDialog.StandardButton.Cancel,
            MessageDialog.StandardButton.Cancel,
            button_labels={MessageDialog.StandardButton.Yes: "Delete"},
        )
        return answer == MessageDialog.StandardButton.Yes

    def delete_item(self, item: QTreeWidgetItem | None) -> None:
        if item is None:
            return
        if item in self._tree._virtual_items:
            self.delete_virtual_item(item)
            return
        if item in (self._tree._vehicle_item, *self._tree._group_items()):
            return
        if not self.can_edit_project():
            self._api.show_status(self._api.edit_refusal, "warning", 3000)
            return

        element = self._tree._element_map.get(item)
        if element is None:
            return

        kind = element.get("kind")
        if kind == "parameter":
            self.delete_parameter_item(element)
        elif kind == "constraint":
            self.delete_constraint_item(element)
        elif kind == "analysis_config":
            self.delete_analysis_config_item(element)
        elif kind == "output":
            self.delete_output_item(element)
        elif kind == "script":
            self.delete_script_item(element)
        elif kind == "output_result":
            self.delete_output_result_item(element)
        elif kind == "analysis_plot":
            self.delete_plot_action(element)
        elif kind in ("analysis_table", "analysis_tables_group", "analysis_plots_group"):
            return
        else:
            self.delete_component_item(element)

    def delete_virtual_item(self, item: QTreeWidgetItem) -> None:
        contribution = self._tree._project_contributions.get(
            item
        ) or self._tree._component_contributions.get(item)
        if contribution is None or contribution.delete is None:
            return
        if not self.can_edit_project():
            self._api.show_status(self._api.edit_refusal, "warning", 3000)
            return
        confirmed = self.confirm_delete(contribution.title, [])
        if confirmed:
            contribution.delete()

    def delete_parameter_item(self, element: dict[str, Any]) -> None:
        param_name = str(element.get("key") or "")
        pdata = self._api.project.data if self._api.project else {}
        from setuav_studio.model.expression import find_symbol_usages_in_project

        usages = find_symbol_usages_in_project(pdata, param_name)
        details: list[str] = []
        if usages:
            details.append(f"WARNING: Referenced in {len(usages)} expression(s):")
            for loc, expr in usages[:5]:
                details.append(f"• {loc}: {expr}")
            if len(usages) > 5:
                details.append(f"... and {len(usages) - 5} more")
            details.append("Deleting will break these expressions (#REF!).")

        if not self.confirm_delete(f"Parameter '{param_name}'", details):
            return

        self._api.set_selection(None)
        self._api.remove_parameter(param_name)
        self._api.show_status(f'Deleted parameter "{param_name}"', "success", 3000)

    def delete_constraint_item(self, element: dict[str, Any]) -> None:
        cid = str(element.get("id") or "")
        cname = str(element.get("name") or cid)
        if not self.confirm_delete(f"Constraint '{cname}'", []):
            return

        self._api.set_selection(None)
        self._api.remove_record(cid)
        self._api.show_status(f'Deleted constraint "{cname}"', "success", 3000)

    def delete_component_item(self, element: dict[str, Any]) -> None:
        delete_component_with_confirmation(
            self._api,
            element,
            self._tree,
            tree=self._tree,
            confirm=self.confirm_delete,
        )

    def delete_analysis_config_item(self, element: dict[str, Any]) -> None:
        config_id = str(element["config_id"])
        name = str(element.get("name") or "Analysis")

        project = self._api.project
        if project is None:
            return

        matching_results = [r.id for r in project.results_of_config(config_id)]
        details: list[str] = []
        if matching_results:
            details.append(
                f"{len(matching_results)} completed analysis result(s) will also be deleted."
            )

        if not self.confirm_delete(f"Analysis '{name}'", details):
            return

        self._api.remove_solver_config(config_id, f"Delete analysis '{name}'")
        self._api.set_selection(None)
        self._api.show_status(f"Deleted analysis '{name}'", "info", 3000)

    def rename_analysis_config_item(self, item: QTreeWidgetItem, element: dict[str, Any]) -> None:
        config_id = str(element["config_id"])
        old_name = str(element.get("name") or "Analysis").strip()
        new_name = item.text(0).strip()
        if not self.can_edit_project():
            self.restore_item_text(item, old_name)
            return
        if new_name == old_name:
            self.restore_item_text(item, new_name)
            return
        try:
            self._api.rename_analysis(config_id, new_name)
        except (KeyError, ValueError) as exc:
            self.restore_item_text(item, old_name)
            self._api.show_status(str(exc.args[0] if exc.args else exc), "warning", 3000)
            return
        self._api.show_status(f'Renamed analysis to "{new_name}"', "success", 3000)

    def delete_output_item(self, element: dict[str, Any]) -> None:
        output_id = str(element["output_id"])
        name = str(element.get("name") or "Output")
        if not self.confirm_delete(f"Output '{name}'", [_FILES_LEAVE], undoable=False):
            return
        self._api.remove_output(output_id)
        self._api.set_selection(None)
        self._api.show_status(f"Deleted output '{name}'", "info", 3000)

    def delete_output_result_item(self, element: dict[str, Any]) -> None:
        output_id, result_id = str(element["output_id"]), str(element["result_id"])
        name = str(element["name"])
        if output_id in self._api.running_outputs():
            self._api.show_status("The output is being made", "warning", 3000)
            return
        others = []
        for result in self._api.output_results_from(output_id, result_id)[1:]:
            solver = self._api.get_solver_class(result.solver_id)
            others.append((solver.LABEL if solver is not None else "") or result.solver_id)
        details = [f"Made from it, and deleted too: {', '.join(others)}."] if others else []
        if not self.confirm_delete(name, [*details, _FILES_LEAVE], undoable=False):
            return
        self._api.remove_output_result(output_id, result_id)
        self._api.set_selection(None)
        self._api.show_status(f"Deleted '{name}'", "info", 3000)

    def rename_output_item(self, item: QTreeWidgetItem, element: dict[str, Any]) -> None:
        old_name = str(element.get("name") or "Output").strip()
        new_name = item.text(0).strip()
        if not self.can_edit_project() or new_name == old_name:
            self.restore_item_text(item, old_name if new_name != old_name else new_name)
            return
        try:
            self._api.rename_output(str(element["output_id"]), new_name)
        except (KeyError, ValueError) as exc:
            self.restore_item_text(item, old_name)
            self._api.show_status(str(exc.args[0] if exc.args else exc), "warning", 3000)
            return
        self._api.show_status(f'Renamed output to "{new_name}"', "success", 3000)

    def new_script(self) -> None:
        from setuav_studio.ui.panels.project_explorer.dialog_actions import new_script_action

        new_script_action(self._api)

    def save_script_as(self, script: str) -> None:
        from setuav_studio.ui.panels.project_explorer.dialog_actions import save_script_as_action

        save_script_as_action(self._api, script, self._tree)

    def duplicate_script(self, script: str) -> None:
        name = self._api.free_script_name(name_of(script))
        self._select_script(self._api.add_script(name, self._api.script_text(script)))

    def _select_script(self, script: str) -> None:
        self._api.set_selection({"kind": "script", "id": script, "name": name_of(script)})

    def delete_script_item(self, element: dict[str, Any]) -> None:
        script, name = str(element["id"]), str(element["name"])
        registered = is_registered(script)
        title = f"What {name} saved" if registered else f"Script '{name}'"
        details = ["This is not undone."]
        if not registered:
            details.insert(0, "What it saved in the project goes with it.")
        if not self.confirm_delete(title, details, undoable=False):
            return
        self._api.set_selection(None)
        self._api.remove_script(script)
        self._api.show_status(f"Deleted {title[0].lower()}{title[1:]}", "info", 3000)

    def rename_script_item(self, item: QTreeWidgetItem, element: dict[str, Any]) -> None:
        old_name, new_name = str(element["name"]), item.text(0).strip()
        self.restore_item_text(item, old_name)
        if new_name in (old_name, old_name.removesuffix(".py")) or not self.can_edit_project():
            return
        try:
            script = self._api.rename_script(str(element["id"]), new_name)
        except ValueError as exc:
            self._api.show_status(str(exc), "warning", 3000)
            return
        self._select_script(script)

    def rename_item(self, item: QTreeWidgetItem, column: int) -> None:
        if column != 0:
            return
        contribution = self._tree._project_contributions.get(
            item
        ) or self._tree._component_contributions.get(item)
        if contribution is not None:
            self.rename_contribution(item, contribution)
            return
        element = self._tree._element_map.get(item)
        if element is None:
            return

        if element.get("kind") == "analysis_config":
            self.rename_analysis_config_item(item, element)
            return
        if element.get("kind") == "output":
            self.rename_output_item(item, element)
            return
        if element.get("kind") == "script":
            self.rename_script_item(item, element)
            return

        element_id = str(element.get("id") or "")
        old_name = str(element.get("name") or "").strip()
        old_label = format_component_name(element)
        new_name = item.text(0).strip()
        if not self.can_edit_project():
            self.restore_item_text(item, old_label)
            return
        if new_name == old_name:
            self.restore_item_text(item, new_name)
            return
        try:
            self._api.rename_component(element_id, new_name)
        except (KeyError, ValueError) as exc:
            self.restore_item_text(item, old_label)
            self._api.show_status(str(exc.args[0] if exc.args else exc), "warning", 3000)
            return
        fresh_element = self.find_component(element_id)
        if fresh_element is not None:
            self._api.set_selection(fresh_element)
        self._api.show_status(f'Renamed "{old_label}" to "{new_name}"', "success", 3000)

    def rename_contribution(
        self,
        item: QTreeWidgetItem,
        contribution: ProjectTreeNodeContribution | ComponentTreeNodeContribution,
    ) -> None:
        old_name = contribution.title
        new_name = item.text(0).strip()
        if not self.can_edit_project() or contribution.rename is None:
            self.restore_item_text(item, old_name)
            return
        if not new_name:
            self.restore_item_text(item, old_name)
            self._api.show_status("Name cannot be empty", "warning", 3000)
            return
        if new_name == old_name:
            return
        contribution.rename(new_name)
        self._api.show_status(f'Renamed "{old_name}" to "{new_name}"', "success", 3000)

    def restore_item_text(self, item: QTreeWidgetItem, text: str) -> None:
        previous = self._tree.blockSignals(True)
        try:
            item.setText(0, text)
        finally:
            self._tree.blockSignals(previous)

    def add_parameter_action(
        self, is_constant: bool = False, parent: QWidget | None = None
    ) -> None:
        from setuav_studio.ui.panels.project_explorer.dialog_actions import (
            add_parameter_action,
        )

        add_parameter_action(self._api, self._tree, is_constant=is_constant, parent=parent)

    def add_constraint_action(self, parent: QWidget | None = None) -> None:
        from setuav_studio.ui.panels.project_explorer.dialog_actions import (
            add_constraint_action,
        )

        add_constraint_action(self._api, self._tree, parent=parent)

    def toggle_constraint(self, element: dict[str, Any]) -> None:
        from setuav_studio.ui.panels.project_explorer.dialog_actions import (
            toggle_constraint,
        )

        toggle_constraint(self._api, self._tree, element)

    def run_analysis(self, config_id: str | None = None) -> None:
        from setuav_studio.solver.launch import run_analysis

        run_analysis(self._api, config_id)

    def add_plot_action(
        self,
        element: dict[str, Any] | None = None,
        parent: QWidget | None = None,
    ) -> Any | None:
        from setuav_studio.ui.panels.project_explorer.dialog_actions import (
            add_plot_action,
        )

        return add_plot_action(self._api, element, parent or self._tree)

    def delete_plot_action(self, element: dict[str, Any]) -> None:
        result_id = str(element.get("result_id") or "")
        plot_id = str(element.get("plot_id") or "")
        try:
            self._api.remove_plot(result_id, plot_id)
        except KeyError as exc:
            self._api.show_status(str(exc.args[0] if exc.args else exc), "warning", 3000)
            return
        self._api.set_selection(None)
