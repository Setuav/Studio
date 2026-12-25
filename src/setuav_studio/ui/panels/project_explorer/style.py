from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication, QModelIndex, QPersistentModelIndex, QPointF, QSize, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeView,
    QWidget,
)

from setuav_studio.ui.language import shown
from setuav_studio.ui.style.theme import status_color

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

translate = QCoreApplication.translate

PROBLEM_SEVERITY_ROLE = Qt.ItemDataRole.UserRole + 40
DESCENDANT_PROBLEM_ROLE = Qt.ItemDataRole.UserRole + 41
BASE_TOOLTIP_ROLE = Qt.ItemDataRole.UserRole + 42


class ProjectExplorerDelegate(QStyledItemDelegate):
    """Delegate ensuring uniform icon slot width, alignment, and problem markers."""

    ICON_SLOT_SIZE = 16

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

    def initStyleOption(
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> None:
        super().initStyleOption(option, index)
        if option.features & QStyleOptionViewItem.ViewItemFeature.HasDecoration:
            target_size = self.ICON_SLOT_SIZE
            view = option.widget
            if isinstance(view, QAbstractItemView):
                isz = view.iconSize()
                if isz.isValid() and isz.width() > 0:
                    target_size = isz.width()
            option.decorationSize = QSize(target_size, target_size)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        severity = index.data(PROBLEM_SEVERITY_ROLE)
        if severity in ("error", "warning", "info"):
            rect = option.rect
            base = QColor(status_color(severity))
            base.setAlpha(85 if severity == "error" else 70)
            fade = QColor(base)
            fade.setAlpha(0)
            gradient = QLinearGradient(
                QPointF(rect.left(), rect.top()), QPointF(rect.right(), rect.top())
            )
            gradient.setColorAt(0.0, base)
            gradient.setColorAt(1.0, fade)
            painter.save()
            painter.fillRect(rect, gradient)
            painter.restore()
        super().paint(painter, option, index)

        desc_severity = index.data(DESCENDANT_PROBLEM_ROLE)
        view = option.widget
        if (
            desc_severity in ("error", "warning", "info")
            and isinstance(view, QTreeView)
            and not view.isExpanded(index)
        ):
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(status_color(desc_severity)))
            center = QPointF(option.rect.right() - 9.0, option.rect.center().y())
            painter.drawEllipse(center, 3.0, 3.0)
            painter.restore()


def format_component_name(component: dict[str, Any]) -> str:
    return str(component.get("name") or component.get("id") or translate("style", "Unnamed"))


def format_component_type(
    component: dict[str, Any],
    _components: list[dict[str, Any]],
    api: StudioAPI,
) -> str:
    ctype = str(component.get("type", ""))
    contribution = api.get_component_type(ctype)
    if contribution is not None and contribution.describe is not None:
        return contribution.describe(component)
    return shown(api.get_component_type_label(ctype), api._plugin_of(component))
