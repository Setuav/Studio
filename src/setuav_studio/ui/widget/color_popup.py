"""A Carbon-style color picker that opens as a popover under its control.

Swatches come from the Carbon (IBM) color palette; recent picks are kept in
the settings; a hex field takes any color, and "More…" opens Qt's own color
dialog (never the desktop's native one) for a color by hue and saturation.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRegularExpression, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QAbstractButton,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.settings import load_settings, save_settings
from setuav_studio.ui.style.carbon import GAP, PADDING, TextRole, color
from setuav_studio.ui.style.carbon_tokens import COLORS
from setuav_studio.ui.style.theme import set_text_style
from setuav_studio.ui.widget.button import set_button_role
from setuav_studio.ui.widget.window_frame import apply_window_frame

# Palette columns run around the hue circle and end in gray; rows run light to dark.
FAMILIES = (
    "red",
    "orange",
    "yellow",
    "green",
    "teal",
    "cyan",
    "blue",
    "purple",
    "magenta",
    "gray",
)

GRADES = (20, 40, 50, 60, 70, 80)
SWATCH_SIZE = 24
SWATCH_GAP = 2
RECENT_LIMIT = len(FAMILIES)
_RECENT_KEY = "appearance/recent_colors"


def recent_colors() -> list[str]:
    """Colors picked lately, newest first, as ``#RRGGBB``."""
    stored = load_settings().get(_RECENT_KEY, [])
    # One stored value reads back as a string, several as a list.
    values = [stored] if isinstance(stored, str) else stored if isinstance(stored, list) else []
    return [str(value) for value in values if QColor(str(value)).isValid()][:RECENT_LIMIT]


def remember_color(value: QColor) -> None:
    """Put ``value`` first among the recent colors."""
    name = value.name().upper()
    rest = [recent for recent in recent_colors() if recent != name]
    save_settings({_RECENT_KEY: [name, *rest][:RECENT_LIMIT]})


class ColorSwatch(QAbstractButton):
    """One color square: hover shows a border, the current color a focus ring."""

    def __init__(self, value: QColor, tooltip: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.value = QColor(value)
        self.setCheckable(True)
        self.setFixedSize(SWATCH_SIZE, SWATCH_SIZE)
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def sizeHint(self) -> QSize:
        return QSize(SWATCH_SIZE, SWATCH_SIZE)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        rect = self.rect()
        painter.fillRect(rect, self.value)
        if self.isChecked() or self.hasFocus():
            # Carbon's selected/focus mark: a 2 px focus ring over a 1 px inset.
            painter.setPen(QPen(color("focus"), 2))
            painter.drawRect(rect.adjusted(1, 1, -1, -1))
            painter.setPen(QPen(color("focus-inset"), 1))
            painter.drawRect(rect.adjusted(2, 2, -3, -3))
        elif self.underMouse():
            painter.setPen(QPen(color("border-inverse"), 1))
            painter.drawRect(rect.adjusted(0, 0, -1, -1))
        painter.end()


class ColorPopup(QDialog):
    """Pick a color from the Carbon palette, a recent pick or a hex code."""

    def __init__(self, current: QColor, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("colorPopup")
        self.setAccessibleName(title or self.tr("Color"))
        self._current = QColor(current)
        self._chosen: QColor | None = None
        self.swatches: list[ColorSwatch] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(PADDING, PADDING, PADDING, PADDING)
        layout.setSpacing(GAP)
        if title:
            heading = QLabel(title, self)
            set_text_style(heading, role=TextRole.HEADING)
            layout.addWidget(heading)

        grid = QGridLayout()
        grid.setSpacing(SWATCH_GAP)
        for column, family in enumerate(FAMILIES):
            for row, grade in enumerate(GRADES):
                value = QColor(COLORS[f"{family}-{grade}"])
                name = f"{family.capitalize()} {grade}"
                swatch = self._swatch(value, f"{name} {value.name().upper()}")
                grid.addWidget(swatch, row, column)
        layout.addLayout(grid)

        recent = recent_colors()
        self.recent_label = QLabel(self.tr("Recent"), self)
        set_text_style(self.recent_label, color="text-secondary")
        layout.addWidget(self.recent_label)
        recent_row = QHBoxLayout()
        recent_row.setSpacing(SWATCH_GAP)
        for value in recent:
            recent_row.addWidget(self._swatch(QColor(value), value))
        recent_row.addStretch(1)
        layout.addLayout(recent_row)
        self.recent_label.setVisible(bool(recent))

        hex_row = QHBoxLayout()
        hex_row.setSpacing(GAP)
        self.hex_edit = QLineEdit(self)
        self.hex_edit.setAccessibleName(self.tr("Hex color"))
        self.hex_edit.setPlaceholderText("#RRGGBB")
        self.hex_edit.setValidator(
            QRegularExpressionValidator(QRegularExpression(r"#?[0-9A-Fa-f]{0,6}"), self.hex_edit)
        )
        self.hex_edit.setText(self._current.name().upper())
        self.hex_edit.returnPressed.connect(self._apply_hex)
        hex_row.addWidget(self.hex_edit, 1)
        self.more_button = QPushButton(self.tr("More…"), self)
        self.more_button.setToolTip(self.tr("Pick any color by hue, saturation and value"))
        self.more_button.setFlat(True)
        self.more_button.setAutoDefault(False)
        self.more_button.clicked.connect(self._open_color_dialog)
        hex_row.addWidget(self.more_button)
        layout.addLayout(hex_row)

    def _swatch(self, value: QColor, tooltip: str) -> ColorSwatch:
        swatch = ColorSwatch(value, tooltip, self)
        swatch.setChecked(value.rgb() == self._current.rgb())
        swatch.clicked.connect(lambda _checked=False: self._choose(swatch.value))
        self.swatches.append(swatch)
        return swatch

    def chosen(self) -> QColor | None:
        """The color picked, or None when the popup was dismissed."""
        return self._chosen

    def _choose(self, value: QColor) -> None:
        self._chosen = QColor(value)
        remember_color(value)
        self.accept()

    def _apply_hex(self) -> None:
        text = self.hex_edit.text().strip().lstrip("#")
        value = QColor(f"#{text}")
        if len(text) in (3, 6) and value.isValid():
            self._choose(value)

    def _open_color_dialog(self) -> None:
        dialog = QColorDialog(self._current, self.parentWidget())
        dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
        dialog.setWindowTitle(self.accessibleName())
        # Studio's dialog frame and footer: Carbon title bar, OK as the primary button.
        apply_window_frame(dialog)
        footer = dialog.findChild(QDialogButtonBox)
        if footer is not None:
            for button in footer.buttons():
                primary = footer.buttonRole(button) == QDialogButtonBox.ButtonRole.AcceptRole
                set_button_role(button, "primary" if primary else "secondary")
        self.hide()
        if dialog.exec() and dialog.selectedColor().isValid():
            self._choose(dialog.selectedColor())
        else:
            self.reject()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setPen(QPen(color("border-subtle-01"), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()

    def open_at(self, anchor: QWidget | QPoint) -> QColor | None:
        """Show under ``anchor`` (a widget, or a global point), kept on its
        screen, and return the color picked or None."""
        self.adjustSize()
        if isinstance(anchor, QWidget):
            position = anchor.mapToGlobal(QPoint(0, anchor.height()))
            screen = anchor.screen()
        else:
            position = anchor
            screen = self.screen()
        if screen is not None:
            area = screen.availableGeometry()
            rect = QRect(position, self.size())
            if rect.right() > area.right():
                rect.moveRight(area.right())
            if rect.bottom() > area.bottom():
                rect.moveBottom(
                    position.y() - (anchor.height() if isinstance(anchor, QWidget) else 0)
                )
            position = rect.topLeft()
        self.move(position)
        self.exec()
        return self._chosen


def pick_color(
    current: QColor, anchor: QWidget | QPoint, title: str = "", parent: QWidget | None = None
) -> QColor | None:
    """Open a :class:`ColorPopup` under ``anchor``; the color picked, or None."""
    owner = parent if parent is not None else anchor if isinstance(anchor, QWidget) else None
    popup = ColorPopup(current, title, owner)
    try:
        return popup.open_at(anchor)
    finally:
        popup.deleteLater()


__all__ = ["ColorPopup", "ColorSwatch", "pick_color", "recent_colors", "remember_color"]
