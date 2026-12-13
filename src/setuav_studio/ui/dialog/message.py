"""Carbon-framed message and confirmation dialogs replacing native QMessageBox."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.ui.style.carbon import GAP
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.widget.button import set_button_role
from setuav_studio.ui.widget.window_frame import (
    apply_window_frame,
    set_dialog_body,
    size_prompt_dialog,
)

MessageKind = Literal["info", "warning", "error", "question"]

_ICON_FOR_KIND: dict[MessageKind, str] = {
    "info": "info",
    "warning": "warning",
    "error": "error",
    "question": "info",
}

_PRIMARY_CANDIDATES = (
    QDialogButtonBox.StandardButton.Save,
    QDialogButtonBox.StandardButton.Ok,
    QDialogButtonBox.StandardButton.Open,
    QDialogButtonBox.StandardButton.Yes,
)


class MessageDialog(QDialog):
    """Frameless Carbon modal dialog for alerts, warnings, errors, and confirmations."""

    StandardButton = QDialogButtonBox.StandardButton

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        text: str,
        *,
        kind: MessageKind = "info",
        informative_text: str = "",
        buttons: QDialogButtonBox.StandardButton = QDialogButtonBox.StandardButton.Ok,
        default_button: QDialogButtonBox.StandardButton = QDialogButtonBox.StandardButton.NoButton,
        button_labels: Mapping[QDialogButtonBox.StandardButton, str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("messageDialog")
        self.setWindowTitle(title)
        apply_window_frame(self)
        self.setModal(True)

        self._clicked_standard = QDialogButtonBox.StandardButton.Cancel

        layout = QVBoxLayout(self)
        set_dialog_body(layout)

        content_row = QHBoxLayout()
        content_row.setContentsMargins(0, 0, 0, 0)
        content_row.setSpacing(12)

        icon_name = _ICON_FOR_KIND[kind]
        self.icon_label = QLabel(self)
        self.icon_label.setPixmap(get_icon(icon_name).pixmap(20, 20))
        self.icon_label.setFixedSize(20, 20)
        content_row.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(GAP)

        self.message_label = QLabel(text, self)
        self.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.message_label.setWordWrap(True)
        self.message_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text_col.addWidget(self.message_label)

        self.informative_label: QLabel | None = None
        if informative_text:
            self.informative_label = QLabel(informative_text, self)
            self.informative_label.setTextFormat(Qt.TextFormat.PlainText)
            self.informative_label.setWordWrap(True)
            self.informative_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            text_col.addWidget(self.informative_label)

        content_row.addLayout(text_col, 1)
        layout.addLayout(content_row)
        layout.addSpacing(GAP)

        self.button_box = QDialogButtonBox(buttons, self)
        if button_labels:
            for std_btn, label in button_labels.items():
                btn = self.button_box.button(std_btn)
                if btn is not None:
                    btn.setText(label)

        primary = self._pick_primary_button(default_button)
        if primary is not None:
            set_button_role(primary, "primary")

        if default_button != QDialogButtonBox.StandardButton.NoButton:
            default_widget = self.button_box.button(default_button)
            if default_widget is not None:
                default_widget.setDefault(True)
                default_widget.setFocus()
        elif primary is not None:
            primary.setDefault(True)

        self.button_box.clicked.connect(self._on_button_clicked)
        layout.addWidget(self.button_box)
        size_prompt_dialog(self)

    def _pick_primary_button(
        self,
        default_button: QDialogButtonBox.StandardButton,
    ) -> QPushButton | None:
        if default_button in _PRIMARY_CANDIDATES:
            btn = self.button_box.button(default_button)
            if btn is not None:
                return btn
        for candidate in _PRIMARY_CANDIDATES:
            btn = self.button_box.button(candidate)
            if btn is not None:
                return btn
        return None

    def _on_button_clicked(self, button: QAbstractButton) -> None:
        std = self.button_box.standardButton(button)
        self._clicked_standard = std
        if std in (
            QDialogButtonBox.StandardButton.Cancel,
            QDialogButtonBox.StandardButton.Close,
            QDialogButtonBox.StandardButton.NoButton,
        ):
            self.reject()
        else:
            self.accept()

    @property
    def clicked_standard_button(self) -> QDialogButtonBox.StandardButton:
        """Return the standard button clicked, or Cancel if dismissed."""
        return self._clicked_standard

    def run(self) -> QDialogButtonBox.StandardButton:
        """Execute the modal dialog and return the clicked standard button."""
        self.exec()
        return self._clicked_standard

    @classmethod
    def information(
        cls, parent: QWidget | None, title: str, text: str
    ) -> QDialogButtonBox.StandardButton:
        return cls(parent, title, text, kind="info").run()

    @classmethod
    def warning(
        cls, parent: QWidget | None, title: str, text: str
    ) -> QDialogButtonBox.StandardButton:
        return cls(parent, title, text, kind="warning").run()

    @classmethod
    def critical(
        cls, parent: QWidget | None, title: str, text: str
    ) -> QDialogButtonBox.StandardButton:
        return cls(parent, title, text, kind="error").run()

    @classmethod
    def question(
        cls,
        parent: QWidget | None,
        title: str,
        text: str,
        buttons: QDialogButtonBox.StandardButton = (
            QDialogButtonBox.StandardButton.Yes | QDialogButtonBox.StandardButton.Cancel
        ),
        default_button: QDialogButtonBox.StandardButton = QDialogButtonBox.StandardButton.Cancel,
        *,
        button_labels: Mapping[QDialogButtonBox.StandardButton, str] | None = None,
    ) -> QDialogButtonBox.StandardButton:
        return cls(
            parent,
            title,
            text,
            kind="question",
            buttons=buttons,
            default_button=default_button,
            button_labels=button_labels,
        ).run()


__all__ = ["MessageDialog", "MessageKind"]
