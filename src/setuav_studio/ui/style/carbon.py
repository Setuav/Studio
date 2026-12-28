"""IBM Carbon Design System look for Studio, in any of Carbon's four themes.

``CarbonStyle`` is a ``QProxyStyle`` over Fusion. It paints the controls Carbon
specifies -- buttons, fields, dropdowns, checkboxes, radio buttons, item views,
headers, tree branches, scroll bars, tabs, menus and tool tips -- and leaves the
rest to Fusion; there are no style sheets. Every color comes from the generated
``carbon_tokens`` and every measure from ``@carbon/styles`` (``scss/components``):

- fields, dropdowns and menu items: Carbon's "sm" size, 32 px high with 16 px
  (``spacing-05``) inline padding;
- table, tree and list rows and table headers: the "xs" size, 24 px;
- section titles: a compact data table title, heading-compact-02 on
  ``layer-01`` with 12 px above and 8 px below;
- checkboxes 16 px, radio buttons 18 px, icons 16 px;
- tabs: line tabs, ``md`` (40 px) high with a 2 px underline.

Layers follow Carbon's layering model: the window shell (title bar, toolbar,
status bar, the gaps between panels) is ``background``; a panel marked with
:func:`mark_layer` is ``layer-01``, and the fields on it use the ``-02`` tokens.
"""

from __future__ import annotations

import math
import re
from enum import Enum
from functools import cache
from importlib import resources
from typing import TypeGuard

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QFontMetricsF,
    QIcon,
    QImage,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QLineEdit,
    QListView,
    QMainWindow,
    QProxyStyle,
    QScrollBar,
    QSlider,
    QStyle,
    QStyleOption,
    QStyleOptionButton,
    QStyleOptionComboBox,
    QStyleOptionFrame,
    QStyleOptionHeader,
    QStyleOptionMenuItem,
    QStyleOptionSlider,
    QStyleOptionSpinBox,
    QStyleOptionTab,
    QStyleOptionViewItem,
    QTabBar,
    QTableView,
    QToolBar,
    QToolButton,
    QTreeView,
    QWidget,
)

from setuav_studio.ui.language import QT_TRANSLATE_NOOP, shown
from setuav_studio.ui.style.carbon_tokens import COLORS, SIZES, SPACING, THEME_NAMES, THEMES

DEFAULT_THEME = "g100"
LIGHT_THEMES = frozenset({"white", "g10"})
# Carbon's web themes invert background and layer-01 between White and Gray 10
# (White puts #f4f4f4 cards on a #ffffff page; Gray 10 puts #ffffff cards on a
# #f4f4f4 page). Because Studio's desktop workspace is mostly layer-01 panels
# plus a background-toned shell/viewer, that inversion makes "Light Gray" appear
# brighter than "Light". Align both light themes to the same monotonic surface
# progression as Dark (g100) and Dark Gray (g90): shell/viewer one Carbon step
# darker than panels, and Light strictly brighter than Light Gray.
_DESKTOP_LAYER_OVERRIDES: dict[str, dict[str, str]] = {
    "white": {
        "background": COLORS["gray-10"],
        "layer-01": COLORS["white"],
        "layer-02": COLORS["gray-10"],
        "layer-03": COLORS["white"],
        "field-01": COLORS["white"],
        "field-02": COLORS["gray-10"],
        "field-03": COLORS["white"],
        "layer-background-01": COLORS["gray-10"],
        "layer-background-02": COLORS["white"],
        "layer-background-03": COLORS["gray-10"],
        "border-subtle-00": COLORS["gray-30"],
        "border-subtle-01": COLORS["gray-20"],
        "border-subtle-02": COLORS["gray-30"],
        "border-subtle-03": COLORS["gray-20"],
        "border-tile-01": COLORS["gray-40"],
        "border-tile-02": COLORS["gray-30"],
        "border-tile-03": COLORS["gray-40"],
    },
    "g10": {
        "background": COLORS["gray-20"],
        "layer-01": COLORS["gray-10"],
        "layer-02": COLORS["white"],
        "layer-03": COLORS["gray-10"],
        "field-01": COLORS["gray-10"],
        "field-02": COLORS["white"],
        "field-03": COLORS["gray-10"],
        "layer-background-01": COLORS["gray-20"],
        "layer-background-02": COLORS["gray-10"],
        "layer-background-03": COLORS["white"],
        "border-subtle-00": COLORS["gray-40"],
        "border-subtle-01": COLORS["gray-30"],
        "border-subtle-02": COLORS["gray-20"],
        "border-subtle-03": COLORS["gray-30"],
        "border-tile-01": COLORS["gray-30"],
        "border-tile-02": COLORS["gray-40"],
        "border-tile-03": COLORS["gray-30"],
    },
}


def theme_tokens(name: str) -> dict[str, str]:
    """Effective Carbon tokens for ``name`` in Studio's desktop shell."""
    if name not in THEMES:
        raise ValueError(f"Unknown Carbon theme {name!r}; expected one of {', '.join(THEMES)}")
    overrides = _DESKTOP_LAYER_OVERRIDES.get(name)
    return {**THEMES[name], **overrides} if overrides else dict(THEMES[name])


# The tokens of the theme in effect; set_theme replaces them in place.
THEME: dict[str, str] = theme_tokens(DEFAULT_THEME)
_current_theme = DEFAULT_THEME

SANS_FAMILY = "IBM Plex Sans"
MONO_FAMILY = "IBM Plex Mono"

CONTROL_HEIGHT = SIZES["sm"]
ROW_HEIGHT = SIZES["xs"]
# Studio's text sizes by id, with their display names and body-compact-01 in
# px; the other text sizes keep their ratio to the body. Large text still
# fits Carbon's 24 px rows.
FONT_SIZES: dict[str, tuple[str, int]] = {
    "small": (QT_TRANSLATE_NOOP("Studio", "Small"), 13),
    "default": (QT_TRANSLATE_NOOP("Studio", "Default"), 14),
    "large": (QT_TRANSLATE_NOOP("Studio", "Large"), 16),
}
DEFAULT_FONT_SIZE = "default"
TITLE_PADDING_TOP = SPACING["spacing-04"]
TITLE_PADDING_BOTTOM = SPACING["spacing-03"]
TAB_HEIGHT = SIZES["md"]
PADDING = SPACING["spacing-05"]
GAP = SPACING["spacing-03"]
ICON_SIZE = 16
CHECKBOX_SIZE = 16
RADIO_SIZE = 18
ACTIVE_BAR_WIDTH = 4
SCROLL_BAR_EXTENT = SPACING["spacing-04"]
# Carbon's slider (@carbon/styles components/slider): a 2 px track and a 14 px
# thumb that grows to 20 px while hovered, focused or dragged.
SLIDER_TRACK = 2
SLIDER_THUMB = 14
SLIDER_THUMB_ACTIVE = 20

_PLEX_FILES = (
    "IBMPlexSans-Light.ttf",
    "IBMPlexSans-Regular.ttf",
    "IBMPlexSans-Italic.ttf",
    "IBMPlexSans-SemiBold.ttf",
    "IBMPlexSans-SemiBoldItalic.ttf",
    "IBMPlexMono-Regular.ttf",
)
_RGBA = re.compile(r"rgba\((\d+), (\d+), (\d+), ([0-9.]+)\)")
_SHOW_GRID_PROPERTY = "carbonShowGrid"
_NUMBER_CELL = "ExpressionPropertyCell"
_ROLE_PROPERTY = "setuavButtonRole"
_VARIANT_PROPERTY = "setuavButtonVariant"
_LAYER_PROPERTY = "carbonLayer"
_SWATCH_PROPERTY = "setuavColorSwatch"


def set_theme(name: str) -> None:
    """Make ``name`` (``white``, ``g10``, ``g90`` or ``g100``) the theme in effect."""
    global _current_theme
    resolved = theme_tokens(name)
    THEME.clear()
    THEME.update(resolved)
    _current_theme = name


def current_theme() -> str:
    """The id of the theme in effect."""
    return _current_theme


# The names in the generated ``THEME_NAMES``, for the translations.
_THEME_NAMES = (
    QT_TRANSLATE_NOOP("Studio", "Light"),
    QT_TRANSLATE_NOOP("Studio", "Light Gray"),
    QT_TRANSLATE_NOOP("Studio", "Dark Gray"),
    QT_TRANSLATE_NOOP("Studio", "Dark"),
)


def theme_names() -> dict[str, str]:
    """Carbon's themes by id with their display names, lightest first."""
    return {theme: shown(name) for theme, name in THEME_NAMES.items()}


def is_light_theme() -> bool:
    return _current_theme in LIGHT_THEMES


def mark_layer(widget: QWidget) -> None:
    """Make ``widget`` a Carbon ``layer-01`` surface: a panel on the window."""
    widget.setProperty(_LAYER_PROPERTY, True)
    widget.setAutoFillBackground(True)
    _apply_layer_palette(widget)


def _apply_layer_palette(widget: QWidget) -> None:
    layer = QPalette(QApplication.palette())
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        layer.setColor(group, QPalette.ColorRole.Window, color("layer-01"))
    widget.setPalette(layer)


def _on_layer(widget: QWidget | None) -> bool:
    """Whether ``widget`` sits on a ``layer-01`` panel."""
    while widget is not None:
        if widget.property(_LAYER_PROPERTY) is True:
            return True
        widget = widget.parentWidget()
    return False


def color(token: str) -> QColor:
    """The color of a Carbon theme token (``layer-01``) or grade (``blue-60``)."""
    value = THEME[token] if token in THEME else COLORS[token]
    match = _RGBA.fullmatch(value)
    if match is None:
        return QColor(value)
    red, green, blue, alpha = match.groups()
    return QColor(int(red), int(green), int(blue), round(float(alpha) * 255))


@cache
def load_fonts() -> str:
    """Register the bundled IBM Plex fonts; returns the sans family name."""
    font_root = resources.files("setuav_studio").joinpath("assets", "fonts", "IBMPlex")
    for file_name in _PLEX_FILES:
        with resources.as_file(font_root.joinpath(file_name)) as font_path:
            if QFontDatabase.addApplicationFont(str(font_path)) < 0:
                raise RuntimeError(f"Qt could not load the bundled font {file_name}")
    return SANS_FAMILY


_font_size = DEFAULT_FONT_SIZE


def set_font_size(name: str) -> None:
    """Write text at the size ``name`` from now on (an id of FONT_SIZES)."""
    global _font_size
    if name not in FONT_SIZES:
        raise ValueError(f"Unknown font size {name!r}; expected one of {', '.join(FONT_SIZES)}")
    _font_size = name


def font_size() -> str:
    """The id of the text size in effect."""
    return _font_size


def scaled_point_size(point_size: float) -> float:
    """``point_size``, one of Carbon's text sizes, at the text size in effect."""
    return point_size * FONT_SIZES[_font_size][1] / FONT_SIZES[DEFAULT_FONT_SIZE][1]


class TextRole(Enum):
    """Studio's kinds of text, each one of Carbon's type tokens. Every text in
    Studio takes one; :func:`text_font` gives its font."""

    PAGE_TITLE = "heading-03"  # Settings page and About titles
    SECTION_TITLE = "heading-compact-02"  # editor sections and panel groups
    HEADING = "heading-compact-01"  # panel, dialog and table titles; emphasis
    BODY = "body-compact-01"  # everything else
    LABEL = "label-01"  # hints, notes, units, chart axes
    CODE = "code-02"  # formulas and other code


# Each role's size in points at the default text size (at 96 dpi a point is
# 4/3 px), its weight and whether it is set in IBM Plex Mono.
_TEXT_ROLES: dict[TextRole, tuple[float, QFont.Weight, bool]] = {
    TextRole.PAGE_TITLE: (15.0, QFont.Weight.Normal, False),  # 20 px
    TextRole.SECTION_TITLE: (12.0, QFont.Weight.DemiBold, False),  # 16 px
    TextRole.HEADING: (10.5, QFont.Weight.DemiBold, False),  # 14 px
    TextRole.BODY: (10.5, QFont.Weight.Normal, False),  # 14 px
    TextRole.LABEL: (9.0, QFont.Weight.Normal, False),  # 12 px
    TextRole.CODE: (10.5, QFont.Weight.Normal, True),  # 14 px
}


def text_font(role: TextRole) -> QFont:
    """The font of ``role`` at the text size in effect: IBM Plex Sans, or IBM
    Plex Mono for code, upright, at the role's size and weight."""
    point_size, weight, mono = _TEXT_ROLES[role]
    font = QFont(QApplication.font())
    sans = load_fonts()
    font.setFamily(MONO_FAMILY if mono else sans)
    font.setPointSizeF(scaled_point_size(point_size))
    font.setWeight(weight)
    font.setItalic(False)
    return font


def palette() -> QPalette:
    """The application palette of the Gray 100 theme."""
    result = QPalette()
    roles = {
        QPalette.ColorRole.Window: color("background"),
        QPalette.ColorRole.WindowText: color("text-primary"),
        QPalette.ColorRole.Base: color("layer-01"),
        QPalette.ColorRole.AlternateBase: color("layer-01"),
        QPalette.ColorRole.ToolTipBase: color("background-inverse"),
        QPalette.ColorRole.ToolTipText: color("text-inverse"),
        QPalette.ColorRole.PlaceholderText: color("text-placeholder"),
        QPalette.ColorRole.Text: color("text-primary"),
        QPalette.ColorRole.Button: color("layer-02"),
        QPalette.ColorRole.ButtonText: color("text-primary"),
        QPalette.ColorRole.BrightText: color("text-on-color"),
        QPalette.ColorRole.Light: color("layer-03"),
        QPalette.ColorRole.Midlight: color("layer-02"),
        QPalette.ColorRole.Mid: color("border-subtle-01"),
        QPalette.ColorRole.Dark: color("background"),
        QPalette.ColorRole.Shadow: color("black"),
        QPalette.ColorRole.Highlight: color("highlight"),
        QPalette.ColorRole.HighlightedText: color("text-primary"),
        QPalette.ColorRole.Link: color("link-primary"),
        QPalette.ColorRole.LinkVisited: color("link-visited"),
        QPalette.ColorRole.Accent: color("interactive"),
    }
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        for role, value in roles.items():
            result.setColor(group, role, value)
    disabled = {
        **roles,
        QPalette.ColorRole.WindowText: color("text-disabled"),
        QPalette.ColorRole.Text: color("text-disabled"),
        QPalette.ColorRole.ButtonText: color("text-disabled"),
        QPalette.ColorRole.Highlight: color("layer-02"),
        QPalette.ColorRole.HighlightedText: color("text-disabled"),
    }
    for role, value in disabled.items():
        result.setColor(QPalette.ColorGroup.Disabled, role, value)
    return result


def item_view_palette(base: QPalette) -> QPalette:
    """Item views select in gray (``layer-selected``), as Carbon's data tables,
    tree views and list boxes do."""
    result = QPalette(base)
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        result.setColor(group, QPalette.ColorRole.Highlight, color("layer-selected-01"))
        result.setColor(group, QPalette.ColorRole.HighlightedText, color("text-primary"))
    return result


def menu_palette(base: QPalette) -> QPalette:
    """Menus sit on ``layer-01`` and hover with ``layer-hover-01``."""
    result = QPalette(base)
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        result.setColor(group, QPalette.ColorRole.Window, color("layer-01"))
        result.setColor(group, QPalette.ColorRole.Base, color("layer-01"))
        result.setColor(group, QPalette.ColorRole.Highlight, color("layer-hover-01"))
        result.setColor(group, QPalette.ColorRole.HighlightedText, color("text-primary"))
    return result


def _header_arrow_room(option: QStyleOptionHeader) -> int:
    """Room a header section keeps at its right end for the sort arrow."""
    if option.sortIndicator == QStyleOptionHeader.SortIndicator.None_:
        return 0
    return ICON_SIZE + GAP


def _in_item_view(widget: QWidget | None) -> bool:
    """Whether ``widget`` is an editor inside a table or tree, where Carbon
    fields use the ``field-02`` set to stand out of ``layer-01``."""
    parent = widget.parentWidget() if widget is not None else None
    while parent is not None:
        if isinstance(parent, QAbstractItemView):
            return True
        parent = parent.parentWidget()
    return False


def _is_number_cell(target: object) -> TypeGuard[QWidget]:
    """Whether ``target`` is Studio's number cell: a line edit and a unit
    suffix that read as one Carbon field."""
    return isinstance(target, QWidget) and target.metaObject().className() == _NUMBER_CELL


class _NumberCellPainter(QObject):
    """Paints a number cell as one field behind its line edit and unit (a
    read-only field when the cell is read-only), and repaints it when the
    line edit gains or loses focus."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind == QEvent.Type.Paint and _is_number_cell(watched):
            option = QStyleOption()
            option.initFrom(watched)
            edit = watched.findChild(QLineEdit)
            if edit is not None and edit.hasFocus():
                option.state |= QStyle.StateFlag.State_HasFocus
            painter = QPainter(watched)
            _draw_field(painter, option, watched, read_only=edit is not None and edit.isReadOnly())
            if watched.property("expressionError") is True:
                # Carbon's invalid field: a 2 px support-error outline.
                _focus_outline(painter, watched.rect(), "support-error")
            painter.end()
        elif kind in (QEvent.Type.FocusIn, QEvent.Type.FocusOut) and isinstance(watched, QLineEdit):
            parent = watched.parentWidget()
            if parent is not None:
                parent.update()
        return False


def _panel_icon(kind: str) -> QIcon:
    """Carbon's 16 px ``close`` and ``launch`` icons for panel title bars,
    drawn in ``icon-secondary`` (and ``icon-primary`` when active)."""
    icon = QIcon()
    for mode, token in ((QIcon.Mode.Normal, "icon-secondary"), (QIcon.Mode.Active, "icon-primary")):
        for scale in (1, 2):
            size = ICON_SIZE * scale
            pixmap = QPixmap(size, size)
            pixmap.setDevicePixelRatio(scale)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(color(token), 1.25)
            pen.setCapStyle(Qt.PenCapStyle.SquareCap)
            painter.setPen(pen)
            if kind == "close":
                painter.drawLine(QPointF(4.5, 4.5), QPointF(11.5, 11.5))
                painter.drawLine(QPointF(11.5, 4.5), QPointF(4.5, 11.5))
            else:  # launch: a box with an arrow leaving its top-right corner
                painter.drawPolyline(
                    QPolygonF(
                        [
                            QPointF(7, 3.5),
                            QPointF(3.5, 3.5),
                            QPointF(3.5, 12.5),
                            QPointF(12.5, 12.5),
                            QPointF(12.5, 9),
                        ]
                    )
                )
                painter.drawLine(QPointF(8, 8), QPointF(12.5, 3.5))
                painter.drawPolyline(
                    QPolygonF([QPointF(9.5, 3.5), QPointF(12.5, 3.5), QPointF(12.5, 6.5)])
                )
            painter.end()
            icon.addPixmap(pixmap, mode)
    return icon


def _is_ghost_button(option: QStyleOptionButton, widget: QWidget | None) -> bool:
    """Flat push buttons and tool buttons are Carbon ghost buttons."""
    return bool(option.features & QStyleOptionButton.ButtonFeature.Flat) or isinstance(
        widget, QToolButton
    )


def _is_glyph(pixmap: QPixmap) -> bool:
    """Whether ``pixmap`` is drawn in one color, as a glyph icon is; a
    multicolored illustration is not."""
    image = pixmap.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    step = max(1, min(image.width(), image.height()) // 16)
    seen: QColor | None = None
    for y in range(0, image.height(), step):
        for x in range(0, image.width(), step):
            pixel = image.pixelColor(x, y)
            if pixel.alpha() < 128:
                continue
            if seen is None:
                seen = pixel
            elif (
                abs(pixel.red() - seen.red())
                + abs(pixel.green() - seen.green())
                + abs(pixel.blue() - seen.blue())
                > _GLYPH_TOLERANCE
            ):
                return False
    return True


# How far, summed over red, green and blue, a glyph's pixels may stray from
# one color (antialiasing).
_GLYPH_TOLERANCE = 48


def _on_color_label(option: QStyleOptionButton) -> QStyleOptionButton:
    """A filled (primary or secondary) button's label: ``text-on-color``, or
    ``text-on-color-disabled``, in every theme. A glyph icon is tinted to
    match; a multicolored icon keeps its colors."""
    label = QStyleOptionButton(option)
    enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
    text = color("text-on-color" if enabled else "text-on-color-disabled")
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        label.palette.setColor(group, QPalette.ColorRole.ButtonText, text)
    label.palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, text)
    if not option.icon.isNull():
        size = option.iconSize if option.iconSize.isValid() else QSize(ICON_SIZE, ICON_SIZE)
        tinted = QIcon()
        for scale in (1, 2):
            pixmap = option.icon.pixmap(size, scale)
            if pixmap.isNull():
                continue
            if not _is_glyph(pixmap):
                return label
            painter = QPainter(pixmap)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            painter.fillRect(pixmap.rect(), text)
            painter.end()
            tinted.addPixmap(pixmap, QIcon.Mode.Normal)
            tinted.addPixmap(pixmap, QIcon.Mode.Disabled)
        label.icon = tinted
    return label


def _chevron(
    painter: QPainter, center: QPointF, direction: str, pen_color: QColor, size: float = 8
) -> None:
    """A Carbon chevron icon (``down``, ``up``, ``right``) centered on ``center``."""
    half, depth = size / 2, size / 4
    points = {
        "down": [(-half, -depth), (0, depth), (half, -depth)],
        "up": [(-half, depth), (0, -depth), (half, depth)],
        "right": [(-depth, -half), (depth, 0), (-depth, half)],
    }[direction]
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(pen_color, 1.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPolyline(QPolygonF([center + QPointF(x, y) for x, y in points]))
    painter.restore()


def _focus_outline(painter: QPainter, rect: QRect, token: str = "focus") -> None:
    """Carbon's ``focus-outline('outline')``: 2 px of ``token`` inside ``rect``."""
    painter.save()
    painter.setPen(QPen(color(token), 2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(QRectF(rect).adjusted(1, 1, -1, -1))
    painter.restore()


def _is_item_view_editor(widget: QWidget | None) -> bool:
    """Whether ``widget`` is a line edit an item view opened over an item."""
    parent = widget.parentWidget() if isinstance(widget, QLineEdit) else None
    view = parent.parentWidget() if parent is not None else None
    return isinstance(view, QAbstractItemView) and parent is view.viewport()


def _draw_field(
    painter: QPainter,
    option: QStyleOption,
    widget: QWidget | None,
    *,
    read_only: bool = False,
) -> None:
    """A Carbon text input / dropdown field: a filled box with a 1 px bottom
    border, ``field-hover`` on hover and a focus outline."""
    state = option.state
    enabled = bool(state & QStyle.StateFlag.State_Enabled)
    nested = _in_item_view(widget)
    rect = option.rect
    if read_only:
        background = QColor(Qt.GlobalColor.transparent)
        border = color("border-subtle-01")
    else:
        hovered = enabled and bool(state & QStyle.StateFlag.State_MouseOver)
        if nested or _on_layer(widget):
            background = color("field-hover-02" if hovered else "field-02")
        else:
            background = color("field-hover-01" if hovered else "field-01")
        border = color("border-strong-01") if enabled else QColor(Qt.GlobalColor.transparent)
    painter.fillRect(rect, background)
    painter.fillRect(QRect(rect.left(), rect.bottom(), rect.width(), 1), border)
    if enabled and state & QStyle.StateFlag.State_HasFocus:
        _focus_outline(painter, rect)


class CarbonStyle(QProxyStyle):
    """Carbon's Gray 100 controls, painted over Fusion."""

    def __init__(self) -> None:
        super().__init__("Fusion")
        self.setObjectName("carbon")
        self._number_cell_painter = _NumberCellPainter(self)

    # Widgets ------------------------------------------------------------------

    def polish(self, target):  # type: ignore[override]
        result = super().polish(target)
        if isinstance(target, QDialog):
            # A dialog is a Carbon modal: a layer-01 surface.
            target.setProperty(_LAYER_PROPERTY, True)
            target.setAutoFillBackground(True)
        if isinstance(target, QWidget) and target.property(_LAYER_PROPERTY) is True:
            _apply_layer_palette(target)
        if isinstance(target, QAbstractItemView):
            target.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
            if isinstance(target, QTableView):
                # Carbon tables divide rows with a bottom border, not a grid.
                target.setProperty(_SHOW_GRID_PROPERTY, target.showGrid())
                target.setShowGrid(False)
        elif isinstance(
            target,
            (QAbstractButton, QComboBox, QAbstractSpinBox, QLineEdit, QScrollBar, QSlider, QTabBar),
        ):
            target.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        if _is_number_cell(target):
            target.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
            for watched in (target, *target.findChildren(QLineEdit)):
                watched.installEventFilter(self._number_cell_painter)
        return result

    def unpolish(self, target):  # type: ignore[override]
        if _is_number_cell(target):
            for watched in (target, *target.findChildren(QLineEdit)):
                watched.removeEventFilter(self._number_cell_painter)
        if isinstance(target, QTableView):
            show_grid = target.property(_SHOW_GRID_PROPERTY)
            if isinstance(show_grid, bool):
                target.setShowGrid(show_grid)
        return super().unpolish(target)

    # Metrics ------------------------------------------------------------------

    def pixelMetric(self, metric, option=None, widget=None):  # type: ignore[override]
        metrics = {
            QStyle.PixelMetric.PM_IndicatorWidth: CHECKBOX_SIZE,
            QStyle.PixelMetric.PM_IndicatorHeight: CHECKBOX_SIZE,
            QStyle.PixelMetric.PM_ExclusiveIndicatorWidth: RADIO_SIZE,
            QStyle.PixelMetric.PM_ExclusiveIndicatorHeight: RADIO_SIZE,
            QStyle.PixelMetric.PM_CheckBoxLabelSpacing: GAP,
            QStyle.PixelMetric.PM_RadioButtonLabelSpacing: GAP,
            QStyle.PixelMetric.PM_ScrollBarExtent: SCROLL_BAR_EXTENT,
            QStyle.PixelMetric.PM_ScrollBarSliderMin: CONTROL_HEIGHT,
            QStyle.PixelMetric.PM_ButtonShiftHorizontal: 0,
            QStyle.PixelMetric.PM_ButtonShiftVertical: 0,
            QStyle.PixelMetric.PM_MenuHMargin: 0,
            QStyle.PixelMetric.PM_MenuVMargin: SPACING["spacing-02"],
            QStyle.PixelMetric.PM_MenuPanelWidth: 1,
            QStyle.PixelMetric.PM_MenuBarPanelWidth: 0,
            QStyle.PixelMetric.PM_MenuBarHMargin: 0,
            QStyle.PixelMetric.PM_MenuBarVMargin: 0,
            QStyle.PixelMetric.PM_MenuBarItemSpacing: 0,
            QStyle.PixelMetric.PM_SmallIconSize: ICON_SIZE,
            QStyle.PixelMetric.PM_TabBarTabHSpace: 2 * PADDING,
            QStyle.PixelMetric.PM_SliderThickness: SLIDER_THUMB_ACTIVE,
            QStyle.PixelMetric.PM_SliderControlThickness: SLIDER_THUMB_ACTIVE,
            QStyle.PixelMetric.PM_SliderLength: SLIDER_THUMB_ACTIVE,
            QStyle.PixelMetric.PM_SliderTickmarkOffset: 0,
        }
        if metric in metrics:
            return metrics[metric]
        if metric == QStyle.PixelMetric.PM_DockWidgetTitleMargin:
            # Panel title bars take Carbon's "sm" height.
            font = text_font(TextRole.HEADING)
            return max(0, (CONTROL_HEIGHT - QFontMetrics(font).height()) // 2)
        if metric == QStyle.PixelMetric.PM_DockWidgetTitleBarButtonMargin:
            return GAP
        if metric == QStyle.PixelMetric.PM_FocusFrameHMargin and (
            isinstance(widget, (QTableView, QListView))
            or (isinstance(widget, QTreeView) and not widget.rootIsDecorated())
        ):
            # Item views pad text by this margin + 1: Carbon cells and list
            # items take 16 px, as does a flat tree serving as a table. (Not
            # the text rect: cell widgets are placed in it and must fill the cell.)
            return PADDING - 1
        return super().pixelMetric(metric, option, widget)

    def styleHint(self, hint, option=None, widget=None, returnData=None):  # type: ignore[override]
        if hint == QStyle.StyleHint.SH_ComboBox_Popup:
            return 0  # Carbon dropdowns open a list below the field.
        if hint == QStyle.StyleHint.SH_ItemView_ShowDecorationSelected:
            return 1
        if hint == QStyle.StyleHint.SH_ToolTipLabel_Opacity:
            return 255
        if hint == QStyle.StyleHint.SH_UnderlineShortcut:
            return 0  # Carbon never underlines access keys.
        if hint == QStyle.StyleHint.SH_DialogButtonBox_ButtonsHaveIcons:
            return 0  # Carbon's OK, Cancel and Close buttons are text only.
        if hint == QStyle.StyleHint.SH_DialogButtonLayout:
            # A Carbon modal footer ends with its primary button on the right.
            return QDialogButtonBox.ButtonLayout.GnomeLayout.value
        return super().styleHint(hint, option, widget, returnData)

    def sizeFromContents(self, contents, option, size, widget=None):  # type: ignore[override]
        result = super().sizeFromContents(contents, option, size, widget)  # type: ignore[arg-type]
        kind = QStyle.ContentsType
        if contents == kind.CT_MenuBarItem:
            # Header menu items: 16 px either side, the header's "md" height.
            return QSize(size.width() + 2 * PADDING, max(result.height(), TAB_HEIGHT))
        if contents == kind.CT_PushButton:
            return QSize(
                max(result.width(), size.width() + 2 * PADDING),
                max(result.height(), CONTROL_HEIGHT),
            )
        if contents in (kind.CT_LineEdit, kind.CT_ComboBox, kind.CT_SpinBox):
            extra = ICON_SIZE + GAP if contents != kind.CT_LineEdit else 0
            return QSize(
                max(result.width(), size.width() + 2 * PADDING + extra),
                max(result.height(), CONTROL_HEIGHT),
            )
        if contents == kind.CT_HeaderSection and isinstance(option, QStyleOptionHeader):
            # Wide enough for the label with Carbon's 16 px cell padding.
            base = widget.font() if widget is not None else QApplication.font()
            horizontal = option.orientation == Qt.Orientation.Horizontal
            metrics = QFontMetricsF(text_font(TextRole.HEADING) if horizontal else base)
            # Round the label up, or a label a fraction of a pixel wider gets elided.
            width = math.ceil(metrics.horizontalAdvance(option.text)) + 1 + 2 * PADDING
            if horizontal:
                width += _header_arrow_room(option)
            return QSize(max(result.width(), width), max(result.height(), ROW_HEIGHT))
        if contents == kind.CT_ItemViewItem:
            return QSize(result.width(), max(result.height(), ROW_HEIGHT))
        if contents == kind.CT_MenuItem:
            if (
                isinstance(option, QStyleOptionMenuItem)
                and option.menuItemType == QStyleOptionMenuItem.MenuItemType.Separator
            ):
                # Carbon's menu divider: 1 px with spacing-02 above and below.
                return QSize(result.width(), 2 * SPACING["spacing-02"] + 1)
            return QSize(result.width() + PADDING, max(result.height(), CONTROL_HEIGHT))
        if contents == kind.CT_TabBarTab:
            if isinstance(option, QStyleOptionTab):
                # The selected tab's label is semibold: every tab is wide enough for it,
                # so a label is never clipped and tabs keep their width when selected.
                extra = QFontMetricsF(text_font(TextRole.HEADING)).horizontalAdvance(
                    option.text
                ) - QFontMetricsF(text_font(TextRole.BODY)).horizontalAdvance(option.text)
                result = QSize(result.width() + math.ceil(extra), result.height())
            if isinstance(widget, QTabBar) and isinstance(widget.parent(), QMainWindow):
                # Tabbed panels: the tabs stand in for the panel title bar.
                return QSize(result.width(), CONTROL_HEIGHT)
            return QSize(result.width(), max(result.height(), TAB_HEIGHT))
        return result

    def subElementRect(self, element, option, widget=None):  # type: ignore[override]
        if (
            element == QStyle.SubElement.SE_HeaderLabel
            and isinstance(option, QStyleOptionHeader)
            and option.orientation == Qt.Orientation.Horizontal
        ):
            # The label draws its own 16 px padding (see sizeFromContents); only the
            # sort arrow takes room from it.
            return option.rect.adjusted(0, 0, -_header_arrow_room(option), 0)
        rect = super().subElementRect(element, option, widget)  # type: ignore[arg-type]
        if (
            element == QStyle.SubElement.SE_LineEditContents
            and isinstance(widget, QLineEdit)
            and widget.hasFrame()
        ):
            # In a number cell the unit suffix follows the text.
            end_padding = 0 if _is_number_cell(widget.parentWidget()) else PADDING
            return option.rect.adjusted(PADDING, 0, -end_padding, 0)
        return rect

    def subControlRect(self, control, option, sub_control, widget=None):  # type: ignore[override]
        complex_ = QStyle.ComplexControl
        sub = QStyle.SubControl
        rect = option.rect
        if control == complex_.CC_ComboBox:
            arrow_width = ICON_SIZE + PADDING
            if sub_control == sub.SC_ComboBoxArrow:
                return QRect(rect.right() - arrow_width + 1, rect.top(), arrow_width, rect.height())
            if sub_control == sub.SC_ComboBoxEditField:
                return rect.adjusted(PADDING, 0, -(arrow_width + GAP), 0)
            if sub_control == sub.SC_ComboBoxFrame:
                return rect
        if control == complex_.CC_SpinBox:
            button_width = ICON_SIZE + GAP
            half = rect.height() // 2
            if sub_control == sub.SC_SpinBoxUp:
                return QRect(rect.right() - button_width + 1, rect.top(), button_width, half)
            if sub_control == sub.SC_SpinBoxDown:
                return QRect(
                    rect.right() - button_width + 1,
                    rect.top() + half,
                    button_width,
                    rect.height() - half,
                )
            if sub_control == sub.SC_SpinBoxEditField:
                return rect.adjusted(PADDING, 0, -button_width, 0)
            if sub_control == sub.SC_SpinBoxFrame:
                return rect
        if control == complex_.CC_ScrollBar and isinstance(option, QStyleOptionSlider):
            return self._scroll_bar_rect(option, sub_control)
        if control == complex_.CC_Slider and isinstance(option, QStyleOptionSlider):
            return self._slider_rect(option, sub_control)
        return super().subControlRect(control, option, sub_control, widget)  # type: ignore[arg-type]

    @staticmethod
    def _slider_rect(option: QStyleOptionSlider, sub: QStyle.SubControl) -> QRect:
        """The groove fills the slider; the handle is the active thumb's square,
        its centre running from one end of the track to the other."""
        rect = option.rect
        horizontal = option.orientation == Qt.Orientation.Horizontal
        length = rect.width() if horizontal else rect.height()
        position = QStyle.sliderPositionFromValue(
            option.minimum,
            option.maximum,
            option.sliderPosition,
            max(0, length - SLIDER_THUMB_ACTIVE),
            option.upsideDown,
        )
        if sub == QStyle.SubControl.SC_SliderHandle:
            if horizontal:
                return QRect(
                    rect.left() + position,
                    rect.center().y() - SLIDER_THUMB_ACTIVE // 2 + 1,
                    SLIDER_THUMB_ACTIVE,
                    SLIDER_THUMB_ACTIVE,
                )
            return QRect(
                rect.center().x() - SLIDER_THUMB_ACTIVE // 2 + 1,
                rect.top() + position,
                SLIDER_THUMB_ACTIVE,
                SLIDER_THUMB_ACTIVE,
            )
        if sub == QStyle.SubControl.SC_SliderGroove:
            return rect
        return QRect()

    def _scroll_bar_rect(self, option: QStyleOptionSlider, sub: QStyle.SubControl) -> QRect:
        """Scroll bars without step buttons: the slider runs the whole groove."""
        rect = option.rect
        horizontal = option.orientation == Qt.Orientation.Horizontal
        length = rect.width() if horizontal else rect.height()
        span = option.maximum - option.minimum
        if span <= 0:
            slider_length = length
        else:
            slider_length = max(
                self.pixelMetric(QStyle.PixelMetric.PM_ScrollBarSliderMin, option),
                length * option.pageStep // (span + option.pageStep),
            )
        slider_length = min(slider_length, length)
        start = QStyle.sliderPositionFromValue(
            option.minimum,
            option.maximum,
            option.sliderPosition,
            length - slider_length,
            option.upsideDown,
        )

        def along(offset: int, extent: int) -> QRect:
            if horizontal:
                return QRect(rect.left() + offset, rect.top(), extent, rect.height())
            return QRect(rect.left(), rect.top() + offset, rect.width(), extent)

        sub_control = QStyle.SubControl
        if sub == sub_control.SC_ScrollBarSlider:
            return along(start, slider_length)
        if sub == sub_control.SC_ScrollBarSubPage:
            return along(0, start)
        if sub == sub_control.SC_ScrollBarAddPage:
            return along(start + slider_length, length - start - slider_length)
        if sub == sub_control.SC_ScrollBarGroove:
            return rect
        return QRect()

    # Painting -----------------------------------------------------------------

    def drawPrimitive(self, element, option, painter, widget=None):  # type: ignore[override]
        primitive = QStyle.PrimitiveElement
        if element == primitive.PE_IndicatorDockWidgetResizeHandle:
            self._draw_panel_divider(painter, option.rect)
            return
        if element == primitive.PE_PanelLineEdit:
            self._draw_line_edit(painter, option, widget)
            return
        if element in (primitive.PE_FrameLineEdit, primitive.PE_FrameButtonTool):
            return
        if element == primitive.PE_PanelButtonTool:
            self._draw_ghost(painter, option)
            return
        if (
            element in (primitive.PE_IndicatorArrowDown, primitive.PE_IndicatorArrowRight)
            and isinstance(widget, QToolButton)
            and widget.arrowType() != Qt.ArrowType.NoArrow
        ):
            # The title of a part that folds, as Carbon's accordion.
            down = element == primitive.PE_IndicatorArrowDown
            center = QRectF(option.rect).center()
            _chevron(painter, center, "down" if down else "right", color("icon-primary"))
            return
        if element == primitive.PE_IndicatorCheckBox:
            self._draw_checkbox(painter, option)
            return
        if element == primitive.PE_IndicatorRadioButton:
            self._draw_radio(painter, option)
            return
        if element in (primitive.PE_PanelItemViewItem, primitive.PE_PanelItemViewRow):
            self._draw_item_background(element, painter, option, widget)
            return
        if element == primitive.PE_IndicatorBranch:
            self._draw_branch(painter, option)
            return
        if element == primitive.PE_Frame:
            if not isinstance(widget, QAbstractItemView):
                self._draw_border(painter, option.rect)
            return
        if element == primitive.PE_FrameGroupBox:
            self._draw_border(painter, option.rect)
            return
        if element in (primitive.PE_PanelMenu, primitive.PE_FrameMenu, primitive.PE_PanelTipLabel):
            self._draw_popup(element, painter, option)
            return
        if element in (
            primitive.PE_FrameFocusRect,  # Carbon controls draw their own focus outline.
            primitive.PE_FrameTabWidget,
            primitive.PE_FrameTabBarBase,
        ):
            return
        super().drawPrimitive(element, option, painter, widget)

    def standardIcon(self, standard_icon, option=None, widget=None):  # type: ignore[override]
        pixmap = QStyle.StandardPixmap
        if standard_icon in (
            pixmap.SP_TitleBarCloseButton,
            pixmap.SP_DockWidgetCloseButton,
            pixmap.SP_TabCloseButton,
        ):
            return _panel_icon("close")
        if standard_icon == pixmap.SP_TitleBarNormalButton:
            return _panel_icon("launch")
        return super().standardIcon(standard_icon, option, widget)

    def drawControl(self, element, option, painter, widget=None):  # type: ignore[override]
        control = QStyle.ControlElement
        if element == control.CE_DockWidgetTitle and isinstance(widget, QDockWidget):
            self._draw_panel_title(painter, option, widget)
            return
        if self._draw_push_button(element, option, painter, widget):
            return
        if self._draw_row_header(element, option, painter, widget):
            return
        if element in (control.CE_HeaderSection, control.CE_HeaderEmptyArea):
            hovered = element == control.CE_HeaderSection and bool(
                option.state & QStyle.StateFlag.State_MouseOver
            )
            painter.fillRect(
                option.rect, color("layer-accent-hover-01" if hovered else "layer-accent-01")
            )
            return
        if self._draw_column_header(element, option, painter, widget):
            return
        if element == control.CE_ItemViewItem and isinstance(option, QStyleOptionViewItem):
            if isinstance(widget, QTreeView) and not option.state & (
                QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_MouseOver
            ):
                # Carbon tree nodes read text-secondary until hovered or selected.
                option = QStyleOptionViewItem(option)
                option.palette.setColor(QPalette.ColorRole.Text, color("text-secondary"))
            super().drawControl(element, option, painter, widget)
            return
        if (
            element == control.CE_MenuItem
            and isinstance(option, QStyleOptionMenuItem)
            and option.menuItemType == QStyleOptionMenuItem.MenuItemType.Separator
        ):
            y = option.rect.center().y()
            painter.fillRect(
                QRect(option.rect.left(), y, option.rect.width(), 1), color("border-subtle-01")
            )
            return
        if element == control.CE_ToolBar:
            self._draw_toolbar(painter, option.rect, widget)
            return
        if element == control.CE_MenuBarEmptyArea:
            return  # The header behind the menu bar paints the background.
        if element == control.CE_MenuBarItem and isinstance(option, QStyleOptionMenuItem):
            self._draw_header_menu_item(painter, option)
            return
        if (
            element == control.CE_TabBarTabShape
            and isinstance(option, QStyleOptionTab)
            and self._draw_tab_shape(painter, option)
        ):
            return
        if element == control.CE_TabBarTabLabel and isinstance(option, QStyleOptionTab):
            self._draw_tab_label(painter, option, widget)
            return
        super().drawControl(element, option, painter, widget)

    def drawComplexControl(self, control, option, painter, widget=None):  # type: ignore[override]
        complex_ = QStyle.ComplexControl
        if control == complex_.CC_ComboBox and isinstance(option, QStyleOptionComboBox):
            _draw_field(painter, option, widget)
            arrow = self.subControlRect(control, option, QStyle.SubControl.SC_ComboBoxArrow, widget)
            enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
            popup_open = bool(option.state & QStyle.StateFlag.State_On)
            center = QRectF(arrow).center() - QPointF(PADDING / 2 - ICON_SIZE / 4, 0)
            _chevron(
                painter,
                center,
                "up" if popup_open else "down",
                color("icon-primary" if enabled else "icon-disabled"),
            )
            return
        if control == complex_.CC_SpinBox and isinstance(option, QStyleOptionSpinBox):
            _draw_field(painter, option, widget)
            enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
            for sub, direction in (
                (QStyle.SubControl.SC_SpinBoxUp, "up"),
                (QStyle.SubControl.SC_SpinBoxDown, "down"),
            ):
                button = self.subControlRect(control, option, sub, widget)
                if enabled and option.activeSubControls & sub:
                    painter.fillRect(button, color("background-hover"))
                _chevron(
                    painter,
                    QRectF(button).center(),
                    direction,
                    color("icon-primary" if enabled else "icon-disabled"),
                    size=6,
                )
            return
        if control == complex_.CC_ScrollBar and isinstance(option, QStyleOptionSlider):
            self._draw_scroll_bar(painter, option, widget)
            return
        if control == complex_.CC_Slider and isinstance(option, QStyleOptionSlider):
            self._draw_slider(painter, option, widget)
            return
        super().drawComplexControl(control, option, painter, widget)

    def _draw_slider(
        self, painter: QPainter, option: QStyleOptionSlider, widget: QWidget | None
    ) -> None:
        """Carbon's slider: a 2 px ``border-subtle`` track, filled up to the thumb
        in ``layer-selected-inverse`` (``border-interactive`` while focused), and
        a round thumb of 14 px that grows to 20 px while hovered, focused or
        dragged. Focused, the thumb turns ``interactive`` with a ``layer`` ring
        inside; dragged, it keeps its color inside a 2 px ``interactive`` ring."""
        state = QStyle.StateFlag
        enabled = bool(option.state & state.State_Enabled)
        focused = enabled and bool(option.state & state.State_HasFocus)
        on_handle = bool(option.activeSubControls & QStyle.SubControl.SC_SliderHandle)
        hovered = enabled and on_handle and bool(option.state & state.State_MouseOver)
        dragged = enabled and on_handle and bool(option.state & state.State_Sunken)
        handle = QRectF(self._slider_rect(option, QStyle.SubControl.SC_SliderHandle)).center()
        rect = QRectF(option.rect)
        horizontal = option.orientation == Qt.Orientation.Horizontal
        half = SLIDER_THUMB_ACTIVE / 2

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if horizontal:
            start = QPointF(rect.left() + half, handle.y())
            end = QPointF(rect.right() + 1 - half, handle.y())
        else:
            start = QPointF(handle.x(), rect.top() + half)
            end = QPointF(handle.x(), rect.bottom() + 1 - half)
        if option.upsideDown:
            start, end = end, start

        def track(a: QPointF, b: QPointF, fill: QColor) -> None:
            painter.setBrush(fill)
            if horizontal:
                left, right = sorted((a.x(), b.x()))
                painter.drawRect(QRectF(left, a.y() - SLIDER_TRACK / 2, right - left, SLIDER_TRACK))
            else:
                top, bottom = sorted((a.y(), b.y()))
                painter.drawRect(QRectF(a.x() - SLIDER_TRACK / 2, top, SLIDER_TRACK, bottom - top))

        disabled = color("border-disabled")
        track(start, end, color("border-subtle-01") if enabled else disabled)
        fill = color("border-interactive" if focused else "layer-selected-inverse")
        track(start, handle, fill if enabled else disabled)

        diameter = SLIDER_THUMB_ACTIVE if (hovered or dragged or focused) else SLIDER_THUMB
        thumb = QRectF(0, 0, diameter, diameter)
        thumb.moveCenter(handle)
        if not enabled:
            painter.setBrush(disabled)
            painter.drawEllipse(thumb)
        elif focused:
            painter.setBrush(color("interactive"))
            painter.drawEllipse(thumb)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(color("layer-01" if _on_layer(widget) else "background"), 1))
            painter.drawEllipse(thumb.adjusted(2.5, 2.5, -2.5, -2.5))
        else:
            painter.setBrush(color("layer-selected-inverse"))
            painter.drawEllipse(thumb)
            if dragged:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(color("interactive"), 2))
                painter.drawEllipse(thumb.adjusted(1, 1, -1, -1))
        painter.restore()

    # Pieces -------------------------------------------------------------------

    @staticmethod
    def _draw_line_edit(painter: QPainter, option: QStyleOption, widget: QWidget | None) -> None:
        """Framed line edits and item view editors are Carbon fields; inside a
        number cell the cell paints the field instead."""
        if isinstance(widget, QWidget) and _is_number_cell(widget.parentWidget()):
            return
        # A view's inline editor is frameless, yet must hide the item text it edits.
        if isinstance(option, QStyleOptionFrame) and (
            option.lineWidth > 0 or _is_item_view_editor(widget)
        ):
            read_only = isinstance(widget, QLineEdit) and widget.isReadOnly()
            _draw_field(painter, option, widget, read_only=read_only)
            if isinstance(widget, QWidget) and widget.property("expressionError") is True:
                # Carbon's invalid field: a 2 px support-error outline.
                _focus_outline(painter, option.rect, "support-error")

    @staticmethod
    def _draw_branch(painter: QPainter, option: QStyleOption) -> None:
        """Tree branches: a chevron for nodes with children, no lines."""
        state = option.state
        if not state & QStyle.StateFlag.State_Children:
            return
        highlighted = state & (QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_MouseOver)
        _chevron(
            painter,
            QRectF(option.rect).center(),
            "down" if state & QStyle.StateFlag.State_Open else "right",
            color("icon-primary" if highlighted else "icon-secondary"),
        )

    @classmethod
    def _draw_popup(
        cls, element: QStyle.PrimitiveElement, painter: QPainter, option: QStyleOption
    ) -> None:
        """Menus on ``layer-01`` with a subtle border; tool tips inverse with
        2 px corners."""
        if element == QStyle.PrimitiveElement.PE_PanelTipLabel:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color("background-inverse"))
            painter.drawRoundedRect(QRectF(option.rect), 2, 2)
            painter.restore()
            return
        if element == QStyle.PrimitiveElement.PE_PanelMenu:
            painter.fillRect(option.rect, color("layer-01"))
        cls._draw_border(painter, option.rect)

    @staticmethod
    def _draw_border(painter: QPainter, rect: QRect) -> None:
        painter.save()
        painter.setPen(QPen(color("border-subtle-01"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect.adjusted(0, 0, -1, -1))
        painter.restore()

    @staticmethod
    def _draw_ghost(painter: QPainter, option: QStyleOption) -> None:
        """Icon and tool buttons: Carbon ghost buttons."""
        state = option.state
        if not state & QStyle.StateFlag.State_Enabled:
            return
        if state & QStyle.StateFlag.State_Sunken:
            painter.fillRect(option.rect, color("background-active"))
        elif state & QStyle.StateFlag.State_On:
            painter.fillRect(option.rect, color("layer-selected-01"))
        elif state & QStyle.StateFlag.State_MouseOver:
            painter.fillRect(option.rect, color("background-hover"))

    def _draw_push_button(self, element, option, painter, widget) -> bool:
        """A push button's bevel, and a filled button's label in on-color text."""
        if not isinstance(option, QStyleOptionButton):
            return False
        swatch = widget.property(_SWATCH_PROPERTY) if widget is not None else None
        if element == QStyle.ControlElement.CE_PushButtonBevel:
            if isinstance(swatch, str):
                self._draw_swatch_button(painter, option, widget, QColor(swatch))
            else:
                self._draw_button(painter, option, widget)
            return True
        if element == QStyle.ControlElement.CE_PushButtonLabel and isinstance(swatch, str):
            return True  # Drawn with the bevel, over the whole button.
        if element == QStyle.ControlElement.CE_PushButtonLabel and not _is_ghost_button(
            option, widget
        ):
            super().drawControl(element, _on_color_label(option), painter, widget)
            return True
        return False

    @staticmethod
    def _draw_swatch_button(
        painter: QPainter,
        option: QStyleOptionButton,
        widget: QWidget | None,
        value: QColor,
    ) -> None:
        """A color swatch button drawn as a Carbon field: swatch square at the
        left edge, field surface and primary text following it."""
        rect = option.rect
        state = option.state
        enabled = bool(state & QStyle.StateFlag.State_Enabled)
        on_layer = _on_layer(widget)
        if not enabled:
            bg = color("button-disabled")
        elif state & QStyle.StateFlag.State_Sunken:
            bg = color("layer-active-02" if on_layer else "layer-active-01")
        elif state & QStyle.StateFlag.State_MouseOver:
            bg = color("field-hover-02" if on_layer else "field-hover-01")
        else:
            bg = color("field-02" if on_layer else "field-01")
        painter.fillRect(rect, bg)
        CarbonStyle._draw_border(painter, rect)
        square = QRect(rect.left(), rect.top(), rect.height(), rect.height())
        painter.fillRect(square, value)
        if option.text:
            painter.save()
            painter.setPen(color("text-primary" if enabled else "text-disabled"))
            painter.drawText(
                rect.adjusted(square.width() + GAP, 0, -GAP, 0),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                option.text,
            )
            painter.restore()
        if (
            enabled
            and state & QStyle.StateFlag.State_HasFocus
            and state & QStyle.StateFlag.State_KeyboardFocusChange
        ):
            _focus_outline(painter, rect)

    @staticmethod
    def _draw_button(painter: QPainter, option: QStyleOptionButton, widget: QWidget | None) -> None:
        state = option.state
        enabled = bool(state & QStyle.StateFlag.State_Enabled)
        role = widget.property(_ROLE_PROPERTY) if widget is not None else None
        variant = widget.property(_VARIANT_PROPERTY) if widget is not None else None
        if _is_ghost_button(option, widget):
            kind = "ghost"
        elif role == "primary" and variant in (None, "filled"):
            kind = "primary"
        else:
            kind = "secondary"
        if kind == "ghost":
            CarbonStyle._draw_ghost(painter, option)
        else:
            if not enabled:
                background = color("button-disabled")
            elif state & QStyle.StateFlag.State_Sunken:
                background = color(f"button-{kind}-active")
            elif state & QStyle.StateFlag.State_MouseOver:
                background = color(f"button-{kind}-hover")
            else:
                background = color(f"button-{kind}")
            painter.fillRect(option.rect, background)
        if (
            enabled
            and state & QStyle.StateFlag.State_HasFocus
            and state & QStyle.StateFlag.State_KeyboardFocusChange
        ):
            # Carbon button focus: a focus ring with a background inset.
            _focus_outline(painter, option.rect)
            painter.save()
            painter.setPen(QPen(color("background"), 1))
            painter.drawRect(option.rect.adjusted(2, 2, -3, -3))
            painter.restore()

    @staticmethod
    def _draw_checkbox(painter: QPainter, option: QStyleOption) -> None:
        state = option.state
        enabled = bool(state & QStyle.StateFlag.State_Enabled)
        box = QRectF(0, 0, CHECKBOX_SIZE, CHECKBOX_SIZE)
        box.moveCenter(QRectF(option.rect).center())
        mark = color("icon-primary" if enabled else "icon-disabled")
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        checked = bool(state & QStyle.StateFlag.State_On)
        partial = bool(state & QStyle.StateFlag.State_NoChange)
        if checked or partial:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(mark)
            painter.drawRoundedRect(box, 2, 2)
            pen = QPen(color("icon-inverse"), 2 if partial else 1.5)
            pen.setCapStyle(Qt.PenCapStyle.SquareCap)
            painter.setPen(pen)
            if partial:
                y = box.center().y()
                painter.drawLine(QPointF(box.left() + 4, y), QPointF(box.right() - 4, y))
            else:
                painter.drawPolyline(
                    QPolygonF(
                        [
                            box.topLeft() + QPointF(4, 8),
                            box.topLeft() + QPointF(6.5, 10.5),
                            box.topLeft() + QPointF(12, 5),
                        ]
                    )
                )
        else:
            painter.setPen(QPen(mark, 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 2, 2)
        if enabled and state & QStyle.StateFlag.State_HasFocus:
            painter.setPen(QPen(color("focus"), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box.adjusted(-2, -2, 2, 2), 3, 3)
        painter.restore()

    @staticmethod
    def _draw_radio(painter: QPainter, option: QStyleOption) -> None:
        state = option.state
        enabled = bool(state & QStyle.StateFlag.State_Enabled)
        circle = QRectF(0, 0, RADIO_SIZE, RADIO_SIZE)
        circle.moveCenter(QRectF(option.rect).center())
        mark = color("icon-primary" if enabled else "icon-disabled")
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(mark, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(circle.adjusted(0.5, 0.5, -0.5, -0.5))
        if state & QStyle.StateFlag.State_On:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(mark)
            painter.drawEllipse(circle.center(), 4, 4)
        if enabled and state & QStyle.StateFlag.State_HasFocus:
            painter.setPen(QPen(color("focus"), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(circle.adjusted(-2, -2, 2, 2))
        painter.restore()

    @staticmethod
    def _draw_item_background(
        element: QStyle.PrimitiveElement,
        painter: QPainter,
        option: QStyleOption,
        widget: QWidget | None,
    ) -> None:
        """Rows: ``layer-selected`` when selected, ``layer-hover`` on hover; a
        tree's selected node gets Carbon's 4 px ``interactive`` bar, a table's
        rows a ``border-subtle`` bottom border."""
        state = option.state
        selected = bool(state & QStyle.StateFlag.State_Selected)
        hovered = bool(state & QStyle.StateFlag.State_MouseOver) and bool(
            state & QStyle.StateFlag.State_Enabled
        )
        rect = option.rect
        if selected:
            painter.fillRect(
                rect, color("layer-selected-hover-01" if hovered else "layer-selected-01")
            )
        elif hovered:
            painter.fillRect(rect, color("layer-hover-01"))
        if (
            selected
            and isinstance(widget, QTreeView)
            and rect.left() <= widget.visualRect(widget.rootIndex()).left() + 1
            and element == QStyle.PrimitiveElement.PE_PanelItemViewRow
        ):
            painter.fillRect(
                QRect(rect.left(), rect.top(), ACTIVE_BAR_WIDTH, rect.height()),
                color("interactive"),
            )
        if element == QStyle.PrimitiveElement.PE_PanelItemViewItem and isinstance(
            widget, QTableView
        ):
            painter.fillRect(
                QRect(rect.left(), rect.bottom(), rect.width(), 1), color("border-subtle-01")
            )

    @staticmethod
    def _draw_panel_divider(painter: QPainter, rect: QRect) -> None:
        """The gap between panels: panel surface with a 1 px divider down its
        middle; the whole gap still drags."""
        painter.fillRect(rect, color("layer-01"))
        if rect.width() < rect.height():
            line = QRect(rect.center().x(), rect.top(), 1, rect.height())
        else:
            line = QRect(rect.left(), rect.center().y(), rect.width(), 1)
        painter.fillRect(line, color("border-subtle-01"))

    @staticmethod
    def _draw_header_menu_item(painter: QPainter, option: QStyleOptionMenuItem) -> None:
        """A header menu item: ``text-secondary`` on the header, ``text-primary``
        on ``background-hover`` when hovered and ``layer-01`` while open."""
        state = option.state
        active = bool(state & QStyle.StateFlag.State_Selected)
        open_ = bool(state & QStyle.StateFlag.State_Sunken)
        if open_:
            painter.fillRect(option.rect, color("layer-01"))
        elif active:
            painter.fillRect(option.rect, color("background-hover"))
        enabled = bool(state & QStyle.StateFlag.State_Enabled)
        token = "text-primary" if active or open_ else "text-secondary"
        painter.setPen(color(token if enabled else "text-disabled"))
        painter.drawText(
            option.rect,
            int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextHideMnemonic),
            option.text,
        )

    @staticmethod
    def _draw_panel_title(painter: QPainter, option: QStyleOption, dock: QDockWidget) -> None:
        """A panel title bar: ``layer-01`` across the dock with a
        ``border-subtle`` bottom edge and heading-compact-01 text, 16 px in."""
        rect = option.rect
        bar = QRect(0, rect.top(), dock.width(), rect.height())
        painter.save()
        painter.fillRect(bar, color("layer-01"))
        painter.fillRect(QRect(bar.left(), bar.bottom(), bar.width(), 1), color("border-subtle-01"))
        painter.setFont(text_font(TextRole.HEADING))
        painter.setPen(color("text-primary"))
        text_rect = QRect(PADDING, rect.top(), rect.right() - PADDING, rect.height())
        text = painter.fontMetrics().elidedText(
            dock.windowTitle(), Qt.TextElideMode.ElideRight, text_rect.width()
        )
        painter.drawText(
            text_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text
        )
        painter.restore()

    @staticmethod
    def _draw_row_header(
        element: QStyle.ControlElement,
        option: QStyleOption,
        painter: QPainter,
        widget: QWidget | None,
    ) -> bool:
        """Row labels (a vertical header) read as the table's first column:
        Carbon tables have no row header. Returns whether it drew ``element``."""
        if not (
            isinstance(option, QStyleOptionHeader)
            and option.orientation == Qt.Orientation.Vertical
            and element
            in (QStyle.ControlElement.CE_HeaderSection, QStyle.ControlElement.CE_HeaderLabel)
        ):
            return False
        rect = option.rect
        if element == QStyle.ControlElement.CE_HeaderSection:
            painter.fillRect(rect, option.palette.base())
            painter.fillRect(
                QRect(rect.left(), rect.bottom(), rect.width(), 1), color("border-subtle-01")
            )
            return True
        painter.save()
        painter.setFont(widget.font() if widget is not None else painter.font())
        painter.setPen(color("text-primary"))
        text_rect = rect.adjusted(PADDING, 0, -GAP, 0)
        text = painter.fontMetrics().elidedText(
            option.text, Qt.TextElideMode.ElideRight, text_rect.width()
        )
        painter.drawText(
            text_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text
        )
        painter.restore()
        return True

    def _draw_column_header(
        self,
        element: QStyle.ControlElement,
        option: QStyleOption,
        painter: QPainter,
        widget: QWidget | None,
    ) -> bool:
        """Column headers draw their label over the whole section: Fusion would
        inset it by its header margin, taking from the width ``sizeFromContents``
        gave the label and its padding. Returns whether it drew ``element``."""
        control = QStyle.ControlElement
        if not (
            element in (control.CE_Header, control.CE_HeaderLabel)
            and isinstance(option, QStyleOptionHeader)
            and option.orientation == Qt.Orientation.Horizontal
        ):
            return False
        if element == control.CE_HeaderLabel:
            self._draw_header_label(painter, option, widget)
            return True
        self.drawControl(control.CE_HeaderSection, option, painter, widget)
        label = QStyleOptionHeader(option)
        label.rect = self.subElementRect(QStyle.SubElement.SE_HeaderLabel, option, widget)
        self._draw_header_label(painter, label, widget)
        if option.sortIndicator != QStyleOptionHeader.SortIndicator.None_:
            arrow = QStyleOptionHeader(option)
            arrow.rect = self.subElementRect(QStyle.SubElement.SE_HeaderArrow, option, widget)
            self.drawPrimitive(
                QStyle.PrimitiveElement.PE_IndicatorHeaderArrow, arrow, painter, widget
            )
        return True

    @staticmethod
    def _draw_header_label(
        painter: QPainter, option: QStyleOptionHeader, widget: QWidget | None
    ) -> None:
        """Carbon table headers: heading-compact-01 (semibold), left-aligned with
        16 px padding."""
        rect = option.rect.adjusted(PADDING, 0, -PADDING, 0)
        painter.save()
        painter.setFont(text_font(TextRole.HEADING))
        painter.setPen(color("text-primary"))
        if not option.icon.isNull():
            icon_rect = QRect(rect.left(), rect.center().y() - ICON_SIZE // 2, ICON_SIZE, ICON_SIZE)
            option.icon.paint(painter, icon_rect)
            rect.setLeft(icon_rect.right() + GAP)
        text = painter.fontMetrics().elidedText(
            option.text, Qt.TextElideMode.ElideRight, rect.width()
        )
        painter.drawText(
            rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text
        )
        painter.restore()

    @staticmethod
    def _draw_tab_shape(painter: QPainter, option: QStyleOptionTab) -> bool:
        """Carbon line tabs: a 2 px underline, ``border-interactive`` when
        selected. Returns False for tabs on the sides, which stay Fusion's."""
        north = option.shape in (QTabBar.Shape.RoundedNorth, QTabBar.Shape.TriangularNorth)
        south = option.shape in (QTabBar.Shape.RoundedSouth, QTabBar.Shape.TriangularSouth)
        if not (north or south):
            return False
        state = option.state
        if state & QStyle.StateFlag.State_Selected:
            line = color("border-interactive")
        elif state & QStyle.StateFlag.State_MouseOver:
            line = color("border-strong-01")
        else:
            line = color("border-subtle-01")
        rect = option.rect
        y = rect.bottom() - 1 if north else rect.top()
        painter.fillRect(QRect(rect.left(), y, rect.width(), 2), line)
        return True

    @staticmethod
    def _draw_toolbar(painter: QPainter, rect: QRect, widget: QWidget | None) -> None:
        """Draw a 1 px ``border-subtle-01`` divider separating the toolbar from the workspace."""
        area = Qt.ToolBarArea.TopToolBarArea
        if isinstance(widget, QToolBar):
            parent = widget.parentWidget()
            if isinstance(parent, QMainWindow):
                area = parent.toolBarArea(widget)
            elif widget.orientation() == Qt.Orientation.Vertical:
                area = Qt.ToolBarArea.LeftToolBarArea
        if area == Qt.ToolBarArea.BottomToolBarArea:
            line = QRect(rect.left(), rect.top(), rect.width(), 1)
        elif area == Qt.ToolBarArea.LeftToolBarArea:
            line = QRect(rect.right(), rect.top(), 1, rect.height())
        elif area == Qt.ToolBarArea.RightToolBarArea:
            line = QRect(rect.left(), rect.top(), 1, rect.height())
        else:
            line = QRect(rect.left(), rect.bottom(), rect.width(), 1)
        painter.fillRect(line, color("border-subtle-01"))

    def _draw_tab_label(
        self, painter: QPainter, option: QStyleOptionTab, widget: QWidget | None
    ) -> None:
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        tab_option = QStyleOptionTab(option)
        text = color("text-primary" if selected or hovered else "text-secondary")
        tab_option.palette.setColor(QPalette.ColorRole.WindowText, text)
        tab_option.palette.setColor(QPalette.ColorRole.ButtonText, text)
        painter.save()
        painter.setFont(text_font(TextRole.HEADING if selected else TextRole.BODY))
        if not tab_option.text and not tab_option.icon.isNull() and not (selected or hovered):
            painter.setOpacity(0.65)
        super().drawControl(QStyle.ControlElement.CE_TabBarTabLabel, tab_option, painter, widget)
        painter.restore()

    def _draw_scroll_bar(
        self, painter: QPainter, option: QStyleOptionSlider, widget: QWidget | None
    ) -> None:
        slider = self.subControlRect(
            QStyle.ComplexControl.CC_ScrollBar, option, QStyle.SubControl.SC_ScrollBarSlider, widget
        )
        if option.maximum == option.minimum:
            return
        active = option.activeSubControls & QStyle.SubControl.SC_ScrollBarSlider
        hovered = bool(active) and bool(
            option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Sunken)
        )
        inset = 3
        thumb = QRectF(slider).adjusted(inset, inset, -inset, -inset)
        radius = min(thumb.width(), thumb.height()) / 2
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color("gray-50" if hovered else "border-strong-01"))
        painter.drawRoundedRect(thumb, radius, radius)
        painter.restore()


__all__ = [
    "CONTROL_HEIGHT",
    "DEFAULT_FONT_SIZE",
    "FONT_SIZES",
    "MONO_FAMILY",
    "ROW_HEIGHT",
    "SANS_FAMILY",
    "TITLE_PADDING_BOTTOM",
    "TITLE_PADDING_TOP",
    "CarbonStyle",
    "TextRole",
    "color",
    "font_size",
    "item_view_palette",
    "load_fonts",
    "menu_palette",
    "palette",
    "scaled_point_size",
    "set_font_size",
    "text_font",
]
