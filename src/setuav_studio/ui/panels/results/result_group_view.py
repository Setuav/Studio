"""Single-tab container hosting multiple analysis plots or tables in nested docks."""

from __future__ import annotations

from typing import Literal

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QDockWidget,
    QMainWindow,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class ResultDockWidget(QDockWidget):
    """Native Qt dock widget for a single analysis chart or table inside a group tab."""

    closed = Signal()

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        self.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetClosable
            | QDockWidget.DockWidgetFeature.DockWidgetMovable
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        self.closed.emit()
        super().closeEvent(event)


class ResultGroupView(QWidget):
    """Hosts multiple analysis result widgets inside one view-area tab.

    - ``layout_mode="grid"`` places panes using a progressive 2-row x 3-column dock grid
      (and tabifies panes beyond 6), matching the classic multi-plot view.
    - ``layout_mode="vertical"`` stacks panes vertically top-to-bottom with equal heights.
    """

    emptied = Signal()

    def __init__(
        self,
        layout_mode: Literal["grid", "vertical"] = "grid",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._layout_mode: Literal["grid", "vertical"] = layout_mode
        self._panes: dict[str, ResultDockWidget] = {}
        self._layout_docks: list[ResultDockWidget] = []

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self._dock_window = QMainWindow(self)
        self._dock_window.setWindowFlags(Qt.WindowType.Widget)
        self._dock_window.setDockOptions(
            QMainWindow.DockOption.AnimatedDocks | QMainWindow.DockOption.AllowNestedDocks
        )
        dummy_central = QWidget(self._dock_window)
        dummy_central.setMaximumSize(0, 0)
        self._dock_window.setCentralWidget(dummy_central)
        root_layout.addWidget(self._dock_window)
        self._dock_window.show()

    @property
    def layout_mode(self) -> Literal["grid", "vertical"]:
        return self._layout_mode

    def pane_ids(self) -> list[str]:
        return list(self._panes.keys())

    def pane_widget(self, item_id: str) -> QWidget | None:
        dock = self._panes.get(item_id)
        return dock.widget() if dock is not None else None

    def set_pane_title(self, item_id: str, title: str) -> None:
        dock = self._panes.get(item_id)
        if dock is not None:
            dock.setWindowTitle(title)

    def add_pane(self, item_id: str, title: str, widget: QWidget) -> ResultDockWidget:
        """Add ``widget`` as a dock pane under ``item_id``, or raise it if already present."""
        existing = self._panes.get(item_id)
        if existing is not None:
            existing.raise_()
            existing.setFocus()
            return existing

        dock = ResultDockWidget(title, self._dock_window)
        widget.setParent(dock)
        widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        dock.setWidget(widget)
        dock.closed.connect(lambda: self.remove_pane(item_id))

        self._panes[item_id] = dock
        if self._layout_mode == "vertical":
            self._place_dock_vertical(dock)
        else:
            self._place_dock_progressive(dock)
        return dock

    def remove_pane(self, item_id: str, *, emit_empty: bool = True) -> None:
        """Close and remove the dock pane for ``item_id``."""
        dock = self._panes.pop(item_id, None)
        if dock is None:
            return
        if dock in self._layout_docks:
            self._layout_docks.remove(dock)
        self._dock_window.removeDockWidget(dock)
        dock.setParent(None)
        dock.deleteLater()
        if not self._panes:
            self._layout_docks.clear()
            if emit_empty:
                self.emptied.emit()

    def clear(self) -> None:
        """Remove all panes without emitting ``emptied``."""
        for item_id in list(self._panes.keys()):
            self.remove_pane(item_id, emit_empty=False)

    def _safe_split(
        self,
        base: ResultDockWidget,
        target: ResultDockWidget,
        orientation: Qt.Orientation,
    ) -> None:
        if base in self._panes.values():
            self._dock_window.splitDockWidget(base, target, orientation)
        elif self._layout_docks:
            self._dock_window.splitDockWidget(self._layout_docks[-1], target, orientation)
        else:
            self._dock_window.addDockWidget(Qt.DockWidgetArea.TopDockWidgetArea, target)

    def _place_dock_vertical(self, dock: ResultDockWidget) -> None:
        """Stack docks top-to-bottom with equal heights."""
        self._layout_docks = [d for d in self._layout_docks if d in self._panes.values()]
        if not self._layout_docks:
            self._dock_window.addDockWidget(Qt.DockWidgetArea.TopDockWidgetArea, dock)
        else:
            self._safe_split(self._layout_docks[-1], dock, Qt.Orientation.Vertical)
        dock.show()
        self._layout_docks.append(dock)
        if len(self._layout_docks) > 1:
            self._dock_window.resizeDocks(
                self._layout_docks,
                [5000] * len(self._layout_docks),
                Qt.Orientation.Vertical,
            )

    def _place_dock_progressive(self, dock: ResultDockWidget) -> None:
        """Place dock into a 2-row x 3-column progressive layout (7th+ tabified)."""
        self._layout_docks = [d for d in self._layout_docks if d in self._panes.values()]
        n = len(self._layout_docks)

        if n == 0:
            self._dock_window.addDockWidget(Qt.DockWidgetArea.TopDockWidgetArea, dock)
        elif n == 1:
            d0 = self._layout_docks[0]
            self._safe_split(d0, dock, Qt.Orientation.Vertical)
            self._dock_window.resizeDocks([d0, dock], [5000, 5000], Qt.Orientation.Vertical)
        elif n == 2:
            d0, d1 = self._layout_docks[0], self._layout_docks[1]
            self._safe_split(d0, dock, Qt.Orientation.Horizontal)
            self._dock_window.resizeDocks([d0, dock], [5000, 5000], Qt.Orientation.Horizontal)
            self._dock_window.resizeDocks([d0, d1], [5000, 5000], Qt.Orientation.Vertical)
        elif n == 3:
            d0, d1, d2 = self._layout_docks[0], self._layout_docks[1], self._layout_docks[2]
            self._safe_split(d1, dock, Qt.Orientation.Horizontal)
            self._dock_window.resizeDocks([d0, d2], [5000, 5000], Qt.Orientation.Horizontal)
            self._dock_window.resizeDocks([d1, dock], [5000, 5000], Qt.Orientation.Horizontal)
            self._dock_window.resizeDocks([d0, d1], [5000, 5000], Qt.Orientation.Vertical)
        elif n == 4:
            d0, d1, d2, d3 = self._layout_docks[:4]
            self._safe_split(d2, dock, Qt.Orientation.Horizontal)
            self._dock_window.resizeDocks(
                [d0, d2, dock], [3333, 3333, 3333], Qt.Orientation.Horizontal
            )
            self._dock_window.resizeDocks([d1, d3], [5000, 5000], Qt.Orientation.Horizontal)
            self._dock_window.resizeDocks([d0, d1], [5000, 5000], Qt.Orientation.Vertical)
        elif n == 5:
            d0, d1, d2, d3, d4 = self._layout_docks[:5]
            self._safe_split(d3, dock, Qt.Orientation.Horizontal)
            self._dock_window.resizeDocks(
                [d0, d2, d4], [3333, 3333, 3333], Qt.Orientation.Horizontal
            )
            self._dock_window.resizeDocks(
                [d1, d3, dock], [3333, 3333, 3333], Qt.Orientation.Horizontal
            )
            self._dock_window.resizeDocks([d0, d1], [5000, 5000], Qt.Orientation.Vertical)
        else:
            self._dock_window.tabifyDockWidget(self._layout_docks[-1], dock)
            dock.raise_()

        dock.show()
        self._layout_docks.append(dock)


__all__ = ["ResultDockWidget", "ResultGroupView"]
