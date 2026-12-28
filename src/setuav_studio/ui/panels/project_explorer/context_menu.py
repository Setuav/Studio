from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication, QPoint, Qt
from PySide6.QtGui import QColor, QCursor, QIcon
from PySide6.QtWidgets import QMenu, QTreeWidgetItem

from setuav_studio.api.events import StudioEvents
from setuav_studio.ui.language import named
from setuav_studio.ui.panels.project_explorer.dialog_actions import selected_script
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.widget.color_popup import pick_color

if TYPE_CHECKING:
    from setuav_studio.api import ComponentMenuItemContribution, StudioAPI
    from setuav_studio.ui.panels.project_explorer.operations import (
        ProjectExplorerOperations,
    )
    from setuav_studio.ui.panels.project_explorer.tree import ProjectExplorer

translate = QCoreApplication.translate


def _group(item: QTreeWidgetItem) -> object:
    """Which group of the tree ``item`` is, such as ``group:constants``."""
    return item.data(0, Qt.ItemDataRole.UserRole)


class ProjectExplorerContextMenu:
    """Manages context menus for tree items in the project explorer."""

    def __init__(
        self,
        tree: ProjectExplorer,
        api: StudioAPI,
        operations: ProjectExplorerOperations,
    ) -> None:
        self._tree = tree
        self._api = api
        self._ops = operations

    def open_context_menu(self, position: QPoint) -> None:
        item = self._tree.itemAt(position)
        if item is None:
            return

        if item in self._tree._virtual_items:
            self.open_virtual_context_menu(item, position)
            return

        can_edit = self._ops.can_edit_project()
        element = self._tree._element_map.get(item)

        if item is self._tree._parameters_group_item or (
            element is None and _group(item) in ("group:constants", "group:equations")
        ):
            self.open_parameters_group_menu(item, position, can_edit)
            return

        if item is self._tree._constraints_group_item or (
            element is None and _group(item) == "group:constraints"
        ):
            self.open_constraints_group_menu(position, can_edit)
            return

        if element and element.get("kind") == "parameter":
            self.open_parameter_element_menu(item, element, position, can_edit)
            return

        if element and element.get("kind") == "constraint":
            self.open_constraint_element_menu(item, element, position, can_edit)
            return

        if item is self._tree._scripts_group_item:
            self.open_scripts_group_menu(position, can_edit)
            return

        if element and element.get("kind") == "script":
            self.open_script_menu(item, element, position, can_edit)
            return

        if element and element.get("kind") == "analysis_config":
            self.open_analysis_config_menu(item, element, position, can_edit)
            return

        if element and element.get("kind") == "output":
            self.open_output_menu(item, position, can_edit)
            return

        if element and element.get("kind") == "output_result":
            self.open_output_result_menu(item, element, position, can_edit)
            return

        results = {
            "analysis_plots_group": self.open_analysis_plots_group_menu,
            "analysis_tables_group": self.open_analysis_tables_group_menu,
            "analysis_table": self.open_analysis_table_menu,
            "analysis_plot": self.open_analysis_plot_menu,
        }
        if element and element.get("kind") in results:
            results[element["kind"]](item, element, position, can_edit)
            return

        if element is None or element.get("kind") == "vehicle":
            return

        self.open_default_context_menu(item, position, can_edit)

    def open_parameters_group_menu(
        self,
        item: QTreeWidgetItem,
        position: QPoint,
        can_edit: bool,
    ) -> None:
        menu = QMenu(self._tree)
        is_const = _group(item) == "group:constants"
        icon_name = "constant" if is_const else "equation"
        action_label = (
            translate("ProjectExplorerContextMenu", "Add Constant…")
            if is_const
            else translate("ProjectExplorerContextMenu", "Add Equation…")
        )
        add_param_act = menu.addAction(get_icon(icon_name), action_label)
        add_param_act.setEnabled(can_edit)
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is add_param_act:
            self._ops.add_parameter_action(is_constant=is_const)

    def open_constraints_group_menu(self, position: QPoint, can_edit: bool) -> None:
        menu = QMenu(self._tree)
        add_c_act = menu.addAction(
            get_icon("constraint"), translate("ProjectExplorerContextMenu", "Add Constraint…")
        )
        add_c_act.setEnabled(can_edit)
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is add_c_act:
            self._ops.add_constraint_action()

    def open_parameter_element_menu(
        self,
        item: QTreeWidgetItem,
        element: dict[str, Any],
        position: QPoint,
        can_edit: bool,
    ) -> None:
        menu = QMenu(self._tree)
        del_act = menu.addAction(
            get_icon("remove"), translate("ProjectExplorerContextMenu", "Delete")
        )
        del_act.setEnabled(can_edit)
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is del_act:
            self._ops.delete_item(item)

    def open_constraint_element_menu(
        self,
        item: QTreeWidgetItem,
        element: dict[str, Any],
        position: QPoint,
        can_edit: bool,
    ) -> None:
        menu = QMenu(self._tree)
        enabled = bool(element.get("enabled", True))
        toggle_act = menu.addAction(
            get_icon("circle-dash" if enabled else "checkmark"),
            translate("ProjectExplorerContextMenu", "Disable")
            if enabled
            else translate("ProjectExplorerContextMenu", "Enable"),
        )
        toggle_act.setEnabled(can_edit)
        menu.addSeparator()
        del_act = menu.addAction(
            get_icon("remove"), translate("ProjectExplorerContextMenu", "Delete")
        )
        del_act.setEnabled(can_edit)
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is toggle_act:
            self._ops.toggle_constraint(element)
        elif chosen is del_act:
            self._ops.delete_item(item)

    def open_default_context_menu(
        self,
        item: QTreeWidgetItem,
        position: QPoint,
        can_edit: bool,
    ) -> None:
        menu = self.default_context_menu(item, can_edit)
        menu.exec(self._tree.viewport().mapToGlobal(position))
        menu.deleteLater()

    def _supports_custom_color(self, component: dict[str, Any]) -> bool:
        comp_type = component.get("type")
        if not isinstance(comp_type, str):
            return True
        contrib = self._api.get_component_type(comp_type)
        return contrib is None or not contrib.parameters_only

    def default_context_menu(self, item: QTreeWidgetItem, can_edit: bool) -> QMenu:
        """Standard 3-section component menu: actions, appearance (if applicable), management.

        The actions start with one Add submenu of what the plugins can add to the
        component, each plugin's apart, then the plugins' other commands."""
        menu = QMenu(self._tree)
        menu.setToolTipsVisible(True)
        element = self._tree._element_map.get(item)
        component = (
            self._ops.find_component(str(element.get("id") or ""))
            if isinstance(element, dict)
            else None
        )
        if component is not None:
            groups = self._api.component_menu_items(component)
            additions = [[entry for entry in group if entry.adds] for group in groups]
            additions = [group for group in additions if group]
            if additions:
                add_menu = menu.addMenu(
                    get_icon("add"), translate("ProjectExplorerContextMenu", "Add")
                )
                add_menu.setToolTipsVisible(True)
                for index, group in enumerate(additions):
                    if index:
                        add_menu.addSeparator()
                    for entry in group:
                        self._add_contributed_item(add_menu, named(entry, None))
                add_menu.setEnabled(any(entry.enabled for group in additions for entry in group))
            for group in groups:
                for entry in group:
                    if not entry.adds:
                        self._add_contributed_item(menu, named(entry, None))
            if groups:
                menu.addSeparator()

            if self._supports_custom_color(component):
                component_id = str(component["id"])
                color_action = menu.addAction(
                    get_icon("color-palette"), translate("ProjectExplorerContextMenu", "Set Color…")
                )
                color_action.setEnabled(can_edit)
                color_action.triggered.connect(
                    lambda _checked=False: self._choose_component_color(component_id)
                )
                if "color" in component:
                    reset_action = menu.addAction(
                        get_icon("reset"), translate("ProjectExplorerContextMenu", "Reset Color")
                    )
                    reset_action.setEnabled(can_edit)
                    reset_action.triggered.connect(
                        lambda _checked=False: self._api.set_component_color(component_id, None)
                    )
                menu.addSeparator()

        rename_action = menu.addAction(
            get_icon("edit"), translate("ProjectExplorerContextMenu", "Rename")
        )
        rename_action.setEnabled(can_edit)
        rename_action.triggered.connect(lambda _checked=False: self._tree.editItem(item, 0))
        delete_action = menu.addAction(
            get_icon("remove"), translate("ProjectExplorerContextMenu", "Delete")
        )
        delete_action.setEnabled(can_edit)
        delete_action.triggered.connect(lambda _checked=False: self._ops.delete_item(item))
        return menu

    def _choose_component_color(self, component_id: str) -> None:
        current = QColor(self._api.component_color(component_id))
        # Opened from the context menu: the popup shows where the menu was.
        chosen = pick_color(
            current,
            QCursor.pos(),
            translate("ProjectExplorerContextMenu", "Component Color"),
            self._tree,
        )
        if chosen is not None:
            self._api.set_component_color(component_id, chosen.name().upper())

    @staticmethod
    def _add_contributed_item(menu: QMenu, contribution: ComponentMenuItemContribution) -> None:
        icon = get_icon(contribution.icon) if contribution.icon is not None else QIcon()
        if contribution.children:
            submenu = menu.addMenu(icon, contribution.title)
            submenu.setEnabled(contribution.enabled)
            submenu.setToolTipsVisible(True)
            if contribution.tooltip:
                submenu.menuAction().setToolTip(contribution.tooltip)
            for child in contribution.children:
                ProjectExplorerContextMenu._add_contributed_item(submenu, child)
            return
        action = menu.addAction(icon, contribution.title)
        action.setEnabled(contribution.enabled)
        if contribution.tooltip:
            action.setToolTip(contribution.tooltip)
        callback = contribution.callback
        if callback is not None:
            action.triggered.connect(lambda _checked=False: callback())

    def open_virtual_context_menu(self, item: QTreeWidgetItem, position: QPoint) -> None:
        contribution = self._tree._project_contributions.get(
            item
        ) or self._tree._component_contributions.get(item)
        if contribution is None or (contribution.rename is None and contribution.delete is None):
            return
        menu = QMenu(self._tree)
        rename_action = (
            menu.addAction(get_icon("edit"), translate("ProjectExplorerContextMenu", "Rename"))
            if contribution.rename
            else None
        )
        delete_action = (
            menu.addAction(get_icon("remove"), translate("ProjectExplorerContextMenu", "Delete"))
            if contribution.delete
            else None
        )
        for action in (rename_action, delete_action):
            if action is not None:
                action.setEnabled(self._ops.can_edit_project())
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if rename_action is not None and chosen is rename_action:
            self._tree.editItem(item, 0)
        elif delete_action is not None and chosen is delete_action:
            self._ops.delete_item(item)

    def open_analysis_config_menu(
        self,
        item: QTreeWidgetItem,
        element: dict[str, Any],
        position: QPoint,
        can_edit: bool,
    ) -> None:
        menu = QMenu(self._tree)
        config_id = str(element["config_id"])

        run_act = menu.addAction(
            get_icon("play"), translate("ProjectExplorerContextMenu", "Run Analysis")
        )
        menu.addSeparator()
        rename_act = menu.addAction(
            get_icon("edit"), translate("ProjectExplorerContextMenu", "Rename")
        )
        rename_act.setEnabled(can_edit)
        del_act = menu.addAction(
            get_icon("remove"), translate("ProjectExplorerContextMenu", "Delete")
        )
        del_act.setEnabled(can_edit)

        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is run_act:
            self._ops.run_analysis(config_id)
        elif chosen is rename_act:
            self._tree.editItem(item, 0)
        elif chosen is del_act:
            self._ops.delete_item(item)

    def open_scripts_group_menu(self, position: QPoint, can_edit: bool) -> None:
        """The toolbar's script commands, for the selected script."""
        script = selected_script(self._api)
        menu = QMenu(self._tree)
        new_act = menu.addAction(
            get_icon("script"), translate("ProjectExplorerContextMenu", "New Script")
        )
        new_act.setEnabled(can_edit)
        run_act = menu.addAction(
            get_icon("play"), translate("ProjectExplorerContextMenu", "Run Script")
        )
        run_act.setEnabled(can_edit and script is not None)
        save_act = menu.addAction(
            get_icon("save_as"), translate("ProjectExplorerContextMenu", "Save Script As…")
        )
        save_act.setEnabled(script is not None)
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is new_act:
            self._ops.new_script()
        elif chosen is run_act:
            self._api.publish(StudioEvents.SCRIPT_RUN_ASKED, script)
        elif chosen is save_act and script is not None:
            self._ops.save_script_as(script)

    def open_script_menu(
        self,
        item: QTreeWidgetItem,
        element: dict[str, Any],
        position: QPoint,
        can_edit: bool,
    ) -> None:
        script = str(element["id"])
        there, own = not element["missing"], script in self._api.scripts()
        menu = QMenu(self._tree)
        run_act = menu.addAction(
            get_icon("play"), translate("ProjectExplorerContextMenu", "Run Script")
        )
        run_act.setEnabled(can_edit and there)
        save_act = menu.addAction(
            get_icon("save_as"), translate("ProjectExplorerContextMenu", "Save Script As…")
        )
        save_act.setEnabled(there)
        menu.addSeparator()
        vscode_act = menu.addAction(
            get_icon("launch"), translate("ProjectExplorerContextMenu", "Open in VS Code")
        )
        rename_act = menu.addAction(
            get_icon("edit"), translate("ProjectExplorerContextMenu", "Rename")
        )
        duplicate_act = menu.addAction(
            get_icon("copy"), translate("ProjectExplorerContextMenu", "Duplicate")
        )
        for action in (vscode_act, rename_act, duplicate_act):
            action.setEnabled(can_edit and own)
        menu.addSeparator()
        delete_act = menu.addAction(
            get_icon("remove"), translate("ProjectExplorerContextMenu", "Delete")
        )
        delete_act.setEnabled(can_edit)
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is run_act:
            self._api.publish(StudioEvents.SCRIPT_RUN_ASKED, script)
        elif chosen is save_act:
            self._ops.save_script_as(script)
        elif chosen is vscode_act:
            self._api.publish(StudioEvents.SCRIPT_VSCODE_ASKED, script)
        elif chosen is rename_act:
            self._tree.editItem(item, 0)
        elif chosen is duplicate_act:
            self._ops.duplicate_script(script)
        elif chosen is delete_act:
            self._ops.delete_item(item)

    def open_analysis_plots_group_menu(
        self,
        item: QTreeWidgetItem,
        element: dict[str, Any] | None,
        position: QPoint,
        can_edit: bool,
    ) -> None:
        elem = element or self._tree._element_map.get(item)
        menu = QMenu(self._tree)
        open_all_act = menu.addAction(
            get_icon("chart--line"), translate("ProjectExplorerContextMenu", "Open All Plots")
        )
        menu.addSeparator()
        add_plot_act = menu.addAction(
            get_icon("add"), translate("ProjectExplorerContextMenu", "Add Plot…")
        )
        add_plot_act.setEnabled(can_edit)
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is open_all_act:
            if elem:
                self._api.set_selection(elem)
        elif chosen is add_plot_act:
            self._ops.add_plot_action(elem)

    def open_analysis_tables_group_menu(
        self,
        item: QTreeWidgetItem,
        element: dict[str, Any] | None,
        position: QPoint,
        can_edit: bool,
    ) -> None:
        elem = element or self._tree._element_map.get(item)
        menu = QMenu(self._tree)
        open_all_act = menu.addAction(
            get_icon("table"), translate("ProjectExplorerContextMenu", "Open All Tables")
        )
        menu.addSeparator()
        add_plot_act = menu.addAction(
            get_icon("add"), translate("ProjectExplorerContextMenu", "Add Plot…")
        )
        add_plot_act.setEnabled(can_edit)
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is open_all_act:
            if elem:
                self._api.set_selection(elem)
        elif chosen is add_plot_act:
            self._ops.add_plot_action(elem)

    def open_output_result_menu(
        self, item: QTreeWidgetItem, element: dict[str, Any], position: QPoint, can_edit: bool
    ) -> None:
        """Open all of an output step's tables, which sit right under it, or delete it."""
        menu = QMenu(self._tree)
        open_all_act = None
        if item.childCount():
            open_all_act = menu.addAction(
                get_icon("table"), translate("ProjectExplorerContextMenu", "Open All Tables")
            )
            menu.addSeparator()
        delete_act = menu.addAction(
            get_icon("remove"), translate("ProjectExplorerContextMenu", "Delete")
        )
        delete_act.setEnabled(can_edit)
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is delete_act:
            self._ops.delete_item(item)
        elif chosen is not None and chosen is open_all_act:
            self._api.set_selection(
                {
                    "kind": "analysis_tables_group",
                    "id": f"{element['id']}:tables",
                    "result_id": element["result_id"],
                    "output_id": element["output_id"],
                }
            )

    def open_output_menu(self, item: QTreeWidgetItem, position: QPoint, can_edit: bool) -> None:
        menu = QMenu(self._tree)
        rename_act = menu.addAction(
            get_icon("edit"), translate("ProjectExplorerContextMenu", "Rename")
        )
        delete_act = menu.addAction(
            get_icon("remove"), translate("ProjectExplorerContextMenu", "Delete")
        )
        rename_act.setEnabled(can_edit)
        delete_act.setEnabled(can_edit)
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is rename_act:
            self._tree.editItem(item, 0)
        elif chosen is delete_act:
            self._ops.delete_item(item)

    def open_analysis_table_menu(
        self,
        _item: QTreeWidgetItem,
        element: dict[str, Any],
        position: QPoint,
        can_edit: bool,
    ) -> None:
        menu = QMenu(self._tree)
        open_act = menu.addAction(
            get_icon("data-table"), translate("ProjectExplorerContextMenu", "Open Table")
        )
        add_plot_act = None
        if not element.get("output_id"):
            menu.addSeparator()
            add_plot_act = menu.addAction(
                get_icon("add"), translate("ProjectExplorerContextMenu", "Add Plot…")
            )
            add_plot_act.setEnabled(can_edit)
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is open_act:
            self._api.set_selection(element)
        elif chosen is not None and chosen is add_plot_act:
            self._ops.add_plot_action(element)

    def open_analysis_plot_menu(
        self,
        _item: QTreeWidgetItem,
        element: dict[str, Any],
        position: QPoint,
        can_edit: bool,
    ) -> None:
        menu = QMenu(self._tree)
        open_act = menu.addAction(
            get_icon("chart--column"), translate("ProjectExplorerContextMenu", "Open Plot")
        )
        menu.addSeparator()
        del_act = menu.addAction(
            get_icon("remove"), translate("ProjectExplorerContextMenu", "Delete")
        )
        del_act.setEnabled(can_edit)
        chosen = menu.exec(self._tree.viewport().mapToGlobal(position))
        if chosen is open_act:
            self._api.set_selection(element)
        elif chosen is del_act:
            self._ops.delete_plot_action(element)
