from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QSize
from PySide6.QtWidgets import (
    QAbstractItemView,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI


class ProjectExplorerDelegate(QStyledItemDelegate):
    """Delegate ensuring uniform icon slot width and consistent text alignment across all tree nodes."""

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


def format_component_name(component: dict[str, Any]) -> str:
    return str(component.get("name") or component.get("id") or "Unnamed")


def format_component_type(
    component: dict[str, Any],
    _components: list[dict[str, Any]],
    api: StudioAPI,
) -> str:
    ctype = str(component.get("type", ""))
    contribution = api.get_component_type(ctype)
    if contribution is not None and contribution.describe is not None:
        return contribution.describe(component)
    return api.get_component_type_label(ctype)
