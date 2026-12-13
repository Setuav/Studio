import logging
from typing import NamedTuple

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QWidget

from setuav_studio.ui.style import carbon, carbon_tokens

logger = logging.getLogger(__name__)


class ComboBoxWheelFilter(QObject):
    """Global event filter that disables mouse wheel value changes on closed QComboBoxes."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel:
            if isinstance(watched, QComboBox):
                combo = watched
            else:
                parent = watched.parent()
                combo = parent if isinstance(parent, QComboBox) else None
            if combo is not None:
                view = combo.view()
                if view is None or not view.isVisible():
                    event.ignore()
                    parent = combo.parentWidget()
                    if parent is not None:
                        QApplication.sendEvent(parent, event)
                    return True
        return super().eventFilter(watched, event)


# Studio's tokens in the Carbon theme in effect (see ``carbon``); apply_theme
# refreshes these dictionaries in place.
TOKENS: dict[str, str] = {}
CHART_COLORS: dict[str, str] = {}
STATUS_COLORS: dict[str, str] = {}


def _viewer_background(theme: dict[str, str]) -> str:
    """``background`` where it is darker than ``layer-01`` (Gray 10, 90 and
    100), else ``layer-accent-01`` (White)."""
    if QColor(theme["background"]).lightness() < QColor(theme["layer-01"]).lightness():
        return theme["background"]
    return theme["layer-accent-01"]


_CHART_FAMILIES = ("blue", "green", "orange", "magenta", "purple", "red", "cyan", "teal")


def _refresh_tokens() -> None:
    theme = carbon.THEME
    TOKENS.clear()
    TOKENS.update(
        {
            "window": theme["background"],
            "title_bar": theme["background"],
            "dock": theme["layer-01"],
            "surface": theme["layer-01"],
            "surface_alt": theme["layer-02"],
            "elevated": theme["layer-01"],
            "row_alt": theme["layer-01"],
            "plot": theme["layer-01"],
            # The 3D viewer sits a step darker than the panels around it.
            "viewer": _viewer_background(theme),
            "grid": theme["border-subtle-01"],
            "border": theme["border-subtle-01"],
            "border_strong": theme["border-strong-01"],
            "text": theme["text-primary"],
            "text_muted": theme["text-secondary"],
            "text_dim": theme["text-helper"],
            "text_bright": theme["text-on-color"],
            "axis": theme["border-strong-01"],
            "accent": theme["interactive"],
            "accent_text": theme["text-on-color"],
            "inactive_selection": theme["layer-selected-01"],
            # The 3D viewer's model colors.
            "viewer_surface": "#4a7090",
            "viewer_surface_edge": "#8db3cf",
            "viewer_fuselage": "#555866",
            "viewer_fuselage_edge": "#9a9dab",
            "viewer_panel_edge": "#e0e0e0",
        }
    )
    # Data series: grade 40 on dark themes, grade 60 on light ones, as Carbon's
    # data visualization palettes do.
    grade = 60 if carbon.is_light_theme() else 40
    CHART_COLORS.clear()
    CHART_COLORS.update(
        {family: carbon_tokens.COLORS[f"{family}-{grade}"] for family in _CHART_FAMILIES}
    )
    STATUS_COLORS.clear()
    STATUS_COLORS.update(
        {
            "info": theme["text-secondary"],
            "success": theme["support-success"],
            "warning": theme["support-warning"],
            "error": theme["support-error"],
        }
    )


_refresh_tokens()


def tokens() -> dict[str, str]:
    """Return the theme's tokens dictionary."""
    return TOKENS


def accent_color() -> str:
    """Return the current UI accent color as a hex string."""
    return tokens()["accent"]


def chart_color(role: str) -> str:
    """Return a data-series color with sufficient contrast for the theme."""
    return CHART_COLORS.get(role, CHART_COLORS["blue"])


def status_color(level: str) -> str:
    """Return a semantic status color suitable for the theme."""
    return STATUS_COLORS.get(level, STATUS_COLORS["info"])


def semantic_color(role: str) -> str:
    """Return the theme color for a semantic button/action role."""
    return {
        "primary": carbon.THEME["button-primary"],
        "secondary": chart_color("blue"),
        "success": status_color("success"),
        "warning": status_color("warning"),
        "danger": status_color("error"),
        "neutral": QApplication.palette().color(QPalette.ColorRole.ButtonText).name(),
    }.get(role, accent_color())


def table_row_height() -> int:
    """Height of a table row: Carbon's "xs" size."""
    return carbon.ROW_HEIGHT


def table_header_height() -> int:
    """Height of a table's column header: Carbon's "xs" size."""
    return carbon.ROW_HEIGHT


class SectionTitleStyle(NamedTuple):
    """How an editor section writes its title above its table."""

    font: QFont
    margins: tuple[int, int, int, int]  # left, top, right, bottom


def section_title_style() -> SectionTitleStyle:
    """The title of an editor section, drawn on the table's background.

    Carbon draws it as a compact data table title: heading-compact-02 with
    16 px inline padding, 12 px above and 8 px below.
    """
    padding = carbon.PADDING
    return SectionTitleStyle(
        carbon.section_title_font(QApplication.font()),
        (padding, carbon.TITLE_PADDING_TOP, padding, carbon.TITLE_PADDING_BOTTOM),
    )


def group_title_style() -> SectionTitleStyle:
    """The title of a group of tables inside a section.

    Carbon's heading-compact-01, a step below the section title, with 8 px
    above and 4 px below.
    """
    padding = carbon.PADDING
    return SectionTitleStyle(
        carbon.panel_title_font(QApplication.font()),
        (padding, carbon.GAP, padding, carbon.GAP // 2),
    )


class UnitSuffixStyle(NamedTuple):
    """How a number cell writes its unit (``mm``) after the value."""

    color: str
    bold: bool
    pixel_size: int | None  # None: the application font's size.
    margins: tuple[int, int, int, int]


def unit_suffix_style(*, formula: bool) -> UnitSuffixStyle:
    """The unit suffix of a number cell; ``formula`` while a formula is typed.

    Carbon writes it as part of the field: body text in ``text-secondary``
    (``support-success`` for a formula) before the field's 16 px end padding.
    """
    token = "support-success" if formula else "text-secondary"
    return UnitSuffixStyle(
        carbon.THEME[token], False, None, (carbon.GAP // 2, 0, carbon.PADDING, 0)
    )


def rgba(color: str, alpha: float) -> str:
    qcolor = QColor(color)
    return f"rgba({qcolor.red()}, {qcolor.green()}, {qcolor.blue()}, {alpha})"


def set_text_style(
    widget: QWidget,
    *,
    color: str | None = None,
    bold: bool = False,
    italic: bool = False,
    point_size: float | None = None,
    mono: bool = False,
) -> None:
    """Set ``widget``'s text color and font through its palette and font, the
    way Studio styles text instead of a style sheet. ``color`` is a Carbon
    token (``text-helper``), which follows theme changes, or a fixed color.
    Unset values take the application's."""
    widget.setProperty(_TEXT_STYLE_PROPERTY, (color, bold, italic, point_size, mono))
    _apply_text_style(widget, color, bold, italic, point_size, mono)


_TEXT_STYLE_PROPERTY = "setuavTextStyle"


def _apply_text_style(
    widget: QWidget,
    color: str | None,
    bold: bool,
    italic: bool,
    point_size: float | None,
    mono: bool,
) -> None:
    font = QFont(QApplication.font())
    if mono:
        font.setFamily(carbon.MONO_FAMILY)
    if point_size is not None:
        font.setPointSizeF(carbon.scaled_point_size(point_size))
    font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    font.setItalic(italic)
    widget.setFont(font)
    palette = widget.palette()
    text = (
        QApplication.palette(widget).color(QPalette.ColorRole.WindowText)
        if color is None
        else carbon.color(color)
        if color in carbon.THEME
        else QColor(color)
    )
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        for role in (
            QPalette.ColorRole.WindowText,
            QPalette.ColorRole.Text,
            QPalette.ColorRole.ButtonText,
        ):
            palette.setColor(group, role, text)
    widget.setPalette(palette)


def refresh_text_styles(app: QApplication) -> None:
    """Apply every :func:`set_text_style` again, in the theme now in effect."""
    for widget in app.allWidgets():
        style = widget.property(_TEXT_STYLE_PROPERTY)
        if isinstance(style, tuple):
            _apply_text_style(widget, *style)


def apply_theme(app: QApplication, theme: str | None = None) -> None:
    """Apply IBM Carbon's style, palettes and font in ``theme`` (``white``,
    ``g10``, ``g90`` or ``g100``; the theme in effect if None). Open widgets
    follow: their palettes, text styles, icons and ``update_theme_style``."""
    if theme is not None:
        carbon.set_theme(theme)
    _refresh_tokens()
    palette = carbon.palette()
    app.setPalette(palette)
    # A new style instance re-polishes every widget in the new theme.
    if not isinstance(app.style(), carbon.CarbonStyle) or theme is not None:
        app.setStyle(carbon.CarbonStyle())
        app.setPalette(palette)
    # PySide6 stubs declare className as bytes, but runtime requires str.
    view_palette = carbon.item_view_palette(palette)
    for class_name in ("QTableView", "QTreeView", "QListView"):
        app.setPalette(view_palette, class_name)  # type: ignore[arg-type]
    app.setPalette(carbon.menu_palette(palette), "QMenu")  # type: ignore[arg-type]
    # Set it even when it is unchanged: a new style makes Qt load the
    # platform's per-class fonts again (GNOME's Ubuntu Sans for item views,
    # headers and menus), and only setting the application font drops them.
    app.setFont(carbon.application_font(QApplication.font()))

    from setuav_studio.ui.style.icons import refresh_label_icon
    from setuav_studio.ui.widget.button import refresh_all_button_roles

    refresh_text_styles(app)
    for widget in app.allWidgets():
        if isinstance(widget, QLabel):
            refresh_label_icon(widget)
        update_theme_style = getattr(widget, "update_theme_style", None)
        if theme is not None and callable(update_theme_style):
            update_theme_style()
        widget.update()
    refresh_all_button_roles(app)

    global _combobox_wheel_filter
    if _combobox_wheel_filter is None:
        _combobox_wheel_filter = ComboBoxWheelFilter(app)
        app.installEventFilter(_combobox_wheel_filter)


_combobox_wheel_filter: ComboBoxWheelFilter | None = None


__all__ = [
    "CHART_COLORS",
    "STATUS_COLORS",
    "TOKENS",
    "ComboBoxWheelFilter",
    "accent_color",
    "apply_theme",
    "chart_color",
    "refresh_text_styles",
    "semantic_color",
    "set_text_style",
    "status_color",
    "tokens",
]
