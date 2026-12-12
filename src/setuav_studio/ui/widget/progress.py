"""Carbon's progress bar: a label, a flat track with the done part filled in
``interactive``, and helper text below.

The bar is indeterminate while its range is empty (``setRange(0, 0)``, as
with ``QProgressBar``): a segment then slides along the track. The inline
type puts the label on the track's row and drops the helper text, for tight
places such as the status bar and table cells; it writes the percentage
after the track, in a space as wide as "100%", so the track keeps its length
as the value changes.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEasingCurve, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from setuav_studio.ui.style.carbon import GAP, LABEL_POINT_SIZE, _on_layer, color
from setuav_studio.ui.style.theme import set_text_style

# Carbon's track heights: "big" is 8 px, "small" 4 px.
TRACK_HEIGHTS = {"big": 8, "small": 4}
INDETERMINATE_MS = 1400
# The sliding segment's share of the track while indeterminate.
INDETERMINATE_SPAN = 0.25
# The inline type's track keeps at least Carbon's minimum width (3 rem).
MINIMUM_TRACK_WIDTH = 48


class _Track(QWidget):
    """The track and its fill."""

    def __init__(self, bar: ProgressBar, height: int) -> None:
        super().__init__(bar)
        self._bar = bar
        self.setFixedHeight(height)
        self.setMinimumWidth(MINIMUM_TRACK_WIDTH)

    def sizeHint(self) -> QSize:
        return QSize(MINIMUM_TRACK_WIDTH, self.height())

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        rect = QRectF(self.rect())
        # The track is the layer above the surface it lies on.
        painter.fillRect(rect, color("layer-02" if _on_layer(self) else "layer-01"))
        fill = color("interactive")
        if self._bar.is_indeterminate():
            phase = self._bar.animation_phase()
            span = rect.width() * INDETERMINATE_SPAN
            left = rect.left() - span + phase * (rect.width() + span)
            segment = QRectF(left, rect.top(), span, rect.height()).intersected(rect)
            painter.fillRect(segment, fill)
        else:
            painter.fillRect(
                QRectF(rect.left(), rect.top(), rect.width() * self._bar.fraction(), rect.height()),
                fill,
            )
        painter.end()


class ProgressBar(QWidget):
    """A Carbon progress bar; see the module docstring."""

    def __init__(
        self,
        label: str = "",
        helper_text: str = "",
        *,
        inline: bool = False,
        size: str = "big",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._minimum = 0
        self._maximum = 100
        self._value = 0
        self._inline = inline

        self._label = QLabel(label, self)
        self._helper = QLabel(helper_text, self)
        set_text_style(self._helper, color="text-secondary", point_size=LABEL_POINT_SIZE)
        self._track = _Track(self, TRACK_HEIGHTS[size])
        self._percent = QLabel(self)
        self._percent.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._percent.setFixedWidth(self._percent.fontMetrics().horizontalAdvance("100%"))
        self._percent.hide()

        layout: QBoxLayout
        if inline:
            layout = QHBoxLayout(self)
            layout.setSpacing(GAP)
            layout.addWidget(self._label)
            layout.addWidget(self._track, 1, Qt.AlignmentFlag.AlignVCenter)
            layout.addWidget(self._percent)
            self._helper.hide()
        else:
            layout = QVBoxLayout(self)
            layout.setSpacing(GAP)
            layout.addWidget(self._label)
            layout.addWidget(self._track)
            layout.addWidget(self._helper)
        layout.setContentsMargins(0, 0, 0, 0)
        self._label.setVisible(bool(label))
        self._helper.setVisible(not inline and bool(helper_text))

        self._animation = QVariantAnimation(self)
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.setDuration(INDETERMINATE_MS)
        self._animation.setLoopCount(-1)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._animation.valueChanged.connect(self._track.update)
        self._sync_percent()

    # Values -----------------------------------------------------------------

    def setRange(self, minimum: int, maximum: int) -> None:
        self._minimum, self._maximum = minimum, max(minimum, maximum)
        self._value = min(max(self._value, self._minimum), self._maximum)
        self._sync_animation()
        self._sync_percent()
        self._track.update()

    def setValue(self, value: int) -> None:
        self._value = min(max(value, self._minimum), self._maximum)
        self._sync_percent()
        self._track.update()

    def percent_text(self) -> str:
        """The percentage the inline type shows, e.g. "33%"; "" while indeterminate."""
        return "" if self.is_indeterminate() else f"{round(100 * self.fraction())}%"

    def _sync_percent(self) -> None:
        text = self.percent_text()
        self._percent.setText(text)
        self._percent.setVisible(self._inline and bool(text))

    def minimum(self) -> int:
        return self._minimum

    def maximum(self) -> int:
        return self._maximum

    def value(self) -> int:
        return self._value

    def is_indeterminate(self) -> bool:
        return self._maximum == self._minimum

    def fraction(self) -> float:
        """How much is done, from 0 to 1; 0 while indeterminate."""
        if self.is_indeterminate():
            return 0.0
        return (self._value - self._minimum) / (self._maximum - self._minimum)

    def animation_phase(self) -> float:
        current: Any = self._animation.currentValue()
        return float(current) if current is not None else 0.0

    # Text -------------------------------------------------------------------

    def setLabel(self, text: str) -> None:
        self._label.setText(text)
        self._label.setVisible(bool(text))

    def label(self) -> str:
        return self._label.text()

    def setHelperText(self, text: str) -> None:
        self._helper.setText(text)
        self._helper.setVisible(not self._inline and bool(text))

    def helperText(self) -> str:
        return self._helper.text()

    # Animation --------------------------------------------------------------

    def _sync_animation(self) -> None:
        running = self._animation.state() == QVariantAnimation.State.Running
        wanted = self.is_indeterminate() and self.isVisible()
        if wanted and not running:
            self._animation.start()
        elif not wanted and running:
            self._animation.stop()

    def is_animating(self) -> bool:
        return self._animation.state() == QVariantAnimation.State.Running

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        self._sync_animation()

    def hideEvent(self, event: Any) -> None:
        super().hideEvent(event)
        self._sync_animation()


__all__ = ["INDETERMINATE_MS", "TRACK_HEIGHTS", "ProgressBar"]
