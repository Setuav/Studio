"""The window title bar: the menu bar, the window title and the window
buttons in one Carbon header row, in place of the system frame.

The main window is frameless. Dragging the empty part of the bar moves it,
double-clicking maximizes or restores it, and its edges resize it; moving and
resizing are handed to the window system (``startSystemMove`` and
``startSystemResize``) so snapping and Wayland keep working.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QMenuBar

from setuav_studio.ui.style.carbon import ICON_SIZE, PADDING, color
from setuav_studio.ui.style.icons import application_icon
from setuav_studio.ui.widget.window_frame import (
    RESIZE_BORDER,
    TITLE_BAR_HEIGHT,
    DragBar,
    FrameResizer,
    WindowButton,
)


class TitleBar(DragBar):
    """The window's header row: application icon, menu bar, the centred window
    title and the minimize, maximize and close buttons."""

    def __init__(self, window: QMainWindow) -> None:
        super().__init__(window)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.icon_label = QLabel(self)
        self.icon_label.setFixedSize(TITLE_BAR_HEIGHT, TITLE_BAR_HEIGHT)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setPixmap(application_icon().pixmap(ICON_SIZE, ICON_SIZE))
        layout.addWidget(self.icon_label)

        self.menu_bar = QMenuBar(self)
        layout.addWidget(self.menu_bar, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addStretch(1)

        self.minimize_button = WindowButton("minimize", self)
        self.maximize_button = WindowButton("maximize", self)
        self.close_button = WindowButton("close", self)
        self.minimize_button.clicked.connect(window.showMinimized)
        self.maximize_button.clicked.connect(self.toggle_maximized)
        self.close_button.clicked.connect(window.close)
        for button in (self.minimize_button, self.maximize_button, self.close_button):
            layout.addWidget(button)

    def sync_window_state(self) -> None:
        maximized = self._window.isMaximized() or self._window.isFullScreen()
        self.maximize_button.set_kind("restore" if maximized else "maximize")

    def window_state_changed(self) -> None:
        self.sync_window_state()

    def title_rect(self) -> QRect:
        """Where the title is drawn: centred on the bar, kept clear of the
        menu bar and the window buttons."""
        free_left = self.menu_bar.geometry().right() + PADDING
        free_right = self.minimize_button.geometry().left() - PADDING
        half = min(self.width() // 2 - free_left, free_right - self.width() // 2)
        if half <= 0:
            return QRect(free_left, 0, max(0, free_right - free_left), self.height())
        return QRect(self.width() // 2 - half, 0, 2 * half, self.height())

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), color("background"))
        painter.fillRect(QRect(0, self.height() - 1, self.width(), 1), color("border-subtle-01"))
        rect = self.title_rect()
        if rect.width() > 0:
            painter.setPen(color("text-secondary"))
            text = painter.fontMetrics().elidedText(
                self._window.windowTitle(), Qt.TextElideMode.ElideMiddle, rect.width()
            )
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)
        painter.end()


__all__ = ["RESIZE_BORDER", "TITLE_BAR_HEIGHT", "FrameResizer", "TitleBar", "WindowButton"]
