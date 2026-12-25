"""A searchable Carbon-style airfoil database picker popover."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import (
    QEvent,
    QItemSelectionModel,
    QModelIndex,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QSortFilterProxyModel,
    QStringListModel,
    Qt,
)
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.ui.style.carbon import GAP, PADDING, TextRole, color
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.style.theme import set_text_style
from setuav_studio.ui.widget.button import set_button_role

from ....engine.airfoil import (
    database_airfoil_names,
    resolve_airfoil_input,
    sample_airfoil_points,
)

_POPUP_WIDTH = 320
_LIST_MIN_HEIGHT = 210
_PREVIEW_HEIGHT = 64


def _airfoil_metrics(points: tuple[tuple[float, float], ...]) -> tuple[float, float]:
    """Return approximate (max_thickness, max_camber) in fraction of chord."""
    if len(points) < 4:
        return 0.0, 0.0
    le_idx = min(range(len(points)), key=lambda i: points[i][0])
    upper = sorted(points[: le_idx + 1], key=lambda p: p[0])
    lower = sorted(points[le_idx:], key=lambda p: p[0])
    if len(upper) < 2 or len(lower) < 2:
        return 0.0, 0.0

    def _interp(surface: list[tuple[float, float]], x: float) -> float:
        for i in range(len(surface) - 1):
            x0, z0 = surface[i]
            x1, z1 = surface[i + 1]
            if x0 <= x <= x1:
                dx = x1 - x0
                if dx <= 1e-9:
                    return 0.5 * (z0 + z1)
                t = (x - x0) / dx
                return z0 + t * (z1 - z0)
        return surface[-1][1]

    max_thickness = 0.0
    max_camber = 0.0
    for step in range(1, 20):
        x = step / 20.0
        zu = _interp(upper, x)
        zl = _interp(lower, x)
        max_thickness = max(max_thickness, zu - zl)
        max_camber = max(max_camber, abs(0.5 * (zu + zl)))
    return max_thickness, max_camber


class AirfoilPreviewWidget(QWidget):
    """Compact 2D silhouette preview of the highlighted airfoil."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(_PREVIEW_HEIGHT)
        self._points: tuple[tuple[float, float], ...] = ()

    def set_points(self, points: tuple[tuple[float, float], ...]) -> None:
        self._points = points
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect()
        painter.fillRect(rect, color("layer-02"))
        painter.setPen(QPen(color("border-subtle-01"), 1))
        painter.drawRect(rect.adjusted(0, 0, -1, -1))

        if len(self._points) < 3:
            painter.setPen(color("text-helper"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.tr("No preview"))
            painter.end()
            return

        pad_x = 14.0
        pad_y = 8.0
        avail_w = max(rect.width() - 2.0 * pad_x, 1.0)
        avail_h = max(rect.height() - 2.0 * pad_y, 1.0)

        xs = [p[0] for p in self._points]
        zs = [p[1] for p in self._points]
        min_x, max_x = min(xs), max(xs)
        min_z, max_z = min(zs), max(zs)
        span_x = max(max_x - min_x, 1e-6)
        span_z = max(max_z - min_z, 0.16)

        scale = min(avail_w / span_x, avail_h / span_z)
        mid_x = 0.5 * (min_x + max_x)
        mid_z = 0.5 * (min_z + max_z)
        cx = rect.width() * 0.5
        cy = rect.height() * 0.5

        def _to_screen(x: float, z: float) -> QPointF:
            return QPointF(cx + (x - mid_x) * scale, cy - (z - mid_z) * scale)

        # Subtle chord reference line (x = 0..1, z = 0).
        chord_pen = QPen(color("border-subtle-01"), 1, Qt.PenStyle.DashLine)
        painter.setPen(chord_pen)
        painter.drawLine(_to_screen(0.0, 0.0), _to_screen(1.0, 0.0))

        path = QPainterPath()
        first = _to_screen(*self._points[0])
        path.moveTo(first)
        for x, z in self._points[1:]:
            path.lineTo(_to_screen(x, z))
        path.closeSubpath()

        accent = QColor(color("interactive"))
        fill = QColor(accent)
        fill.setAlpha(45)
        painter.fillPath(path, fill)
        painter.setPen(QPen(accent, 1.5))
        painter.drawPath(path)
        painter.end()


class AirfoilPopup(QDialog):
    """Browse, filter, preview, and pick an airfoil from the bundled database."""

    def __init__(
        self,
        current_label: str = "",
        title: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("airfoilPopup")
        title = title or self.tr("Select Airfoil")
        self.setAccessibleName(title)
        self.setMinimumWidth(_POPUP_WIDTH)
        self._chosen: str | dict[str, Any] | None = None
        self._preview_cache: dict[str, tuple[tuple[tuple[float, float], ...], float, float]] = {}

        all_names = list(database_airfoil_names())
        self._total_count = len(all_names)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(PADDING, PADDING, PADDING, PADDING)
        layout.setSpacing(GAP)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(GAP)
        heading = QLabel(title, self)
        set_text_style(heading, role=TextRole.HEADING)
        header.addWidget(heading, 1)
        self.count_label = QLabel(self)
        set_text_style(self.count_label, role=TextRole.LABEL, color="text-helper")
        header.addWidget(self.count_label)
        layout.addLayout(header)

        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText(self.tr("Filter airfoils (e.g. sd7037, clarky, 2412)…"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.addAction(
            get_icon("search"),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self.search_edit.installEventFilter(self)
        layout.addWidget(self.search_edit)

        self._source_model = QStringListModel(all_names, self)
        self._proxy_model = QSortFilterProxyModel(self)
        self._proxy_model.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._proxy_model.setSourceModel(self._source_model)

        self.list_view = QListView(self)
        self.list_view.setModel(self._proxy_model)
        self.list_view.setUniformItemSizes(True)
        self.list_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list_view.setMinimumHeight(_LIST_MIN_HEIGHT)
        self.list_view.doubleClicked.connect(self._confirm_index)
        layout.addWidget(self.list_view, 1)

        self.preview = AirfoilPreviewWidget(self)
        layout.addWidget(self.preview)

        self.preview_info = QLabel(self)
        set_text_style(self.preview_info, role=TextRole.LABEL, color="text-helper")
        layout.addWidget(self.preview_info)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(GAP)
        footer.addStretch(1)
        self.cancel_button = QPushButton(self.tr("Cancel"), self)
        self.cancel_button.setFlat(True)
        self.cancel_button.clicked.connect(self.reject)
        footer.addWidget(self.cancel_button)

        self.select_button = QPushButton(self.tr("Select"), self)
        set_button_role(self.select_button, "primary")
        self.select_button.clicked.connect(self._confirm_current)
        footer.addWidget(self.select_button)
        layout.addLayout(footer)

        self.search_edit.textChanged.connect(self._on_filter_changed)
        selection_model = self.list_view.selectionModel()
        if selection_model is not None:
            selection_model.currentChanged.connect(self._on_current_changed)

        self._update_count_label()
        self._select_initial(current_label)
        self.search_edit.setFocus()

    def chosen(self) -> str | dict[str, Any] | None:
        """The resolved airfoil spec picked, or None if cancelled."""
        return self._chosen

    def _select_initial(self, current_label: str) -> None:
        target = current_label.strip().lower()
        row = 0
        if target:
            for idx in range(self._proxy_model.rowCount()):
                name = str(self._proxy_model.index(idx, 0).data() or "")
                if name.lower() == target:
                    row = idx
                    break
        if self._proxy_model.rowCount() > 0:
            index = self._proxy_model.index(row, 0)
            self._select_proxy_index(index)
            self.list_view.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)
        else:
            self._update_preview_for_name(current_label)

    def _select_proxy_index(self, index: QModelIndex) -> None:
        selection_model = self.list_view.selectionModel()
        if selection_model is None or not index.isValid():
            return
        selection_model.setCurrentIndex(
            index,
            QItemSelectionModel.SelectionFlag.ClearAndSelect,
        )
        self.list_view.scrollTo(index)

    def _on_filter_changed(self, text: str) -> None:
        self._proxy_model.setFilterFixedString(text.strip())
        self._update_count_label()
        if self._proxy_model.rowCount() > 0:
            self._select_proxy_index(self._proxy_model.index(0, 0))
            self._update_preview_for_name(str(self._proxy_model.index(0, 0).data() or ""))
        else:
            self._update_preview_for_name(text.strip())

    def _update_count_label(self) -> None:
        shown = self._proxy_model.rowCount()
        if shown == self._total_count:
            self.count_label.setText(self.tr("{count:,} airfoils").format(count=self._total_count))
        else:
            self.count_label.setText(f"{shown:,} / {self._total_count:,}")

    def _on_current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if current.isValid():
            self._update_preview_for_name(str(current.data() or ""))

    def _update_preview_for_name(self, name: str) -> None:
        cleaned = name.strip()
        if not cleaned:
            self.preview.set_points(())
            self.preview_info.setText("")
            self.select_button.setEnabled(False)
            return

        cached = self._preview_cache.get(cleaned.lower())
        if cached is None:
            try:
                spec = resolve_airfoil_input(cleaned)
                points = sample_airfoil_points(spec)
            except (OSError, ValueError):
                self.preview.set_points(())
                self.preview_info.setText(self.tr("No matching airfoil"))
                self.select_button.setEnabled(False)
                return
            max_t, max_c = _airfoil_metrics(points)
            cached = (points, max_t, max_c)
            self._preview_cache[cleaned.lower()] = cached

        points, max_t, max_c = cached
        self.preview.set_points(points)
        self.preview_info.setText(
            self.tr("{airfoil}  ·  t/c {thickness:.1f}%  ·  camber {camber:.1f}%").format(
                airfoil=cleaned, thickness=max_t * 100.0, camber=max_c * 100.0
            )
        )
        self.select_button.setEnabled(True)

    def _active_candidate_text(self) -> str:
        index = self.list_view.currentIndex()
        if index.isValid():
            return str(index.data() or "").strip()
        return self.search_edit.text().strip()

    def _confirm_index(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        self._choose_name(str(index.data() or ""))

    def _confirm_current(self) -> None:
        self._choose_name(self._active_candidate_text())

    def _choose_name(self, name: str) -> None:
        cleaned = name.strip()
        if not cleaned:
            return
        try:
            spec = resolve_airfoil_input(cleaned)
        except (OSError, ValueError):
            return
        self._chosen = spec
        self.accept()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.search_edit and event.type() == QEvent.Type.KeyPress:
            assert isinstance(event, QKeyEvent)
            key = event.key()
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._confirm_current()
                return True
            if key in (
                Qt.Key.Key_Down,
                Qt.Key.Key_Up,
                Qt.Key.Key_PageDown,
                Qt.Key.Key_PageUp,
            ):
                count = self._proxy_model.rowCount()
                if count > 0:
                    current = self.list_view.currentIndex().row()
                    step = 1 if key == Qt.Key.Key_Down else -1
                    if key == Qt.Key.Key_PageDown:
                        step = 8
                    elif key == Qt.Key.Key_PageUp:
                        step = -8
                    next_row = max(0, min(count - 1, current + step))
                    self._select_proxy_index(self._proxy_model.index(next_row, 0))
                return True
        return super().eventFilter(watched, event)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setPen(QPen(color("border-subtle-01"), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()

    def open_at(self, anchor: QWidget | QPoint) -> str | dict[str, Any] | None:
        """Show under ``anchor``, clamped to its screen, and return the chosen spec or None."""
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
            if rect.left() < area.left():
                rect.moveLeft(area.left())
            if rect.bottom() > area.bottom():
                rect.moveBottom(
                    position.y() - (anchor.height() if isinstance(anchor, QWidget) else 0)
                )
            if rect.top() < area.top():
                rect.moveTop(area.top())
            position = rect.topLeft()
        self.move(position)
        self.exec()
        return self._chosen


def pick_airfoil(
    current_label: str,
    anchor: QWidget | QPoint,
    title: str = "",
    parent: QWidget | None = None,
) -> str | dict[str, Any] | None:
    """Open an :class:`AirfoilPopup` under ``anchor`` and return the chosen spec or None."""
    owner = parent if parent is not None else anchor if isinstance(anchor, QWidget) else None
    popup = AirfoilPopup(current_label, title, owner)
    try:
        return popup.open_at(anchor)
    finally:
        popup.deleteLater()


__all__ = ["AirfoilPopup", "AirfoilPreviewWidget", "pick_airfoil"]
