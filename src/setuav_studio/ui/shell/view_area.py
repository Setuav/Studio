"""The window's central view area: one tab per open view, as in a code editor."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QStyle, QTabBar, QTabWidget, QWidget


class ViewArea(QTabWidget):
    """Tabs for the 3D Viewer and every open table or plot.

    A view is opened under a key; opening a key that is already open brings
    its tab forward instead. Only the current tab shows its close button. The
    area itself cannot be closed. Closing a tab does not delete its widget:
    whoever opened the view decides, on ``view_closed``.
    """

    view_closed = Signal(str, QObject)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("studio.view-area")
        self.setDocumentMode(True)
        self.setMovable(True)
        self.setTabsClosable(True)
        self._views: dict[str, QWidget] = {}
        self.tabCloseRequested.connect(self._on_close_requested)
        self.currentChanged.connect(self._sync_close_buttons)

    def view_keys(self) -> list[str]:
        """Keys of the open views, in tab order."""
        by_widget = {id(widget): key for key, widget in self._views.items()}
        return [by_widget[id(self.widget(index))] for index in range(self.count())]

    def view(self, key: str) -> QWidget | None:
        return self._views.get(key)

    def has_view(self, key: str) -> bool:
        return key in self._views

    def show_view(self, key: str) -> bool:
        """Bring the view's tab forward; False if the view is not open."""
        widget = self._views.get(key)
        if widget is None:
            return False
        self.setCurrentWidget(widget)
        return True

    def add_view(
        self,
        key: str,
        title: str,
        widget: QWidget,
        index: int = -1,
    ) -> None:
        """Open ``widget`` in a new tab and make it current."""
        if key in self._views:
            raise ValueError(f"View '{key}' is already open")
        self._views[key] = widget
        position = self.insertTab(index, widget, title)
        self.setCurrentIndex(position)
        self._sync_close_buttons(self.currentIndex())

    def set_view_title(self, key: str, title: str) -> None:
        widget = self._views.get(key)
        if widget is not None:
            self.setTabText(self.indexOf(widget), title)

    def close_view(self, key: str) -> None:
        widget = self._views.pop(key, None)
        if widget is None:
            return
        self.removeTab(self.indexOf(widget))
        self._sync_close_buttons(self.currentIndex())
        self.view_closed.emit(key, widget)

    def _on_close_requested(self, index: int) -> None:
        widget = self.widget(index)
        for key, view in self._views.items():
            if view is widget:
                self.close_view(key)
                return

    def _sync_close_buttons(self, current: int) -> None:
        bar = self.tabBar()
        side = QTabBar.ButtonPosition(
            bar.style().styleHint(QStyle.StyleHint.SH_TabBar_CloseButtonPosition, None, bar)
        )
        for index in range(bar.count()):
            button = bar.tabButton(index, side)
            if button is not None:
                button.setVisible(index == current)


__all__ = ["ViewArea"]
