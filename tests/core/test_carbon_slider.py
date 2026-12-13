"""Carbon's slider in the Carbon style: track, fill and thumb."""

import unittest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QSlider, QStyle, QStyleOptionSlider

from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.carbon import SLIDER_THUMB, SLIDER_THUMB_ACTIVE, color
from setuav_studio.ui.style.theme import apply_theme
from tests._common import get_qapp

WIDTH = 220
HEIGHT = 32


def _render(slider: QSlider) -> QImage:
    image = QImage(WIDTH, HEIGHT, QImage.Format.Format_ARGB32)
    image.fill(color("background"))
    painter = QPainter(image)
    slider.render(painter, QPoint(0, 0))
    painter.end()
    return image


def _close(actual: QColor, expected: QColor) -> bool:
    return all(
        abs(a - b) <= 8
        for a, b in zip(
            (actual.red(), actual.green(), actual.blue()),
            (expected.red(), expected.green(), expected.blue()),
            strict=True,
        )
    )


class CarbonSliderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = get_qapp()

    def setUp(self) -> None:
        apply_theme(self._app, carbon.DEFAULT_THEME)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setValue(50)
        self.slider.resize(WIDTH, HEIGHT)

    def _handle(self) -> tuple[int, int, int, int]:
        option = QStyleOptionSlider()
        self.slider.initStyleOption(option)
        rect = self.slider.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, self.slider
        )
        return rect.x(), rect.y(), rect.width(), rect.height()

    def test_the_handle_is_the_active_thumb_square_running_end_to_end(self) -> None:
        self.slider.setValue(0)
        x, _y, w, h = self._handle()
        self.assertEqual((x, w, h), (0, SLIDER_THUMB_ACTIVE, SLIDER_THUMB_ACTIVE))
        self.slider.setValue(100)
        x, _y, _w, _h = self._handle()
        self.assertEqual(x, WIDTH - SLIDER_THUMB_ACTIVE)

    def test_paints_the_fill_up_to_the_thumb_and_the_track_after_it(self) -> None:
        image = _render(self.slider)
        x, y, w, h = self._handle()
        centre_y = y + h // 2
        fill = image.pixelColor(SLIDER_THUMB_ACTIVE, centre_y)
        track = image.pixelColor(WIDTH - SLIDER_THUMB_ACTIVE, centre_y)
        thumb = image.pixelColor(x + w // 2, centre_y)
        self.assertTrue(_close(fill, color("layer-selected-inverse")), fill.name())
        self.assertTrue(_close(track, color("border-subtle-01")), track.name())
        self.assertTrue(_close(thumb, color("layer-selected-inverse")), thumb.name())
        # The resting thumb is 14 px: a pixel 8 px from its centre is background.
        outside = image.pixelColor(x + w // 2, centre_y - (SLIDER_THUMB // 2 + 1))
        self.assertTrue(_close(outside, color("background")), outside.name())

    def test_a_disabled_slider_draws_in_border_disabled(self) -> None:
        self.slider.setEnabled(False)
        image = _render(self.slider)
        x, y, w, h = self._handle()
        # Off the track, so only the thumb's translucent color lies on the background.
        thumb = image.pixelColor(x + w // 2, y + h // 2 - SLIDER_THUMB // 4)
        ink, ground = color("border-disabled"), color("background")
        alpha = ink.alphaF()
        expected = QColor(
            *(
                round(alpha * a + (1 - alpha) * b)
                for a, b in (
                    (ink.red(), ground.red()),
                    (ink.green(), ground.green()),
                    (ink.blue(), ground.blue()),
                )
            )
        )
        self.assertTrue(_close(thumb, expected), thumb.name())


if __name__ == "__main__":
    unittest.main()
