"""Styling, theme management, and icon utilities for Setuav Studio UI."""

from __future__ import annotations

from setuav_studio.ui.style import icons, theme
from setuav_studio.ui.style.icons import (
    application_icon,
    get_icon,
    refresh_label_icon,
    register_plugin_icons,
    set_label_icon,
    unregister_plugin_icons,
)
from setuav_studio.ui.style.theme import (
    STATUS_COLORS,
    accent_color,
    apply_theme,
    chart_color,
    semantic_color,
    status_color,
    tokens,
)

__all__ = [
    "STATUS_COLORS",
    "accent_color",
    "application_icon",
    "apply_theme",
    "chart_color",
    "get_icon",
    "icons",
    "refresh_label_icon",
    "register_plugin_icons",
    "semantic_color",
    "set_label_icon",
    "status_color",
    "theme",
    "tokens",
    "unregister_plugin_icons",
]
