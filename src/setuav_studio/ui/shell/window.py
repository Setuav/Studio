from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QByteArray, QChildEvent, QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QMainWindow,
    QMenuBar,
    QTabBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api import StudioEvents
from setuav_studio.ui.api import PanelContribution, StudioUI
from setuav_studio.ui.panels.results import ResultViews
from setuav_studio.ui.panels.scripts import ScriptViews
from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.carbon import TextRole, text_font

from .actions import ActionManager
from .layout_manager import LayoutManager, store_bytes
from .native_registrations import register_native_contributions
from .project_controller import ProjectController
from .status_bar import StatusBarManager
from .title_bar import TitleBar
from .toolbar_manager import ToolbarManager
from .updates import UpdateNotifier
from .view_area import ViewArea

if TYPE_CHECKING:
    from setuav_studio.api import (
        StudioAPI,
    )
    from setuav_studio.project import ProjectDocument

logger = logging.getLogger(__name__)


class _NoTitleBar(QWidget):
    """An empty title bar: hides a tabbed panel's own."""

    def sizeHint(self) -> QSize:
        return QSize(0, 0)


class MainWindow(QMainWindow):
    """Main application shell coordinating workbench layout, toolbar, project, and actions."""

    def __init__(self, api: StudioAPI) -> None:
        super().__init__()
        self._api = api
        self._host = api._host
        self._ui_host = StudioUI(api)._host
        self._panels: dict[str, tuple[PanelContribution, QDockWidget]] = {}
        # Panels shown as tabs of the view area, such as the 3D Viewer.
        self._view_panels: dict[str, tuple[PanelContribution, QWidget]] = {}
        self._normal_geometry: QByteArray | None = None
        self._normal_dock_state: QByteArray | None = None
        self._was_maximized: bool = False
        # What close_after runs before the window closes.
        self._before_closing: Callable[[], bool] = lambda: True
        # The normal geometry is recorded a moment after a resize or move. Entering
        # full screen or maximizing can resize the window before its state changes;
        # the state change cancels the pending record, so that size is never kept.
        self._normal_capture = QTimer(self)
        self._normal_capture.setSingleShot(True)
        self._normal_capture.setInterval(200)
        self._normal_capture.timeout.connect(self._capture_normal_state)

        # Register built-in native UI contributions (Explorer, Properties, Parameters, Editors, Settings)
        register_native_contributions(api)

        # The window draws its own Carbon title bar, which holds the menu bar.
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.title_bar = TitleBar(self)
        self.setMenuWidget(self.title_bar)
        # Tool bars, panels and the status bar share layer-01; the title bar and
        # the gaps between panels show the background.
        carbon.mark_layer(self)

        self.setDockNestingEnabled(True)
        # Tabbed panels show their tabs on top, in place of their title bars.
        self.setTabPosition(Qt.DockWidgetArea.AllDockWidgetAreas, QTabWidget.TabPosition.North)
        self._dock_title_sync = QTimer(self)
        self._dock_title_sync.setSingleShot(True)
        self._dock_title_sync.timeout.connect(self.sync_dock_title_bars)
        # The center holds the 3D Viewer and the open tables, plots and scripts as tabs;
        # the other panels dock around it.
        self.view_area = ViewArea(self)
        self.view_area.view_closed.connect(self._on_view_closed)
        self.setCentralWidget(self.view_area)
        self.result_views = ResultViews(api, self.view_area)

        # Initialize sub-managers
        self.project_controller = ProjectController(self, api)
        self.script_views = ScriptViews(api, self.view_area, self.project_controller.save_project)
        self.toolbar_manager = ToolbarManager(self, api)
        self.layout_manager = LayoutManager(self, api)
        self.status_manager = StatusBarManager(self, api)
        self.action_manager = ActionManager(self, api)
        self.update_notifier = UpdateNotifier(self)
        self.toolbar_manager.setup_standard_actions(
            self.action_manager.new_project_action,
            self.action_manager.open_action,
            self.action_manager.save_action,
            self.action_manager.undo_action,
            self.action_manager.redo_action,
        )

        # Host bridge bindings
        self._ui_host.bind_panel_handlers(
            self._register_panel, self._unregister_panel, self._show_panel_by_id
        )
        self._ui_host.bind_toolbar_handlers(
            self.toolbar_manager.register_toolbar_item,
            self.toolbar_manager.unregister_toolbar_item,
            self.toolbar_manager.update_toolbar_states,
        )
        self._ui_host.bind_action_handlers(
            self.action_manager.register_action, self.action_manager.unregister_action
        )

        self.setWindowTitle(self.tr("Setuav Studio"))
        self.resize(1280, 720)

        self._api.on_modified_changed(self._on_modified_changed)
        self._api.on_project_content_changed(self._on_project_content_changed)
        self._api.on_selection_changed(self._on_toolbar_context_changed)
        self._api.subscribe(StudioEvents.SCRIPT_RUN_CHANGED, self._on_script_run_changed)
        from setuav_studio.ui.widget.table import ExpressionFocusTracker

        ExpressionFocusTracker.add_listener(self.toolbar_manager.update_toolbar_states)
        self.destroyed.connect(self._detach_api_listeners)

    def menuBar(self) -> QMenuBar:
        """The menu bar inside the title bar."""
        return self.title_bar.menu_bar

    # Panel Management
    def _register_panel(self, contribution: PanelContribution) -> None:
        if contribution.id in self._panels:
            logger.info(
                "Panel '%s' already registered, skipping duplicate contribution.",
                contribution.id,
            )
            return
        if contribution.central:
            self._register_view_panel(contribution)
            return
        dock = QDockWidget(contribution.title, self)
        dock.setFont(text_font(TextRole.BODY))
        dock.setObjectName(contribution.id)
        dock.setWidget(self._wrap_panel(contribution.factory()))
        self.addDockWidget(contribution.area, dock)
        if not contribution.default_visible:
            dock.hide()
        self._panels[contribution.id] = (contribution, dock)

        action = QAction(contribution.title, self)
        action.setCheckable(True)
        action.setChecked(contribution.default_visible)
        action.toggled.connect(lambda checked, d=dock: d.setVisible(checked))
        action.toggled.connect(
            lambda _checked, pid=contribution.id: self.action_manager.update_panel_action_icon(pid)
        )
        dock.visibilityChanged.connect(
            lambda _visible=False, pid=contribution.id: self.action_manager.sync_panel_action(pid)
        )
        dock.dockLocationChanged.connect(self._on_dock_layout_changed)
        dock.topLevelChanged.connect(self._on_dock_layout_changed)
        dock.visibilityChanged.connect(self._on_dock_layout_changed)
        dock.installEventFilter(self)
        self.action_manager.panel_actions[contribution.id] = action
        self.action_manager.update_panel_action_icon(contribution.id)

        self.action_manager.update_view_menu()

    def _register_view_panel(self, contribution: PanelContribution) -> None:
        if contribution.id in self._view_panels:
            logger.info(
                "Panel '%s' already registered, skipping duplicate contribution.",
                contribution.id,
            )
            return
        widget = contribution.factory()
        widget.setParent(self.view_area)
        self._view_panels[contribution.id] = (contribution, widget)
        if contribution.default_visible:
            self.open_view_panel(contribution.id)
        else:
            widget.hide()

        action = QAction(contribution.title, self)
        action.setCheckable(True)
        action.setChecked(self.view_area.has_view(contribution.id))
        action.toggled.connect(
            lambda checked, pid=contribution.id: self._set_view_panel_open(pid, checked)
        )
        self.action_manager.panel_actions[contribution.id] = action
        self.action_manager.update_panel_action_icon(contribution.id)
        self.action_manager.update_view_menu()

    def open_view_panel(self, panel_id: str) -> None:
        """Open a view-area panel in the first tab, or bring its tab forward."""
        entry = self._view_panels.get(panel_id)
        if entry is None or self.view_area.show_view(panel_id):
            return
        contribution, widget = entry
        self.view_area.add_view(panel_id, contribution.title, widget, index=0)
        self.action_manager.sync_panel_action(panel_id)

    def _set_view_panel_open(self, panel_id: str, open_: bool) -> None:
        if open_:
            self.open_view_panel(panel_id)
        else:
            self.view_area.close_view(panel_id)
        self.action_manager.update_panel_action_icon(panel_id)

    def _on_view_closed(self, key: str, _widget: object) -> None:
        if key in self._view_panels:
            self.action_manager.sync_panel_action(key)

    def _unregister_panel(self, panel_id: str) -> None:
        view_entry = self._view_panels.pop(panel_id, None)
        if view_entry is not None:
            self.view_area.close_view(panel_id)
            view_entry[1].deleteLater()
            action = self.action_manager.panel_actions.pop(panel_id, None)
            if action is not None:
                action.deleteLater()
            self.action_manager.update_view_menu()
            return
        entry = self._panels.pop(panel_id, None)
        if entry is None:
            return
        _, dock = entry
        dock.close()
        dock.deleteLater()
        action = self.action_manager.panel_actions.pop(panel_id, None)
        if action is not None:
            action.deleteLater()
        self.action_manager.update_view_menu()

    def _show_panel_by_id(self, panel_id: str) -> None:
        if panel_id in self._view_panels:
            self.open_view_panel(panel_id)
            return
        dock = self.layout_manager.dock(panel_id)
        if dock is not None:
            dock.show()
            dock.raise_()

    @staticmethod
    def _wrap_panel(content: QWidget) -> QWidget:
        container = QWidget()
        container.setObjectName("studioDockPanel")
        # A panel is a Carbon layer-01 surface on the window's background.
        carbon.mark_layer(container)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(content)
        return container

    # Event Handlers & Lifecycle
    def _on_modified_changed(self, _modified: bool) -> None:
        self.project_controller.update_window_title()

    def _on_project_content_changed(self, project: ProjectDocument) -> None:
        self.project_controller.update_window_title()
        self.toolbar_manager.update_toolbar_states()
        self.status_manager.evaluate_problems(project)

    def _on_script_run_changed(self, _script: object) -> None:
        self.toolbar_manager.update_toolbar_states()
        self.action_manager.sync_undo_actions()

    def _on_toolbar_context_changed(self, _selection: object | None) -> None:
        self.toolbar_manager.update_toolbar_states()

    def _detach_api_listeners(self, *_args: object) -> None:
        self._api.remove_modified_listener(self._on_modified_changed)
        self._api.remove_project_content_listener(self._on_project_content_changed)
        self._api.remove_selection_listener(self._on_toolbar_context_changed)
        from setuav_studio.ui.widget.table import ExpressionFocusTracker

        ExpressionFocusTracker.remove_listener(self.toolbar_manager.update_toolbar_states)

    def _is_normal_state(self) -> bool:
        return not (self.isMaximized() or self.isFullScreen() or self.isMinimized())

    def capture_normal_state(self) -> None:
        """Snapshot current window geometry and dock state when in normal window mode."""
        if self._is_normal_state():
            self._normal_geometry = self.saveGeometry()
            self._normal_dock_state = self.saveState(LayoutManager.LAYOUT_VERSION)

    def _capture_normal_state(self) -> None:
        if not self.layout_manager.restoring_layout:
            self.capture_normal_state()

    def sync_dock_title_bars(self) -> None:
        """Hide the title bar of a docked panel that shares a tab bar with
        others, whose tab already names it; show it again once it stands alone."""
        tabbed: set[str] = set()
        for bar in self.findChildren(QTabBar, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if not bar.isHidden() and bar.count() > 1:
                tabbed.update(bar.tabText(index) for index in range(bar.count()))
                if not bar.tabsClosable():
                    # The tab carries the close button the hidden title bar had.
                    bar.setTabsClosable(True)
                    bar.tabCloseRequested.connect(
                        lambda index, tabs=bar: self._close_tabbed_panel(tabs, index)
                    )
        for _contribution, dock in self._panels.values():
            in_tabs = not dock.isFloating() and dock.windowTitle() in tabbed
            hidden_title = isinstance(dock.titleBarWidget(), _NoTitleBar)
            if in_tabs and not hidden_title:
                dock.setTitleBarWidget(_NoTitleBar(dock))
            elif not in_tabs and hidden_title:
                old = dock.titleBarWidget()
                dock.setTitleBarWidget(None)  # type: ignore[arg-type]  # None restores Qt's bar
                old.deleteLater()

    def _close_tabbed_panel(self, bar: QTabBar, index: int) -> None:
        title = bar.tabText(index)
        for _contribution, dock in self._panels.values():
            if dock.windowTitle() == title:
                dock.close()
                return

    def _schedule_dock_title_sync(self) -> None:
        # Not restarted while pending, so a stream of dock events cannot hold it off.
        if not self._dock_title_sync.isActive():
            self._dock_title_sync.start(0)

    def _on_dock_layout_changed(self, *_args: object) -> None:
        self._schedule_dock_title_sync()
        self.layout_manager.schedule_layout_save()
        if self._is_normal_state() and not self.layout_manager.restoring_layout:
            self._normal_capture.start()

    def _restore_normal_state(self) -> None:
        if not self._is_normal_state():
            return
        self.layout_manager.restoring_layout = True
        try:
            if self._normal_geometry is not None:
                self.restoreGeometry(self._normal_geometry)
            if self._normal_dock_state is not None:
                self.restoreState(self._normal_dock_state, LayoutManager.LAYOUT_VERSION)
        finally:
            self.layout_manager.restoring_layout = False

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        if self._is_normal_state() and not self.layout_manager.restoring_layout:
            self._normal_capture.start()
        self.layout_manager.schedule_layout_save()

    def moveEvent(self, event: Any) -> None:
        super().moveEvent(event)
        if self._is_normal_state() and not self.layout_manager.restoring_layout:
            self._normal_capture.start()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.WindowStateChange:
            is_max = self.isMaximized() or self.isFullScreen()
            if is_max:
                self._normal_capture.stop()
            elif self._was_maximized:
                # Restore after the window system has applied the new state.
                QTimer.singleShot(0, self._restore_normal_state)
            self._was_maximized = is_max
        super().changeEvent(event)

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        self._schedule_dock_title_sync()
        if self._is_normal_state() and self._normal_geometry is None:
            self._normal_geometry = self.saveGeometry()
        if not self.layout_manager.layout_persistence_enabled:
            QTimer.singleShot(0, self.layout_manager.enable_layout_persistence)

    def eventFilter(self, watched: Any, event: QEvent) -> bool:
        if isinstance(watched, QDockWidget) and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Move,
        ):
            self._on_dock_layout_changed()
        elif isinstance(watched, QTabBar) and event.type() in (
            QEvent.Type.Show,
            QEvent.Type.Hide,
        ):
            # A panel tab bar appearing or going away changes which panels need titles.
            self._schedule_dock_title_sync()
        return super().eventFilter(watched, event)

    def childEvent(self, event: QChildEvent) -> None:
        super().childEvent(event)
        # A tab bar is announced as a finished widget once it is polished,
        # which happens as it is first shown.
        child = event.child()
        if event.polished() and isinstance(child, QTabBar):
            child.installEventFilter(self)
            self._schedule_dock_title_sync()

    def close_after(self, action: Callable[[], bool]) -> bool:
        """Close Studio as the user does, with ``action`` run once the project is saved or
        given up. The window stays open when the user or ``action`` says no."""
        self._before_closing = action
        try:
            return self.close()
        finally:
            self._before_closing = lambda: True

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self.project_controller.confirm_project_close() or not self._before_closing():
            event.ignore()
            return

        project = self.project_controller.project
        if project is not None:
            self._api.publish(StudioEvents.PROJECT_CLOSED, project)
            self.project_controller.project = None
        self.project_controller.update_recovery()

        self.script_views.release()
        self._api.tasks.cancel_all()
        self._detach_api_listeners()
        if not self.isMaximized() and not self.isFullScreen():
            store_bytes("main_window/geometry", self.saveGeometry())
        elif self._normal_geometry is not None:
            store_bytes("main_window/geometry", self._normal_geometry)
        self.layout_manager.save_layout()

        for _, dock in self._panels.values():
            dock.close()

        super().closeEvent(event)
        app = QApplication.instance()
        if app is not None:
            app.quit()


__all__ = ["MainWindow"]
