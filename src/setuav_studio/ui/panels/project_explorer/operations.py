from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtWidgets import QTreeWidgetItem, QWidget

from setuav_studio.project.scripts import is_registered, name_of
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.language import edit_refusal, shown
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

translate = QCoreApplication.translate


def _files_leave() -> str:
    return translate(
        "ProjectExplorerOperations",
        "Its files leave the project file when it is saved; this is not undone.",
    )


def _usage_details(usages: list[tuple[str, str]]) -> list[str]:
    """What a deletion breaks: the expressions that use what is deleted."""
    if not usages:
        return []
    shown = [f"• {place}: {expression}" for place, expression in usages[:5]]
    if len(usages) > 5:
        shown.append(
            translate("ProjectExplorerOperations", "... and {count} more").format(
                count=len(usages) - 5
            )
        )
    return [
        translate(
            "ProjectExplorerOperations", "WARNING: Referenced in {count} expression(s):"
        ).format(count=len(usages)),
        *shown,
        translate("ProjectExplorerOperations", "Deleting will break these expressions (#REF!)."),
    ]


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
        api.show_status(edit_refusal(api), "warning", 3000)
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

    details += _usage_details(all_usages)

    if confirm is not None:
        confirmed = confirm(element_name, details)
    else:
        detail_text = "\n\n" + "\n".join(details) if details else ""
        answer = MessageDialog.question(
            parent or tree,
            translate("operations", "Delete Project Item"),
            translate(
                "operations", 'Delete "{name}"?{details}\n\nThis action can be undone.'
            ).format(name=element_name, details=detail_text),
            MessageDialog.StandardButton.Yes | MessageDialog.StandardButton.Cancel,
            MessageDialog.StandardButton.Cancel,
            button_labels={
                MessageDialog.StandardButton.Yes: translate("ProjectExplorerOperations", "Delete")
            },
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
    api.show_status(
        translate("operations", 'Deleted "{name}"').format(name=element_name),
        "success",
        3000,
    )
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
            details.append(
                translate(
                    "ProjectExplorerOperations",
                    "{count} subpart(s) and instance(s) will also be deleted.",
                ).format(count=dependent_count)
            )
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
            undone = translate("ProjectExplorerOperations", "This action can be undone.")
            details = [*details, f"\n{undone}"]
        detail_text = "\n\n" + "\n".join(details).lstrip() if details else ""
        widget = parent or self._tree
        answer = MessageDialog.question(
            widget,
            translate("ProjectExplorerOperations", "Delete Project Item"),
            translate("ProjectExplorerOperations", 'Delete "{title}"?{details}').format(
                title=title, details=detail_text
            ),
            MessageDialog.StandardButton.Yes | MessageDialog.StandardButton.Cancel,
            MessageDialog.StandardButton.Cancel,
            button_labels={
                MessageDialog.StandardButton.Yes: translate("ProjectExplorerOperations", "Delete")
            },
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
            self._api.show_status(edit_refusal(self._api), "warning", 3000)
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
            self._api.show_status(edit_refusal(self._api), "warning", 3000)
            return
        confirmed = self.confirm_delete(shown(contribution.title), [])
        if confirmed:
            contribution.delete()

    def delete_parameter_item(self, element: dict[str, Any]) -> None:
        param_name = str(element.get("key") or "")
        pdata = self._api.project.data if self._api.project else {}
        from setuav_studio.model.expression import find_symbol_usages_in_project

        details = _usage_details(find_symbol_usages_in_project(pdata, param_name))

        if not self.confirm_delete(
            translate("ProjectExplorerOperations", "Parameter '{name}'").format(name=param_name),
            details,
        ):
            return

        self._api.set_selection(None)
        self._api.remove_parameter(param_name)
        self._api.show_status(
            translate("ProjectExplorerOperations", 'Deleted parameter "{name}"').format(
                name=param_name
            ),
            "success",
            3000,
        )

    def delete_constraint_item(self, element: dict[str, Any]) -> None:
        cid = str(element.get("id") or "")
        cname = str(element.get("name") or cid)
        if not self.confirm_delete(
            translate("ProjectExplorerOperations", "Constraint '{name}'").format(name=cname), []
        ):
            return

        self._api.set_selection(None)
        self._api.remove_record(cid)
        self._api.show_status(
            translate("ProjectExplorerOperations", 'Deleted constraint "{name}"').format(
                name=cname
            ),
            "success",
            3000,
        )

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
        name = str(element["name"])

        project = self._api.project
        if project is None:
            return

        matching_results = [r.id for r in project.results_of_config(config_id)]
        details: list[str] = []
        if matching_results:
            details.append(
                translate(
                    "ProjectExplorerOperations",
                    "{count} completed analysis result(s) will also be deleted.",
                ).format(count=len(matching_results))
            )

        if not self.confirm_delete(
            translate("ProjectExplorerOperations", "Analysis '{name}'").format(name=name), details
        ):
            return

        self._api.remove_solver_config(config_id, f"Delete analysis '{name}'")
        self._api.set_selection(None)
        self._api.show_status(
            translate("ProjectExplorerOperations", "Deleted analysis '{name}'").format(name=name),
            "info",
            3000,
        )

    def rename_analysis_config_item(self, item: QTreeWidgetItem, element: dict[str, Any]) -> None:
        config_id = str(element["config_id"])
        old_name = str(element["name"]).strip()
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
        self._api.show_status(
            translate("ProjectExplorerOperations", 'Renamed analysis to "{name}"').format(
                name=new_name
            ),
            "success",
            3000,
        )

    def delete_output_item(self, element: dict[str, Any]) -> None:
        output_id = str(element["output_id"])
        name = str(element["name"])
        if not self.confirm_delete(
            translate("ProjectExplorerOperations", "Output '{name}'").format(name=name),
            [_files_leave()],
            undoable=False,
        ):
            return
        self._api.remove_output(output_id)
        self._api.set_selection(None)
        self._api.show_status(
            translate("ProjectExplorerOperations", "Deleted output '{name}'").format(name=name),
            "info",
            3000,
        )

    def delete_output_result_item(self, element: dict[str, Any]) -> None:
        output_id, result_id = str(element["output_id"]), str(element["result_id"])
        name = str(element["name"])
        if output_id in self._api.running_outputs():
            self._api.show_status(
                translate("ProjectExplorerOperations", "The output is being made"), "warning", 3000
            )
            return
        others = []
        for result in self._api.output_results_from(output_id, result_id)[1:]:
            solver = self._api.get_solver_class(result.solver_id)
            label = (solver.LABEL if solver is not None else "") or result.solver_id
            others.append(shown(label, self._api._plugin_of(result)))
        details = (
            [
                translate(
                    "ProjectExplorerOperations", "Made from it, and deleted too: {names}."
                ).format(names=", ".join(others))
            ]
            if others
            else []
        )
        if not self.confirm_delete(name, [*details, _files_leave()], undoable=False):
            return
        self._api.remove_output_result(output_id, result_id)
        self._api.set_selection(None)
        self._api.show_status(
            translate("ProjectExplorerOperations", "Deleted '{name}'").format(name=name),
            "info",
            3000,
        )

    def rename_output_item(self, item: QTreeWidgetItem, element: dict[str, Any]) -> None:
        old_name = str(element["name"]).strip()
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
        self._api.show_status(
            translate("ProjectExplorerOperations", 'Renamed output to "{name}"').format(
                name=new_name
            ),
            "success",
            3000,
        )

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
        title = (
            translate("ProjectExplorerOperations", "What {name} saved")
            if registered
            else translate("ProjectExplorerOperations", "Script '{name}'")
        ).format(name=name)
        details = [translate("ProjectExplorerOperations", "This is not undone.")]
        if not registered:
            details.insert(
                0,
                translate(
                    "ProjectExplorerOperations", "What it saved in the project goes with it."
                ),
            )
        if not self.confirm_delete(title, details, undoable=False):
            return
        self._api.set_selection(None)
        self._api.remove_script(script)
        self._api.show_status(
            (
                translate("ProjectExplorerOperations", "Deleted what {name} saved")
                if registered
                else translate("ProjectExplorerOperations", "Deleted script '{name}'")
            ).format(name=name),
            "info",
            3000,
        )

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
        self._api.show_status(
            translate("ProjectExplorerOperations", 'Renamed "{old}" to "{name}"').format(
                old=old_label, name=new_name
            ),
            "success",
            3000,
        )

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
            self._api.show_status(
                translate("ProjectExplorerOperations", "Name cannot be empty"), "warning", 3000
            )
            return
        if new_name == old_name:
            return
        contribution.rename(new_name)
        self._api.show_status(
            translate("ProjectExplorerOperations", 'Renamed "{old}" to "{name}"').format(
                old=old_name, name=new_name
            ),
            "success",
            3000,
        )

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
        from setuav_studio.ui.launch import run_analysis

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
