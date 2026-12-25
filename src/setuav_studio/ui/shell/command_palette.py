"""Command palette modal dialog for searching and executing actions."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QEvent, QPoint, QSize, Qt
from PySide6.QtGui import QIcon, QKeyEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.ui.style.carbon import CONTROL_HEIGHT, GAP, ICON_SIZE, PADDING, color
from setuav_studio.ui.style.carbon_tokens import SIZES
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.style.theme import set_text_style

if TYPE_CHECKING:
    from setuav_studio.api.api import StudioAPI
    from setuav_studio.ui.shell.actions import ActionManager
    from setuav_studio.ui.shell.window import MainWindow


@dataclass
class CommandItem:
    """A single executable command in the palette."""

    id: str
    title: str
    category: str
    shortcut: str = ""
    icon: QIcon | None = None
    callback: Callable[[], Any] | None = None
    enabled: bool = True


class _CommandItemWidget(QWidget):
    """A command row, as a Carbon menu item: 32 px tall, 16 px padding, the
    icon, "Category: Title" with the category in secondary text, and the
    shortcut in secondary text at the end. All of it in the body text."""

    def __init__(self, command: CommandItem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(CONTROL_HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(PADDING, 0, PADDING, 0)
        layout.setSpacing(GAP)

        self.icon_label = QLabel(self)
        self.icon_label.setFixedWidth(ICON_SIZE)
        if command.icon is not None and not command.icon.isNull():
            self.icon_label.setPixmap(command.icon.pixmap(ICON_SIZE, ICON_SIZE))
        layout.addWidget(self.icon_label)

        self.category_label = QLabel(f"{command.category}:" if command.category else "", self)
        set_text_style(self.category_label, color="text-secondary")
        self.category_label.setVisible(bool(command.category))
        layout.addWidget(self.category_label)

        self.title_label = QLabel(command.title, self)
        layout.addWidget(self.title_label, 1)

        self.shortcut_label = QLabel(command.shortcut, self)
        set_text_style(self.shortcut_label, color="text-secondary")
        self.shortcut_label.setVisible(bool(command.shortcut))
        layout.addWidget(self.shortcut_label)

    def sizeHint(self) -> QSize:
        # The list sizes the row from this hint, so it carries the fixed
        # height; the layout's own hint is only as tall as the text.
        return QSize(super().sizeHint().width(), CONTROL_HEIGHT)


class CommandPaletteDialog(QDialog):
    """Modern modal command search palette (Ctrl+Shift+P / F1)."""

    def __init__(self, window: MainWindow, api: StudioAPI, parent: QWidget | None = None) -> None:
        super().__init__(parent or window)
        self._window = window
        self._api = api
        self._commands: list[CommandItem] = []
        self._filtered_commands: list[CommandItem] = []

        self.setWindowFlags(
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setFixedWidth(620)
        self.setFixedHeight(380)

        self._setup_ui()
        self.installEventFilter(self)

    def _setup_ui(self) -> None:
        # A Carbon popover: a layer-01 surface (the style gives every dialog
        # one) with a subtle border, a 40 px search row and 32 px menu rows.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)

        search_box = QWidget(self)
        search_box.setFixedHeight(SIZES["md"])
        search_layout = QHBoxLayout(search_box)
        search_layout.setContentsMargins(PADDING, 0, PADDING, 0)
        search_layout.setSpacing(GAP)

        search_icon = QLabel(search_box)
        search_icon.setPixmap(get_icon("search").pixmap(ICON_SIZE, ICON_SIZE))
        search_layout.addWidget(search_icon)

        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText(self.tr("Type a command or action name…"))
        self.search_edit.setFrame(False)
        self.search_edit.textChanged.connect(self._on_search_text_changed)
        search_layout.addWidget(self.search_edit, 1)

        layout.addWidget(search_box)

        self._separator = QFrame(self)
        self._separator.setFixedHeight(1)
        layout.addWidget(self._separator)

        # List of matching commands
        self.list_widget = QListWidget(self)
        self.list_widget.setSpacing(0)
        self.list_widget.setFrameShape(QFrame.Shape.NoFrame)
        self.list_widget.itemActivated.connect(self._on_item_activated)
        layout.addWidget(self.list_widget, 1)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setPen(QPen(color("border-subtle-01"), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        line = self._separator.geometry()
        painter.fillRect(line, color("border-subtle-01"))
        painter.end()

    def eventFilter(self, watched: Any, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress:
            key_event = event if isinstance(event, QKeyEvent) else None
            if key_event:
                if key_event.key() == Qt.Key.Key_Down:
                    curr = self.list_widget.currentRow()
                    if curr < self.list_widget.count() - 1:
                        self.list_widget.setCurrentRow(curr + 1)
                    return True
                elif key_event.key() == Qt.Key.Key_Up:
                    curr = self.list_widget.currentRow()
                    if curr > 0:
                        self.list_widget.setCurrentRow(curr - 1)
                    return True
                elif key_event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    curr = self.list_widget.currentRow()
                    if 0 <= curr < len(self._filtered_commands):
                        self._execute_command(self._filtered_commands[curr])
                    return True
                elif key_event.key() == Qt.Key.Key_Escape:
                    self.reject()
                    return True
        return super().eventFilter(watched, event)

    def populate_and_show(self, action_manager: ActionManager) -> None:
        """Collect all active commands across menus and toolbars, then show."""
        self._commands = self._collect_commands(action_manager)
        self.search_edit.clear()
        self._filter_commands("")

        # Position centered near the top of the parent window
        if self._window is not None:
            parent_geom = self._window.geometry()
            x = parent_geom.x() + (parent_geom.width() - self.width()) // 2
            y = parent_geom.y() + 60
            self.move(QPoint(max(0, x), max(0, y)))

        self.show()
        self.raise_()
        self.activateWindow()
        self.search_edit.setFocus()

    def _collect_commands(self, action_manager: ActionManager) -> list[CommandItem]:
        commands: list[CommandItem] = []
        seen_titles: set[str] = set()
        self._collect_menu_commands(action_manager, commands, seen_titles)
        self._collect_toolbar_commands(commands, seen_titles)
        return commands

    def _collect_menu_commands(
        self,
        action_manager: ActionManager,
        commands: list[CommandItem],
        seen_titles: set[str],
    ) -> None:
        menu_categories = {
            "file": self.tr("File"),
            "edit": self.tr("Edit"),
            "view": self.tr("View"),
            "tools": self.tr("Tools"),
            "help": self.tr("Help"),
        }
        for cmd_id, action in action_manager.command_actions.items():
            if not action.isVisible() or not action.isEnabled():
                continue
            cat = (
                menu_categories["tools"]
                if any(k in cmd_id for k in ("plugins", "tasks", "constraints"))
                else self.tr("Command")
            )
            for prefix, cat_name in menu_categories.items():
                if cmd_id.startswith(prefix) or f".{prefix}." in cmd_id:
                    cat = cat_name
                    break

            title = action.text().replace("&", "").strip()
            shortcut = action.shortcut().toString() if action.shortcut() else ""
            if title and title not in seen_titles:
                seen_titles.add(title)
                commands.append(
                    CommandItem(
                        id=cmd_id,
                        title=title,
                        category=cat,
                        shortcut=shortcut,
                        icon=action.icon(),
                        callback=action.trigger,
                        enabled=action.isEnabled(),
                    )
                )

    def _collect_toolbar_commands(
        self,
        commands: list[CommandItem],
        seen_titles: set[str],
    ) -> None:
        for tb in self._window.toolbar_manager.toolset_bars.values():
            group_title = tb.windowTitle()
            for action in tb.actions():
                if not action.isVisible() or not action.isEnabled():
                    continue
                t = action.text().replace("&", "").strip()
                if t and t not in seen_titles:
                    seen_titles.add(t)
                    commands.append(
                        CommandItem(
                            id=f"tool.{action.objectName() or t.lower()}",
                            title=t,
                            category=group_title,
                            shortcut=action.shortcut().toString() if action.shortcut() else "",
                            icon=action.icon(),
                            callback=action.trigger,
                            enabled=action.isEnabled(),
                        )
                    )

    def _on_search_text_changed(self, text: str) -> None:
        self._filter_commands(text.strip().lower())

    def _filter_commands(self, query: str) -> None:
        self.list_widget.clear()
        if not query:
            self._filtered_commands = list(self._commands)
        else:
            scored: list[tuple[int, CommandItem]] = []
            for cmd in self._commands:
                title_lower = cmd.title.lower()
                cat_lower = cmd.category.lower()
                id_lower = cmd.id.lower()

                score = 0
                if query in title_lower:
                    score += 100 - title_lower.index(query)
                if query in cat_lower:
                    score += 50
                if query in id_lower:
                    score += 20

                if score > 0:
                    scored.append((score, cmd))

            scored.sort(key=lambda x: x[0], reverse=True)
            self._filtered_commands = [item[1] for item in scored]

        for cmd in self._filtered_commands:
            list_item = QListWidgetItem(self.list_widget)
            item_widget = _CommandItemWidget(cmd)
            list_item.setSizeHint(item_widget.sizeHint())
            self.list_widget.addItem(list_item)
            self.list_widget.setItemWidget(list_item, item_widget)

        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        row = self.list_widget.row(item)
        if 0 <= row < len(self._filtered_commands):
            self._execute_command(self._filtered_commands[row])

    def _execute_command(self, command: CommandItem) -> None:
        self.accept()
        if command.callback is not None:
            command.callback()


__all__ = ["CommandItem", "CommandPaletteDialog"]
