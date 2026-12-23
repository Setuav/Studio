"""The window of a registered script."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QVBoxLayout, QWidget

from setuav_studio.ui.widget.window_frame import apply_window_frame, size_tool_dialog

from .script_panel import ScriptPanel


class ScriptWindow(QWidget):
    """A registered script beside the main window, which can be used meanwhile."""

    closed = Signal()

    def __init__(self, title: str, panel: ScriptPanel, parent: QWidget) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle(title)
        apply_window_frame(self)
        size_tool_dialog(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(panel)

    def closeEvent(self, event: QCloseEvent) -> None:
        super().closeEvent(event)
        self.hide()
        self.closed.emit()


__all__ = ["ScriptWindow"]
