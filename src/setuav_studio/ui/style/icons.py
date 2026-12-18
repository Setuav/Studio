from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QIconEngine, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QLabel

from setuav_studio.ui.style import carbon

_ASSETS = Path(__file__).resolve().parent.parent.parent / "assets"
# Each icon is ``<name>.svg`` in this folder; ``get_icon("<name>")`` finds it.
_ICON_DIR = _ASSETS / "icons"
# IBM Carbon icons (``@carbon/icons`` 11.93.0, Apache-2.0, see LICENSE there),
# one ``<carbon-name>.svg`` each, drawn in the palette's text color.
_CARBON_DIR = _ICON_DIR / "carbon"
# Use the librsvg-rendered fallback at runtime. Qt's SVG renderer does not
# preserve the logo's clip paths, while this PNG is generated from the same
# canonical SVG and retains the complete typography artwork.
_APPLICATION_ICON = _ASSETS / "application" / "studio.png"

_ICON_MAP = {
    # Logical names for Carbon icons; a name an SVG asset has is that asset.
    # Shell & File / Edit / Tools / Status Bar
    "file_new": "document--add",
    "folder_open": "folder--open",
    "project_folder": "folder--open",
    "save": "save",
    "save_as": "save--model",
    "exit": "exit",
    "undo": "undo",
    "redo": "redo",
    "settings": "settings",
    "command_palette": "terminal",
    "task_manager": "task",
    "plugin_manager": "plug",
    "log": "catalog",
    # Severity / Problems (tinted dynamically via _SEMANTIC_ICON_TOKENS)
    "error": "error--filled",
    "warning": "warning--alt--filled",
    "info": "information--filled",
    # Panels
    "project_explorer": "tree-view--alt",
    "properties": "settings--adjust",
    "dock_float": "maximize",
    "dock_close": "close",
    # Toolbar & General actions
    "remove": "trash-can",
    "delete": "trash-can",
    "pencil": "edit",
    "pen": "pen",
    "call_split": "split",
    "fit": "fit-to-screen",
    "export_csv": "document--export",
    "success": "checkmark",
    "check": "checkmark",
    "fx": "function",
    "equation": "code",
    "plugin": "plug",
    "tasks": "task",
    # 3D Viewport Controls & Overlays
    "view_palette": "color-palette",
    "palette": "color-palette",
    "camera_perspective": "cube-view",
    "coordinate_system": "move",
    "physical_envelope": "box",
    # Default Component Types
    "component": "cube",
    "instance": "copy",
    "component_fuselage": "plane--private",
    "component_lifting_surface": "plane",
    "component_control_surface": "settings--adjust",
}

# Monochrome core assets in _ICON_DIR drawn in the active palette color like Carbon icons.
_MONOCHROME_ASSETS = frozenset({"tab_mass"})

# Logical Carbon icons tinted dynamically with Carbon semantic tokens at paint time.
_SEMANTIC_ICON_TOKENS = {
    "error": "support-error",
    "warning": "support-warning",
    "info": "support-info",
}

_LABEL_ICON_SOURCE = "setuavThemeIconSource"
_LABEL_ICON_SIZE = "setuavThemeIconSize"


def application_icon() -> QIcon:
    """Return the Setuav Studio application icon."""
    return QIcon(str(_APPLICATION_ICON))


_PLUGIN_ICON_MAP: dict[str, Path] = {}
_PLUGIN_ICON_NAMES: dict[str, dict[str, Path]] = {}


def register_icon(name: str, icon_path_or_specifier: str | Path | QIcon) -> None:
    """Register a custom logical icon name mapped to an asset file or a Carbon icon name."""
    if isinstance(icon_path_or_specifier, (str, Path)):
        p = Path(icon_path_or_specifier)
        if p.is_file():
            _PLUGIN_ICON_MAP[name] = p.resolve()
            return
    if isinstance(icon_path_or_specifier, str):
        _ICON_MAP[name] = icon_path_or_specifier


def register_plugin_icons(plugin_id: str, assets_dir: Path | str) -> None:
    """Register every SVG in a plugin's icon folder under its file name.

    ``<assets_dir>/servo.svg`` becomes the icon ``servo``. A folder without SVG
    icons raises. :func:`unregister_plugin_icons` removes the registration.
    """
    dir_path = Path(assets_dir).resolve()
    icons = {path.stem: path for path in sorted(dir_path.glob("*.svg"))}
    if not icons:
        raise FileNotFoundError(f"Plugin {plugin_id!r} has no SVG icons in {dir_path}")
    _PLUGIN_ICON_NAMES[plugin_id] = icons
    _PLUGIN_ICON_MAP.update(icons)


def unregister_plugin_icons(plugin_id: str) -> None:
    """Remove the icons :func:`register_plugin_icons` registered for ``plugin_id``,
    restoring any icon shadowed from another still-registered plugin."""
    for name, path in _PLUGIN_ICON_NAMES.pop(plugin_id, {}).items():
        if _PLUGIN_ICON_MAP.get(name) != path:
            continue
        fallback = next(
            (icons[name] for icons in reversed(_PLUGIN_ICON_NAMES.values()) if name in icons),
            None,
        )
        if fallback is not None:
            _PLUGIN_ICON_MAP[name] = fallback
        else:
            del _PLUGIN_ICON_MAP[name]


def _asset_icon(
    icon_source: str,
    *,
    color: str | None = None,
    color_disabled: str | None = None,
) -> QIcon | None:
    if icon_source in _PLUGIN_ICON_MAP:
        return QIcon(str(_PLUGIN_ICON_MAP[icon_source]))
    icon_path = _ICON_DIR / f"{icon_source}.svg"
    if icon_path.is_file():
        if icon_source in _MONOCHROME_ASSETS:
            return QIcon(_ThemeIconEngine(icon_path, color=color, color_disabled=color_disabled))
        return QIcon(str(icon_path))
    return None


class _ThemeIconEngine(QIconEngine):
    """Draw a monochrome Carbon SVG in the palette color in effect at paint time."""

    def __init__(
        self,
        path: Path,
        color: str | None = None,
        color_disabled: str | None = None,
        color_token: str | None = None,
    ) -> None:
        super().__init__()
        self._path = path
        self._color = color
        self._color_disabled = color_disabled
        self._color_token = color_token

    def clone(self) -> QIconEngine:
        return _ThemeIconEngine(self._path, self._color, self._color_disabled, self._color_token)

    def key(self) -> str:
        return "SetuavThemeIconEngine"

    def _ink(self, mode: QIcon.Mode) -> QColor:
        palette = QApplication.palette()
        if mode == QIcon.Mode.Disabled:
            return QColor(
                self._color_disabled
                or palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText)
            )
        if self._color:
            return QColor(self._color)
        if self._color_token:
            return carbon.color(self._color_token)
        if mode == QIcon.Mode.Selected:
            return palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.HighlightedText)
        return palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText)

    def pixmap(
        self,
        size: QSize,
        mode: QIcon.Mode,
        state: QIcon.State,
    ) -> QPixmap:
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        QSvgRenderer(str(self._path)).render(painter)
        # Keep the glyph's coverage, take the color from the palette.
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(pixmap.rect(), self._ink(mode))
        painter.end()
        return pixmap

    def paint(
        self,
        painter: QPainter,
        rect: QRect,
        mode: QIcon.Mode,
        state: QIcon.State,
    ) -> None:
        painter.drawPixmap(rect, self.pixmap(rect.size(), mode, state))


def get_icon(
    icon_source: str | Path | QIcon,
    color: str | None = None,
    color_disabled: str | None = None,
) -> QIcon:
    """Return a theme-aware QIcon for a logical name, Carbon icon name, or file path."""
    if isinstance(icon_source, QIcon):
        return icon_source

    if isinstance(icon_source, Path) or (
        isinstance(icon_source, str)
        and (
            icon_source.endswith(".svg")
            or icon_source.endswith(".png")
            or Path(icon_source).is_file()
        )
    ):
        return QIcon(str(icon_source))

    asset_icon = _asset_icon(icon_source, color=color, color_disabled=color_disabled)
    if asset_icon is not None:
        return asset_icon
    name = _ICON_MAP.get(icon_source, icon_source)
    path = _CARBON_DIR / f"{name}.svg"
    if not path.is_file():
        raise ValueError(f"Unknown icon {icon_source!r}")
    color_token = _SEMANTIC_ICON_TOKENS.get(icon_source) if color is None else None
    # The engine reads the palette when it paints instead of storing a color
    # in the QIcon, so existing actions and buttons follow a theme change.
    return QIcon(
        _ThemeIconEngine(
            path,
            color=color,
            color_disabled=color_disabled,
            color_token=color_token,
        )
    )


def set_label_icon(label: QLabel, icon_source: str, size: int = 14) -> None:
    """Set and remember a palette-aware icon rendered into a QLabel pixmap."""
    label.setProperty(_LABEL_ICON_SOURCE, icon_source)
    label.setProperty(_LABEL_ICON_SIZE, size)
    label.setPixmap(get_icon(icon_source).pixmap(size, size))


def refresh_label_icon(label: QLabel) -> None:
    """Refresh a QLabel pixmap previously assigned with :func:`set_label_icon`."""
    icon_source = label.property(_LABEL_ICON_SOURCE)
    if not isinstance(icon_source, str) or not icon_source:
        return
    size = label.property(_LABEL_ICON_SIZE)
    icon_size = int(size) if isinstance(size, int) and size > 0 else 14
    label.setPixmap(get_icon(icon_source).pixmap(icon_size, icon_size))


def create_color_badge_icon(color_hex: str, size: int = 16) -> QIcon:
    """Create a crisp circular color dot icon for configurations and tags."""
    from PySide6.QtGui import QColor, QPainter, QPixmap

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    col = QColor(color_hex) if color_hex else QColor("#2196F3")
    painter.setBrush(col)
    painter.setPen(col.darker(130))
    painter.drawEllipse(2, 2, size - 4, size - 4)
    painter.end()
    return QIcon(pixmap)


__all__ = [
    "application_icon",
    "create_color_badge_icon",
    "get_icon",
    "refresh_label_icon",
    "register_icon",
    "register_plugin_icons",
    "set_label_icon",
    "unregister_plugin_icons",
]
