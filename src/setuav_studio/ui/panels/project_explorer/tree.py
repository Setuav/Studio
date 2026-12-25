from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QModelIndex, QPoint, QSignalBlocker, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QTreeWidget,
    QTreeWidgetItem,
)

from setuav_studio.api.events import StudioEvents
from setuav_studio.model.constraint import ConstraintChecker
from setuav_studio.project.scripts import is_registered, name_of, scripts_of
from setuav_studio.ui.language import shown
from setuav_studio.ui.panels.project_explorer.context_menu import (
    ProjectExplorerContextMenu,
)
from setuav_studio.ui.panels.project_explorer.operations import (
    ProjectExplorerOperations,
)
from setuav_studio.ui.panels.project_explorer.style import (
    BASE_TOOLTIP_ROLE,
    DESCENDANT_PROBLEM_ROLE,
    PROBLEM_SEVERITY_ROLE,
    ProjectExplorerDelegate,
)
from setuav_studio.ui.panels.project_explorer.tree_builder import (
    ProjectTreeBuilder,
)

if TYPE_CHECKING:
    from collections.abc import Collection

    from setuav_studio.api import (
        ComponentTreeNodeContribution,
        ProjectTreeNodeContribution,
        StudioAPI,
    )
    from setuav_studio.project import ProjectDocument


class ProjectExplorer(QTreeWidget):
    """Clean, single-column model tree with hierarchy."""

    def __init__(self, api: StudioAPI) -> None:
        super().__init__()
        self.setColumnCount(1)
        self.setHeaderHidden(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setAlternatingRowColors(False)
        self.setAnimated(False)
        self.setIndentation(20)
        self.setRootIsDecorated(True)
        self.setUniformRowHeights(True)
        self.setIconSize(QSize(18, 18))
        self.setItemDelegate(ProjectExplorerDelegate(self))

        self._api = api
        self._checker = ConstraintChecker(worded=shown)
        self._item_map: dict[str, QTreeWidgetItem] = {}
        self._element_map: dict[QTreeWidgetItem, dict[str, Any]] = {}
        self._vehicle_item: QTreeWidgetItem | None = None
        self._parameters_group_item: QTreeWidgetItem | None = None
        self._constraints_group_item: QTreeWidgetItem | None = None
        self._analysis_group_item: QTreeWidgetItem | None = None
        self._scripts_group_item: QTreeWidgetItem | None = None
        self._virtual_items: set[QTreeWidgetItem] = set()
        self._project_contributions: dict[
            QTreeWidgetItem,
            ProjectTreeNodeContribution,
        ] = {}
        self._component_contributions: dict[
            QTreeWidgetItem,
            ComponentTreeNodeContribution,
        ] = {}
        self._query = ""
        self._saved_components: dict[str, dict[str, Any]] = {}
        self._saved_parameters: dict[str, Any] = {}
        self._saved_records: dict[str, dict[str, Any]] = {}
        self._saved_solver_configs: dict[str, dict[str, Any]] = {}
        self._saved_scripts: dict[str, dict[str, Any]] = {}

        self._ops = ProjectExplorerOperations(self, api)
        self._builder = ProjectTreeBuilder(self, api)
        self._context_menu = ProjectExplorerContextMenu(self, api, self._ops)

        self.currentItemChanged.connect(self._publish_selection)
        self.itemClicked.connect(self._on_item_clicked)
        self.itemChanged.connect(self._rename_item)
        self.customContextMenuRequested.connect(self._open_context_menu)

        api.on_project_changed(self.set_project)
        api.on_project_content_changed(self.refresh_project)
        api.on_selection_changed(self._sync_selection)
        api.on_modified_changed(self._on_modified_changed)
        api.subscribe(StudioEvents.UNITS_CHANGED, self._on_units_changed)
        api.subscribe(StudioEvents.PROBLEMS_CHANGED, self._on_problems_changed)
        api.subscribe(StudioEvents.SCRIPT_RUN_CHANGED, lambda _script: self.refresh_project())

    def _on_problems_changed(self, _payload: object = None) -> None:
        self._refresh_problem_markers()

    def _on_units_changed(self, _payload: object = None) -> None:
        self.refresh_project()

    def set_project(self, project: ProjectDocument) -> None:
        self._capture_saved_state(project)
        self._rebuild_project(project, preserve_expansion=False)

    def refresh_project(self, project: ProjectDocument | None = None) -> None:
        current_project = project or self._api.project
        if current_project is not None:
            self._rebuild_project(current_project, preserve_expansion=True)

    def _rebuild_project(
        self,
        project: ProjectDocument,
        *,
        preserve_expansion: bool = True,
    ) -> None:
        self._builder.rebuild_project(project, preserve_expansion=preserve_expansion)
        self._refresh_problem_markers()
        if self._query:
            self.filter_items(self._query)

    def _collect_target_problems(self) -> dict[str, tuple[str, list[str]]]:
        """Map target component/record IDs to ``(highest_severity, messages)``."""
        rank = {"info": 1, "warning": 2, "error": 3}
        found: dict[str, tuple[str, list[str]]] = {}

        def record(target: str | None, severity: str, message: str) -> None:
            if not target or severity not in rank:
                return
            current_sev, msgs = found.get(target, (severity, []))
            if rank[severity] > rank[current_sev]:
                current_sev = severity
            if message not in msgs:
                msgs.append(message)
            found[target] = (current_sev, msgs)

        project = self._api.project
        if project is not None:
            for diag in project.expression_diagnostics:
                record(
                    diag.get("component_id") or None,
                    str(diag.get("severity", "error")),
                    str(diag.get("message", "")),
                )
            for result in self._checker.check_all(project.data, api=self._api):
                severity = result.problem_severity
                if severity is not None:
                    record(result.id, severity, result.message)
        for problem in self._api.plugin_problems():
            record(problem.target, problem.severity, problem.message)
        return found

    def _refresh_problem_markers(self) -> None:
        rank = {"info": 1, "warning": 2, "error": 3}
        by_target = self._collect_target_problems()

        def apply(item: QTreeWidgetItem) -> str | None:
            element = self._element_map.get(item)
            target_id = str(element.get("id") or "") if isinstance(element, dict) else ""
            base_tooltip = item.data(0, BASE_TOOLTIP_ROLE)
            if base_tooltip is None:
                base_tooltip = item.toolTip(0)
                item.setData(0, BASE_TOOLTIP_ROLE, base_tooltip)

            info = by_target.get(target_id) if target_id else None
            own_sev: str | None = info[0] if info is not None else None
            item.setData(0, PROBLEM_SEVERITY_ROLE, own_sev)
            if info is not None:
                problem_text = "\n".join(info[1])
                tooltip = f"{base_tooltip}\n{problem_text}" if base_tooltip else problem_text
                item.setToolTip(0, tooltip)
            else:
                item.setToolTip(0, str(base_tooltip))

            child_sev: str | None = None
            for i in range(item.childCount()):
                child = item.child(i)
                if child is None:
                    continue
                sub = apply(child)
                if sub is not None and (child_sev is None or rank[sub] > rank[child_sev]):
                    child_sev = sub
            item.setData(0, DESCENDANT_PROBLEM_ROLE, child_sev)

            if own_sev is None:
                return child_sev
            if child_sev is None or rank[own_sev] >= rank[child_sev]:
                return own_sev
            return child_sev

        # An item tells of any change as itemChanged, which here is a new name typed in.
        with QSignalBlocker(self):
            for i in range(self.topLevelItemCount()):
                top_level = self.topLevelItem(i)
                if top_level is not None:
                    apply(top_level)
        self.viewport().update()

    def hide_components(self, component_ids: Collection[str]) -> None:
        """Hide the rows of components that are being deleted, until the
        rebuild after the edit drops them."""
        for component_id in component_ids:
            item = self._item_map.get(component_id)
            if item is not None:
                item.setHidden(True)

    def _selected_id(self) -> str | None:
        current_selection = self._api.current_selection
        return current_selection.get("id") if isinstance(current_selection, dict) else None

    def _restore_tree_selection(self, selection_id: str | None) -> dict[str, Any] | None:
        if selection_id:
            if selection_id in self._item_map:
                selected_item = self._item_map[selection_id]
                selected_item.setSelected(True)
                self.setCurrentItem(selected_item)
                return self._element_map.get(selected_item)

            for item, elem in self._element_map.items():
                if isinstance(elem, dict) and elem.get("id") == selection_id:
                    item.setSelected(True)
                    self.setCurrentItem(item)
                    return elem

        self.clearSelection()
        self.setCurrentIndex(QModelIndex())
        return None

    def _capture_saved_state(self, project: ProjectDocument) -> None:
        self._saved_components = self._snapshot_collection(project, "components")
        self._saved_parameters = deepcopy(project.data.get("parameters", {}))
        self._saved_records = self._snapshot_collection(project, "records")
        self._saved_solver_configs = {
            cid: deepcopy(cfg.to_dict()) for cid, cfg in project.solver_configs.items()
        }
        self._saved_scripts = deepcopy(scripts_of(project.data))

    @staticmethod
    def _snapshot_collection(
        project: ProjectDocument,
        collection_name: str,
    ) -> dict[str, dict[str, Any]]:
        collection = project.data.get(collection_name)
        if not isinstance(collection, list):
            return {}
        return {
            element_id: deepcopy(element)
            for element in collection
            if isinstance(element, dict) and (element_id := str(element.get("id") or ""))
        }

    def _apply_modified_color(
        self,
        item: QTreeWidgetItem,
        element: dict[str, Any],
        saved_elements: dict[str, dict[str, Any]],
    ) -> None:
        project = self._api.project
        if project is None or not project.modified:
            return
        element_id = str(element.get("id") or "")
        if element_id and saved_elements.get(element_id) != element:
            from setuav_studio.ui.style.theme import status_color

            item.setForeground(
                0,
                QBrush(QColor(status_color("warning"))),
            )

    def _on_modified_changed(self, modified: bool) -> None:
        project = self._api.project
        if project is None:
            return
        if not modified:
            self._capture_saved_state(project)
        self._refresh_modified_colors()

    def _is_script_modified(self, script: str) -> bool:
        """Whether ``script`` of the project differs from the saved one."""
        project = self._api.project
        if project is None or not project.modified or is_registered(script):
            return False
        name = name_of(script)
        return scripts_of(project.data).get(name) != self._saved_scripts.get(name)

    def _is_element_modified(
        self,
        element: dict[str, Any],
        project: ProjectDocument | None,
    ) -> bool:
        kind = element.get("kind")
        if kind == "parameter":
            key = element.get("key")
            saved_value = self._saved_parameters.get(key) if isinstance(key, str) else None
            return saved_value != element.get("value")
        if kind == "constraint":
            cid = str(element.get("id") or "")
            return self._saved_records.get(cid) != (project.get_record(cid) if project else None)
        if kind == "analysis_config":
            cid = str(element.get("id") or "")
            current_cfg = project.get_solver_config(cid) if project else None
            current_dict = current_cfg.to_dict() if current_cfg else None
            return self._saved_solver_configs.get(cid) != current_dict
        if kind == "script":
            return self._is_script_modified(str(element["id"]))
        if kind in ("analysis_table", "analysis_plot", "output", "output_result"):
            return False

        element_id = str(element.get("id") or "")
        if not element_id:
            return False
        if element_id in self._saved_components:
            return self._saved_components[element_id] != element

        components = project.data.get("components", []) if project else []
        return any(c.get("id") == element_id for c in components if isinstance(c, dict))

    def _refresh_modified_colors(self) -> None:
        from setuav_studio.ui.style.theme import status_color

        project = self._api.project
        is_clean = project is None or not project.modified

        with QSignalBlocker(self):
            for item, element in list(self._element_map.items()):
                try:
                    _ = item.text(0)
                except RuntimeError:
                    continue

                if is_clean:
                    item.setData(0, Qt.ItemDataRole.ForegroundRole, None)
                    continue

                is_modified = (
                    item not in self._virtual_items
                    and isinstance(element, dict)
                    and self._is_element_modified(element, project)
                )

                if is_modified:
                    item.setForeground(0, QBrush(QColor(status_color("warning"))))
                else:
                    item.setData(0, Qt.ItemDataRole.ForegroundRole, None)

    def filter_items(self, query: str) -> None:
        """Filter tree items based on search query, also after the tree is built anew."""
        self._query = query
        q = query.strip().lower()

        def apply_filter(item: QTreeWidgetItem) -> bool:
            name = item.text(0).lower()
            tooltip = item.toolTip(0).lower()
            matches_self = (q in name) or (q in tooltip) if q else True

            child_matched = False
            for i in range(item.childCount()):
                child = item.child(i)
                assert child is not None
                if apply_filter(child):
                    child_matched = True

            visible = matches_self or child_matched
            item.setHidden(not visible)
            if visible and q:
                item.setExpanded(True)
            return visible

        for i in range(self.topLevelItemCount()):
            top_level = self.topLevelItem(i)
            assert top_level is not None
            apply_filter(top_level)

    def _on_item_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        self._publish_selection(item, None)

    def _group_items(self) -> tuple[QTreeWidgetItem | None, ...]:
        """The groups with menus of their own, which are no selection."""
        return (
            self._parameters_group_item,
            self._constraints_group_item,
            self._analysis_group_item,
            self._scripts_group_item,
        )

    def _publish_selection(
        self,
        current: QTreeWidgetItem | None,
        _previous: QTreeWidgetItem | None,
    ) -> None:
        if current in self._group_items():
            self._api.set_selection(None)
            return
        element = self._element_map.get(current) if current else None
        if isinstance(element, dict):
            kind = element.get("kind")
            if kind == "analysis_config":
                self._api.set_current_solver_config(str(element["config_id"]))
        self._api.set_selection(element)

    def _sync_selection(self, selection: object | None) -> None:
        if selection is None:
            if self.currentItem() in self._group_items():
                return
            self.clearSelection()
            self.setCurrentIndex(QModelIndex())
            return
        elem_id = selection.get("id") if isinstance(selection, dict) else None
        if not isinstance(elem_id, str):
            self.clearSelection()
            self.setCurrentIndex(QModelIndex())
            return
        item = self._item_map.get(elem_id)
        if item is None:
            for itm, elem in self._element_map.items():
                if isinstance(elem, dict) and elem.get("id") == elem_id:
                    item = itm
                    break
        if item is not None:
            if self.currentItem() is not item:
                item.setSelected(True)
                self.setCurrentItem(item)
            self.scrollToItem(item)
        else:
            self.clearSelection()

    def delete_selected(self) -> bool:
        """Delete the currently selected tree item if one is selected."""
        item = self.currentItem()
        if item is None:
            selected = self.selectedItems()
            item = selected[0] if selected else None
        if item is None:
            return False
        self._ops.delete_item(item)
        return True

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if (
            event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)
            and self.state() != QAbstractItemView.State.EditingState
        ):
            self.delete_selected()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _open_context_menu(self, position: QPoint) -> None:
        self._context_menu.open_context_menu(position)

    def _rename_item(self, item: QTreeWidgetItem, column: int) -> None:
        self._ops.rename_item(item, column)

    def _can_edit_project(self) -> bool:
        return self._ops.can_edit_project()
