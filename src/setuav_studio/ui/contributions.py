"""Descriptors used to contribute to Studio's Qt user interface.

@ingroup contributions
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QWidget

__all__ = [
    "PanelContribution",
    "SettingsPageContribution",
]

IconSource = str | Path | QIcon | None


@dataclass(frozen=True)
class PanelContribution:
    """Dockable panel supplied by a plugin.

    The factory is called lazily on the Qt UI thread.

    @ingroup contributions
    @param id Globally unique, stable panel identifier.
    @param title User-visible panel title.
    @param factory Zero-argument widget factory.
    @param area Initial Qt dock area.
    @param icon Optional icon name, file path, or ``QIcon``.
    @param central Open as a tab of the window's central view area, beside the
        open tables and plots, instead of as a dock; ``area`` is then unused.
    """

    id: str
    title: str
    factory: Callable[[], QWidget]
    area: Qt.DockWidgetArea = Qt.DockWidgetArea.LeftDockWidgetArea
    icon: IconSource = None
    default_visible: bool = True
    central: bool = False


@dataclass(frozen=True)
class SettingsPageContribution:
    """Page displayed in the application Settings dialog.

    The factory is called when Settings opens. The optional ``apply`` callback
    runs with the created page after the user accepts the dialog.

    @ingroup contributions
    @param id Globally unique, stable page identifier.
    @param title User-visible page title.
    @param factory Zero-argument page factory.
    @param icon Optional icon name, file path, or ``QIcon``.
    @param order Sort priority; lower values appear first.
    @param apply Optional callback used to persist page values.
    @param group Optional heading shared by related settings pages.
    @param group_icon Optional icon for the shared heading.
    """

    id: str
    title: str
    factory: Callable[[], QWidget]
    icon: IconSource = None
    order: int = 0
    apply: Callable[[QWidget], None] | None = None
    group: str | None = None
    group_icon: IconSource = None
