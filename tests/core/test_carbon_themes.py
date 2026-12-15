"""Carbon's four themes, panel layers and the header menu bar."""

import unittest
from unittest.mock import patch

from PySide6.QtGui import QFont, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QMenuBar,
    QStyle,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.carbon_tokens import THEMES
from setuav_studio.ui.style.theme import (
    apply_theme,
    chart_color,
    set_text_style,
    status_color,
    tokens,
)
from tests._common import get_qapp


class CarbonThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        apply_theme(self.app, carbon.DEFAULT_THEME)
        self.addCleanup(apply_theme, self.app, carbon.DEFAULT_THEME)

    def test_four_themes_are_offered_lightest_first(self) -> None:
        self.assertEqual(
            carbon.theme_names(),
            {"white": "Light", "g10": "Light Gray", "g90": "Dark Gray", "g100": "Dark"},
        )
        with self.assertRaises(ValueError):
            carbon.set_theme("solarized")

    def test_switching_the_theme_recolors_palette_tokens_and_text(self) -> None:
        label = QLabel("hint")
        self.addCleanup(label.deleteLater)
        set_text_style(label, color="text-helper")

        for theme in THEMES:
            values = carbon.theme_tokens(theme)
            with self.subTest(theme=theme):
                apply_theme(self.app, theme)
                self.assertEqual(carbon.current_theme(), theme)
                window = self.app.palette().color(QPalette.ColorRole.Window)
                self.assertEqual(window.name(), values["background"])
                self.assertEqual(tokens()["text"], values["text-primary"])
                self.assertEqual(status_color("error"), values["support-error"])
                text = label.palette().color(QPalette.ColorRole.WindowText)
                self.assertEqual(text.name(), values["text-helper"])
        apply_theme(self.app, "white")
        self.assertEqual(chart_color("blue"), "#0f62fe")  # blue-60 on light themes
        apply_theme(self.app, "g100")
        self.assertEqual(chart_color("blue"), "#78a9ff")  # blue-40 on dark themes

    def test_switching_the_theme_keeps_plex_in_tables_headers_and_menus(self) -> None:
        # A new style makes Qt load the platform's per-class fonts again: on
        # GNOME the system's Ubuntu Sans for item views, headers and menus.
        system = QFont("DejaVu Sans", 12)
        set_style = self.app.setStyle

        def set_style_like_gnome(style) -> None:
            set_style(style)
            for class_name in ("QAbstractItemView", "QHeaderView", "QMenu"):
                QApplication.setFont(system, class_name)  # type: ignore[arg-type]

        table = QTableWidget()
        self.addCleanup(table.deleteLater)
        with patch.object(self.app, "setStyle", side_effect=set_style_like_gnome):
            apply_theme(self.app, "g90")

        for class_name in ("QAbstractItemView", "QHeaderView", "QMenu"):
            with self.subTest(class_name=class_name):
                font = QApplication.font(class_name)  # type: ignore[call-overload]
                self.assertEqual(font.family(), carbon.SANS_FAMILY)
        self.assertEqual(table.font().family(), carbon.SANS_FAMILY)

    def test_panels_are_layer_01_and_their_fields_use_field_02(self) -> None:
        panel = QWidget()
        self.addCleanup(panel.deleteLater)
        field = QLineEdit(panel)
        QVBoxLayout(panel).addWidget(field)
        carbon.mark_layer(panel)
        panel.ensurePolished()  # As a shown panel is; a theme change polishes it again.

        for theme in ("g10", "g100"):
            with self.subTest(theme=theme):
                apply_theme(self.app, theme)
                layer = panel.palette().color(QPalette.ColorRole.Window)
                self.assertEqual(layer.name(), carbon.theme_tokens(theme)["layer-01"])
                self.assertTrue(panel.autoFillBackground())
                self.assertTrue(carbon._on_layer(field))
        self.assertFalse(carbon._on_layer(QWidget()))

    def test_themes_step_strictly_from_lightest_to_darkest(self) -> None:
        from PySide6.QtGui import QColor

        order = ("white", "g10", "g90", "g100")
        panels: list[int] = []
        windows: list[int] = []
        viewers: list[int] = []
        for theme in order:
            apply_theme(self.app, theme)
            panels.append(QColor(carbon.THEME["layer-01"]).lightness())
            windows.append(QColor(carbon.THEME["background"]).lightness())
            viewers.append(QColor(tokens()["viewer"]).lightness())

        self.assertEqual(panels, sorted(panels, reverse=True))
        self.assertEqual(len(set(panels)), len(order))
        self.assertEqual(windows, sorted(windows, reverse=True))
        self.assertEqual(len(set(windows)), len(order))
        self.assertEqual(viewers, sorted(viewers, reverse=True))
        self.assertEqual(len(set(viewers)), len(order))

    def test_switching_between_all_four_themes_updates_layer_and_tooltip_palettes(self) -> None:
        from PySide6.QtWidgets import QToolTip

        panel = QWidget()
        self.addCleanup(panel.deleteLater)
        carbon.mark_layer(panel)
        panel.ensurePolished()

        for theme in ("g100", "white", "g10", "g90", "white"):
            with self.subTest(theme=theme):
                apply_theme(self.app, theme)
                expected = carbon.theme_tokens(theme)
                # Layer panel picks up both new layer-01 surface and new text-primary.
                self.assertEqual(
                    panel.palette().color(QPalette.ColorRole.Window).name(),
                    expected["layer-01"],
                )
                self.assertEqual(
                    panel.palette().color(QPalette.ColorRole.WindowText).name(),
                    expected["text-primary"],
                )
                # Tooltips track inverse background and inverse text cleanly in every theme.
                tip_palette = QToolTip.palette()
                self.assertEqual(
                    tip_palette.color(QPalette.ColorRole.ToolTipBase).name(),
                    expected["background-inverse"],
                )
                self.assertEqual(
                    tip_palette.color(QPalette.ColorRole.ToolTipText).name(),
                    expected["text-inverse"],
                )

    def test_header_sections_fit_labels_with_fractional_widths(self) -> None:
        from PySide6.QtGui import QFontMetricsF
        from PySide6.QtWidgets import QTableWidget

        table = QTableWidget(1, 3)
        self.addCleanup(table.deleteLater)
        labels = ["Severity", "Duration", "Enabled"]
        table.setHorizontalHeaderLabels(labels)
        header = table.horizontalHeader()
        font = carbon.text_font(carbon.TextRole.HEADING)
        for index, label in enumerate(labels):
            needed = QFontMetricsF(font).horizontalAdvance(label) + 2 * carbon.PADDING
            self.assertGreaterEqual(header.sectionSizeFromContents(index).width(), needed)

    def test_every_text_role_is_its_carbon_token(self) -> None:
        role = carbon.TextRole
        # px at 96 dpi (a point is 4/3 px), semibold, IBM Plex Mono.
        expected = {
            role.PAGE_TITLE: (20, False, False),
            role.SECTION_TITLE: (16, True, False),
            role.HEADING: (14, True, False),
            role.BODY: (14, False, False),
            role.LABEL: (12, False, False),
            role.CODE: (14, False, True),
        }
        self.assertEqual(set(expected), set(role))
        for text_role, (pixels, semibold, mono) in expected.items():
            with self.subTest(role=text_role.name):
                font = carbon.text_font(text_role)
                self.assertAlmostEqual(font.pointSizeF() * 4 / 3, pixels)
                self.assertEqual(font.weight() == QFont.Weight.DemiBold, semibold)
                self.assertEqual(font.family(), carbon.MONO_FAMILY if mono else carbon.SANS_FAMILY)
                self.assertFalse(font.italic())

    def test_every_font_size_scales_all_text_and_fits_a_row(self) -> None:
        from PySide6.QtGui import QFontMetrics

        self.addCleanup(carbon.set_font_size, carbon.DEFAULT_FONT_SIZE)
        default_body = carbon.text_font(carbon.TextRole.BODY).pointSizeF()
        default_label = carbon.text_font(carbon.TextRole.LABEL).pointSizeF()
        default_title = carbon.text_font(carbon.TextRole.SECTION_TITLE).pointSizeF()
        for size, (_name, pixels) in carbon.FONT_SIZES.items():
            with self.subTest(size=size):
                carbon.set_font_size(size)
                body = carbon.text_font(carbon.TextRole.BODY)
                # body-compact-01 at 96 dpi: a point is 4/3 px.
                self.assertAlmostEqual(body.pointSizeF() * 4 / 3, pixels)
                ratio = body.pointSizeF() / default_body
                title = carbon.text_font(carbon.TextRole.SECTION_TITLE)
                self.assertAlmostEqual(title.pointSizeF(), default_title * ratio)
                label = QLabel()
                self.addCleanup(label.deleteLater)
                set_text_style(label, role=carbon.TextRole.LABEL)
                self.assertAlmostEqual(label.font().pointSizeF(), default_label * ratio, places=2)
                self.assertLessEqual(QFontMetrics(body).height(), carbon.ROW_HEIGHT)
        with self.assertRaises(ValueError):
            carbon.set_font_size("huge")

    def test_filled_buttons_write_on_color_text_in_light_themes(self) -> None:
        from PySide6.QtWidgets import QPushButton, QStyleOptionButton

        apply_theme(self.app, "white")
        button = QPushButton("Export CSV")
        self.addCleanup(button.deleteLater)
        option = QStyleOptionButton()
        option.initFrom(button)
        label = carbon._on_color_label(option)
        text = label.palette.color(QPalette.ColorRole.ButtonText).name()
        self.assertEqual(text, THEMES["white"]["text-on-color"])
        button.setEnabled(False)
        option.initFrom(button)
        disabled = carbon._on_color_label(option)
        text = disabled.palette.color(QPalette.ColorRole.ButtonText).name()
        self.assertEqual(text, THEMES["white"]["text-on-color-disabled"])

    def test_filled_buttons_tint_glyph_icons_but_keep_multicolored_ones(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
        from PySide6.QtWidgets import QStyleOptionButton

        apply_theme(self.app, "g100")

        def icon(*colors: str) -> QIcon:
            pixmap = QPixmap(16, 16)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            for index, name in enumerate(colors):
                painter.fillRect(index * 16 // len(colors), 0, 16 // len(colors), 16, QColor(name))
            painter.end()
            return QIcon(pixmap)

        def label_colors(source: QIcon) -> set[str]:
            option = QStyleOptionButton()
            option.state |= QStyle.StateFlag.State_Enabled
            option.icon = source
            label = carbon._on_color_label(option)
            image = label.icon.pixmap(16, 16).toImage()
            return {image.pixelColor(x, 8).name() for x in (2, 13)}

        self.assertEqual(label_colors(icon("#161616")), {THEMES["g100"]["text-on-color"]})
        self.assertEqual(label_colors(icon("#da1e28", "#0f62fe")), {"#da1e28", "#0f62fe"})

    def test_menu_bar_has_no_access_key_underlines(self) -> None:
        bar = QMenuBar()
        self.addCleanup(bar.deleteLater)
        bar.addMenu("&File")
        hint = self.app.style().styleHint(QStyle.StyleHint.SH_UnderlineShortcut, None, bar)
        self.assertEqual(hint, 0)
        self.assertFalse(bar.grab().isNull())


if __name__ == "__main__":
    unittest.main()
