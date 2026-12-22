"""Native Qt button variants backed by the active application palette."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QHBoxLayout,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.ui.style.carbon import GAP
from setuav_studio.ui.style.icons import get_icon

_ROLE_PROPERTY = "setuavButtonRole"
_VARIANT_PROPERTY = "setuavButtonVariant"
_ICON_PROPERTY = "setuavButtonIconSource"
_SWATCH_PROPERTY = "setuavColorSwatch"


def set_button_role(
    button: QAbstractButton,
    role: str,
    icon_source: str | None = None,
    *,
    variant: str = "filled",
) -> None:
    """Assign a theme-aware role to a Qt button.

    Only a ``primary`` button with the ``filled`` variant receives an accent
    surface.  Every other role keeps the native Qt surface and the theme's
    standard icon color.
    """
    button.setProperty(_ROLE_PROPERTY, role)
    button.setProperty(_VARIANT_PROPERTY, variant)
    if icon_source:
        button.setProperty(_ICON_PROPERTY, icon_source)
    refresh_button_role(button)


def set_native_button(
    button: QAbstractButton,
    icon_source: str | None = None,
) -> None:
    """Keep a button fully native while retaining a theme-aware icon."""
    button.setProperty(_ROLE_PROPERTY, "native")
    button.setProperty(_VARIANT_PROPERTY, "native")
    if icon_source:
        button.setProperty(_ICON_PROPERTY, icon_source)
    refresh_button_role(button)


def action_button(icon_name: str, tooltip: str, callback: Callable[[], None]) -> QToolButton:
    """A flat icon button that calls ``callback``, as the rows of a list are edited with."""
    button = QToolButton()
    set_native_button(button, icon_name)
    button.setToolTip(tooltip)
    button.setFixedSize(24, 24)
    button.setAutoRaise(True)
    button.clicked.connect(callback)
    return button


def button_bar(*rows: QAbstractButton | tuple[QAbstractButton, ...]) -> QWidget:
    """Buttons under a table: one row per argument, a tuple sharing its row in
    equal widths, ``GAP`` (8 px) between buttons, between rows and above the
    first row, so no two buttons touch."""
    bar = QWidget()
    layout = QVBoxLayout(bar)
    layout.setContentsMargins(0, GAP, 0, 0)
    layout.setSpacing(GAP)
    for row in rows:
        line = QHBoxLayout()
        line.setSpacing(GAP)
        for button in row if isinstance(row, tuple) else (row,):
            line.addWidget(button, 1)
        layout.addLayout(line)
    return bar


def set_swatch_button(button: QAbstractButton, color: str) -> None:
    """Show ``color`` as a square swatch at the button's left edge, as tall as
    the button; its text, if any, follows the swatch."""
    button.setIcon(QIcon())
    button.setProperty(_SWATCH_PROPERTY, color)
    button.update()


def refresh_button_role(button: QAbstractButton) -> None:
    """Reapply a registered button role after an application theme change."""
    role = button.property(_ROLE_PROPERTY)
    if not isinstance(role, str) or not role:
        return

    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return

    variant = button.property(_VARIANT_PROPERTY)
    variant = variant if variant in {"filled", "icon", "native"} else "filled"
    app_palette = app.palette()
    disabled_text = app_palette.color(
        QPalette.ColorGroup.Disabled,
        QPalette.ColorRole.ButtonText,
    )

    if role == "primary" and variant == "filled":
        from setuav_studio.ui.style.theme import semantic_color

        role_color = QColor(semantic_color(role))
        foreground = _contrasting_foreground(role_color)
        palette = QPalette(app_palette)
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
            palette.setColor(group, QPalette.ColorRole.Button, role_color)
            palette.setColor(group, QPalette.ColorRole.ButtonText, foreground)
            palette.setColor(group, QPalette.ColorRole.Highlight, role_color)
            palette.setColor(group, QPalette.ColorRole.HighlightedText, foreground)
            palette.setColor(group, QPalette.ColorRole.Accent, role_color)
        button.setPalette(palette)
        icon_color = foreground
    else:
        # Do not leave a stale per-widget palette behind if a button changes
        # from filled to icon-only at runtime.
        button.setPalette(app_palette)
        icon_color = app_palette.color(
            QPalette.ColorGroup.Active,
            QPalette.ColorRole.ButtonText,
        )

    icon_source = button.property(_ICON_PROPERTY)
    if isinstance(icon_source, str) and icon_source:
        button.setIcon(
            get_icon(
                icon_source,
                color=icon_color.name(),
                color_disabled=disabled_text.name(),
            )
        )

    button.update()


def refresh_all_button_roles(app: QApplication) -> None:
    """Refresh all semantic buttons owned by an application."""
    for widget in app.allWidgets():
        if isinstance(widget, QAbstractButton):
            refresh_button_role(widget)


def _contrasting_foreground(background: QColor) -> QColor:
    """Choose a readable near-black or near-white foreground."""

    def linear(channel: float) -> float:
        if channel <= 0.04045:
            return channel / 12.92
        return ((channel + 0.055) / 1.055) ** 2.4

    luminance = (
        0.2126 * linear(background.redF())
        + 0.7152 * linear(background.greenF())
        + 0.0722 * linear(background.blueF())
    )
    return QColor("#171717") if luminance > 0.42 else QColor("#ffffff")
