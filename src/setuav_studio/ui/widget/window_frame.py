"""Carbon window frames in place of the system's.

Studio's windows are frameless and draw their own title bars: the main window
a header row with the menus (``setuav_studio.ui.shell.title_bar``), a dialog
the bar :func:`apply_window_frame` adds -- its title and a close button on the
dialog's own ``layer-01`` surface. Dragging a bar moves the window, and the
edges of a resizable window resize it; both are handed to the window system
(``startSystemMove`` and ``startSystemResize``), so snapping and Wayland keep
working.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QMouseEvent, QPainter, QPaintEvent, QPen, QWindow
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QBoxLayout,
    QHBoxLayout,
    QLabel,
    QWidget,
)

from setuav_studio.ui.language import QT_TRANSLATE_NOOP
from setuav_studio.ui.style.carbon import GAP, PADDING, TextRole, color, text_font
from setuav_studio.ui.style.carbon_tokens import SIZES

TITLE_BAR_HEIGHT = SIZES["md"]
RESIZE_BORDER = 6
# Studio's two dialog sizes: the windows of a tool share one size, short
# prompts one width with the height of their contents.
TOOL_DIALOG_SIZE = QSize(960, 640)
PROMPT_DIALOG_WIDTH = 480
_FRAMED_PROPERTY = "setuavWindowFrame"

_CURSORS = {
    Qt.Edge.LeftEdge: Qt.CursorShape.SizeHorCursor,
    Qt.Edge.RightEdge: Qt.CursorShape.SizeHorCursor,
    Qt.Edge.TopEdge: Qt.CursorShape.SizeVerCursor,
    Qt.Edge.BottomEdge: Qt.CursorShape.SizeVerCursor,
    Qt.Edge.LeftEdge | Qt.Edge.TopEdge: Qt.CursorShape.SizeFDiagCursor,
    Qt.Edge.RightEdge | Qt.Edge.BottomEdge: Qt.CursorShape.SizeFDiagCursor,
    Qt.Edge.RightEdge | Qt.Edge.TopEdge: Qt.CursorShape.SizeBDiagCursor,
    Qt.Edge.LeftEdge | Qt.Edge.BottomEdge: Qt.CursorShape.SizeBDiagCursor,
}

_TOOLTIPS = {
    "minimize": QT_TRANSLATE_NOOP("WindowButton", "Minimize"),
    "maximize": QT_TRANSLATE_NOOP("WindowButton", "Maximize"),
    "restore": QT_TRANSLATE_NOOP("WindowButton", "Restore"),
    "close": QT_TRANSLATE_NOOP("WindowButton", "Close"),
}


class WindowButton(QAbstractButton):
    """A square Carbon header action that draws a window-control glyph:
    ``minimize``, ``maximize``, ``restore`` or ``close``."""

    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(TITLE_BAR_HEIGHT, TITLE_BAR_HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.kind = ""
        self.set_kind(kind)

    def set_kind(self, kind: str) -> None:
        self.kind = kind
        tooltip = self.tr(_TOOLTIPS[kind])
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(TITLE_BAR_HEIGHT, TITLE_BAR_HEIGHT)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        hovered = self.underMouse()
        danger = self.kind == "close" and (hovered or self.isDown())
        if danger:
            painter.fillRect(self.rect(), color("button-danger-primary"))
        elif self.isDown():
            painter.fillRect(self.rect(), color("background-active"))
        elif hovered:
            painter.fillRect(self.rect(), color("background-hover"))
        pen = QPen(color("icon-on-color" if danger else "icon-primary"), 1)
        pen.setCosmetic(True)
        painter.setPen(pen)
        # A 10 px glyph centred in the button, on half pixels so 1 px lines stay sharp.
        left = (self.width() - 10) // 2 + 0.5
        top = (self.height() - 10) // 2 + 0.5
        if self.kind == "minimize":
            painter.drawLine(QPointF(left, top + 5), QPointF(left + 10, top + 5))
        elif self.kind == "maximize":
            painter.drawRect(QRect(int(left), int(top), 10, 10))
        elif self.kind == "restore":
            painter.drawRect(QRect(int(left), int(top) + 2, 8, 8))
            painter.drawPolyline(
                [
                    QPointF(left + 2, top + 2),
                    QPointF(left + 2, top),
                    QPointF(left + 10, top),
                    QPointF(left + 10, top + 8),
                    QPointF(left + 8, top + 8),
                ]
            )
        else:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.drawLine(QPointF(left, top), QPointF(left + 10, top + 10))
            painter.drawLine(QPointF(left + 10, top), QPointF(left, top + 10))
        painter.end()


class FrameResizer(QObject):
    """Resizes a frameless window from its edges: watches the mouse on the
    window's ``QWindow``, shows a resize cursor near an edge and starts a
    system resize when the left button is pressed there. A maximized, full
    screen or fixed-size window does not resize."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._window = window
        self._cursor_overridden = False
        self._installed = False

    def install(self) -> None:
        """Start watching; call once the window has its ``QWindow``."""
        handle = self._window.windowHandle()
        if handle is not None and not self._installed:
            handle.installEventFilter(self)
            self._installed = True

    def _edges(self, position: QPointF) -> Qt.Edge:
        edges = Qt.Edge(0)
        window = self._window
        if (
            window.isMaximized()
            or window.isFullScreen()
            or window.minimumSize() == window.maximumSize()
        ):
            return edges
        x, y = position.x(), position.y()
        if x < RESIZE_BORDER:
            edges |= Qt.Edge.LeftEdge
        elif x >= window.width() - RESIZE_BORDER:
            edges |= Qt.Edge.RightEdge
        if y < RESIZE_BORDER:
            edges |= Qt.Edge.TopEdge
        elif y >= window.height() - RESIZE_BORDER:
            edges |= Qt.Edge.BottomEdge
        return edges

    def _set_cursor(self, edges: Qt.Edge) -> None:
        shape = _CURSORS.get(edges)
        if shape is None:
            if self._cursor_overridden:
                QApplication.restoreOverrideCursor()
                self._cursor_overridden = False
            return
        if self._cursor_overridden:
            QApplication.changeOverrideCursor(shape)
        else:
            QApplication.setOverrideCursor(shape)
            self._cursor_overridden = True

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind in (QEvent.Type.Leave, QEvent.Type.Hide):
            self._set_cursor(Qt.Edge(0))
        elif isinstance(event, QMouseEvent) and isinstance(watched, QWindow):
            edges = self._edges(event.position())
            if kind == QEvent.Type.MouseMove and event.buttons() == Qt.MouseButton.NoButton:
                self._set_cursor(edges)
            elif (
                kind == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
                and edges != Qt.Edge(0)
            ):
                self._set_cursor(Qt.Edge(0))
                watched.startSystemResize(edges)
                return True
        return super().eventFilter(watched, event)


class DragBar(QWidget):
    """A title bar that moves its window when dragged and, for a resizable
    window, maximizes or restores it on a double-click."""

    def __init__(self, window: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent if parent is not None else window)
        self._window = window
        self._press_position: QPointF | None = None
        self.resizer = FrameResizer(window)
        self.setFixedHeight(TITLE_BAR_HEIGHT)
        window.windowTitleChanged.connect(self.update)
        window.installEventFilter(self)

    def toggle_maximized(self) -> None:
        window = self._window
        if window.isMaximized() or window.isFullScreen():
            window.showNormal()
        elif window.minimumSize() != window.maximumSize():
            window.showMaximized()

    def window_state_changed(self) -> None:
        """Called when the window is maximized, restored or made full screen."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # While the window is torn down its events can still reach this filter
        # after the bar's Python attributes are gone.
        if watched is getattr(self, "_window", None):
            if event.type() == QEvent.Type.WindowStateChange:
                self.window_state_changed()
            elif event.type() == QEvent.Type.Show:
                self.resizer.install()
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_position = event.position()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        # The move starts once the drag passes the threshold, not on the press,
        # so the window system does not swallow the second click of a double-click.
        handle = self._window.windowHandle()
        if self._press_position is not None and handle is not None:
            distance = (event.position() - self._press_position).manhattanLength()
            if distance >= QApplication.startDragDistance():
                self._press_position = None
                handle.startSystemMove()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._press_position = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_position = None
            self.toggle_maximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class DialogTitleBar(DragBar):
    """A dialog's title bar, as a Carbon modal's header: the title in
    heading-compact-01, 16 px in, and a close button at the end. It lies over
    the top of the dialog, which keeps that strip free with its contents
    margins, and draws the dialog's 1 px ``border-strong`` outline."""

    def __init__(self, dialog: QWidget) -> None:
        super().__init__(dialog)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(PADDING, 0, 0, 0)
        layout.setSpacing(0)
        self.title_label = QLabel(dialog.windowTitle(), self)
        self.title_label.setFont(text_font(TextRole.HEADING))
        layout.addWidget(self.title_label, 1)
        self.close_button = WindowButton("close", self)
        self.close_button.clicked.connect(dialog.close)
        layout.addWidget(self.close_button)
        dialog.windowTitleChanged.connect(self.title_label.setText)
        self._place()

    def _place(self) -> None:
        self.setGeometry(1, 1, max(0, self._window.width() - 2), TITLE_BAR_HEIGHT)
        self.raise_()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is getattr(self, "_window", None):
            if event.type() == QEvent.Type.Resize:
                self._place()
            elif event.type() == QEvent.Type.Paint:
                # The dialog paints nothing of its own; outline it first.
                painter = QPainter(self._window)
                painter.setPen(QPen(color("border-strong-01"), 1))
                painter.drawRect(self._window.rect().adjusted(0, 0, -1, -1))
                painter.end()
        return super().eventFilter(watched, event)


def apply_window_frame(dialog: QWidget) -> DialogTitleBar:
    """Give ``dialog`` Studio's Carbon frame in place of the system's: a
    frameless window with a :class:`DialogTitleBar`. Call it in the dialog's
    constructor, before the dialog is shown; calling it again does nothing new."""
    existing = dialog.property(_FRAMED_PROPERTY)
    if isinstance(existing, DialogTitleBar):
        return existing
    dialog.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    margins = dialog.contentsMargins()
    dialog.setContentsMargins(
        margins.left() + 1,
        margins.top() + 1 + TITLE_BAR_HEIGHT,
        margins.right() + 1,
        margins.bottom() + 1,
    )
    bar = DialogTitleBar(dialog)
    dialog.setProperty(_FRAMED_PROPERTY, bar)
    return bar


def set_dialog_body(layout: QBoxLayout) -> None:
    """Lay out a dialog's body as a Carbon modal's: 16 px around it, 8 px
    between its parts. The footer's buttons end with the primary one on the
    right (the Carbon style's dialog button layout)."""
    layout.setContentsMargins(PADDING, PADDING, PADDING, PADDING)
    layout.setSpacing(GAP)


def size_tool_dialog(dialog: QWidget) -> None:
    """Open ``dialog`` at the size the windows of every tool share."""
    dialog.resize(TOOL_DIALOG_SIZE)


def size_prompt_dialog(dialog: QWidget) -> None:
    """Fix ``dialog`` at the width every short prompt shares, with the height
    of its contents. Call it once the contents are laid out."""
    dialog.setFixedWidth(PROMPT_DIALOG_WIDTH)
    dialog.adjustSize()


__all__ = [
    "PROMPT_DIALOG_WIDTH",
    "RESIZE_BORDER",
    "TITLE_BAR_HEIGHT",
    "TOOL_DIALOG_SIZE",
    "DialogTitleBar",
    "DragBar",
    "FrameResizer",
    "WindowButton",
    "apply_window_frame",
    "set_dialog_body",
    "size_prompt_dialog",
    "size_tool_dialog",
]
