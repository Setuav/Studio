from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtWidgets import QDockWidget

from setuav_studio.settings import load_settings, remove_settings, save_settings

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.shell.window import MainWindow


class LayoutManager:
    """Manages unified workbench dock layout and window geometry."""

    LAYOUT_VERSION = 6
    LAYOUT_DEFAULTS_KEY = "workbench_layout_version"

    def __init__(self, window: MainWindow, api: StudioAPI) -> None:
        self._window = window
        self._api = api
        self.restoring_layout = False
        self.layout_save_scheduled = False
        self.layout_persistence_enabled = False

    def restore_window_geometry(self) -> None:
        """Restore only the top-level window geometry."""
        geometry = stored_bytes("main_window/geometry")
        if geometry is not None:
            self._window.restoreGeometry(geometry)

    def restore_dock_layout(self) -> None:
        """Restore the unified dock layout from settings, or apply default layout."""
        self._check_version_reset()

        saved_state = stored_bytes("main_window/state")
        self.restoring_layout = True
        try:
            restored = False
            if saved_state is not None:
                restored = self._window.restoreState(saved_state, self.LAYOUT_VERSION)
            if not restored:
                self.apply_default_layout()
        finally:
            self.restoring_layout = False
        self._window.capture_normal_state()

    def _check_version_reset(self) -> None:
        """Clear saved dock state when layout version upgrades."""
        if str(load_settings().get(self.LAYOUT_DEFAULTS_KEY, "")) == str(self.LAYOUT_VERSION):
            return
        remove_settings("main_window/state")
        save_settings({self.LAYOUT_DEFAULTS_KEY: self.LAYOUT_VERSION})

    def apply_default_layout(self) -> None:
        """Arrange panels into standard unified CAE workbench positions."""
        panels = self._window._panels

        tree_dock = self.dock("studio:project-explorer")
        prop_dock = self.dock("studio:properties")

        # Explorer on the left and Properties on the right of the view area, which
        # takes the rest of the width.
        sides = (
            (tree_dock, Qt.DockWidgetArea.LeftDockWidgetArea, 260),
            (prop_dock, Qt.DockWidgetArea.RightDockWidgetArea, 480),
        )
        for dock, area, width in sides:
            if dock is None:
                continue
            dock.setFloating(False)
            self._window.addDockWidget(area, dock)
            dock.show()
            self._window.resizeDocks([dock], [width], Qt.Orientation.Horizontal)

        # The view area's own panels, such as the 3D Viewer, open again.
        for panel_id, (panel_contrib, _widget) in self._window._view_panels.items():
            if panel_contrib.default_visible:
                self._window.open_view_panel(panel_id)

        # Ensure all registered docks are shown unless explicitly configured hidden
        for _cid, (panel_contrib, dock) in panels.items():
            if dock not in (tree_dock, prop_dock):
                if panel_contrib.default_visible:
                    dock.show()
                else:
                    dock.hide()

    def schedule_layout_save(self, *_signal_args: object) -> None:
        """Schedule saving the current dock layout to persistent settings."""
        if (
            not self.layout_persistence_enabled
            or self.restoring_layout
            or self._window.isMaximized()
            or self._window.isFullScreen()
        ):
            return
        if self.layout_save_scheduled:
            return
        self.layout_save_scheduled = True
        QTimer.singleShot(0, self.save_layout)

    def save_layout(self) -> None:
        """Save the current dock layout state."""
        self.layout_save_scheduled = False
        if self.restoring_layout or self._window.isMaximized() or self._window.isFullScreen():
            return
        store_bytes("main_window/state", self._window.saveState(self.LAYOUT_VERSION))

    def enable_layout_persistence(self) -> None:
        self.layout_persistence_enabled = True

    def reset_layout(self) -> None:
        """Reset the dock layout to the standard default configuration."""
        remove_settings("main_window/state")
        self.restoring_layout = True
        try:
            self.apply_default_layout()
        finally:
            self.restoring_layout = False
        self._window.capture_normal_state()
        self.save_layout()

    def dock(self, panel_id: str) -> QDockWidget | None:
        return self._window.findChild(QDockWidget, panel_id)


def stored_bytes(key: str) -> QByteArray | None:
    """The Qt byte array stored under ``key`` as base64 text, such as a window's geometry."""
    value = load_settings().get(key)
    if not isinstance(value, str) or not value:
        return None
    try:
        raw = value.encode("ascii")
    except UnicodeEncodeError:
        return None
    return QByteArray.fromBase64(raw)


def store_bytes(key: str, data: QByteArray) -> None:
    """Store the Qt byte array ``data`` under ``key`` as base64 text."""
    save_settings({key: bytes(data.toBase64().data()).decode("ascii")})


__all__ = ["LayoutManager", "store_bytes", "stored_bytes"]
