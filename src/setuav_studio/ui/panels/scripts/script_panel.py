"""A script's tab: its code, running it, and what it prints."""

from __future__ import annotations

import time
from collections.abc import Callable
from functools import partial
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api.events import StudioEvents
from setuav_studio.project.scripts import is_mine, name_of
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.style.carbon import TextRole, text_font
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.ui.style.theme import set_text_style
from setuav_studio.ui.widget.code_editor import CodeEditor

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.script.launch import Ended

    from .completion import ScriptCompletion

# As many lines of what a script prints are kept.
_OUTPUT_LINES = 10_000
# A file of My Scripts is written so long after the last key, or once the editor is left.
_WRITE_AFTER_MS = 400


class ScriptPanel(QWidget):
    """The code of a script over what it prints. What is typed is kept at once: in the
    project, which is saved with it, or in the script's file."""

    kept = Signal(str)

    def __init__(
        self,
        api: StudioAPI,
        script: str,
        save_project: Callable[[], object],
        completion: ScriptCompletion,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._api = api
        self._script = script
        self._save_project = save_project
        self._started = 0.0

        self.run_button = QPushButton(get_icon("play"), "Run")
        self.run_button.setToolTip("Run the script on the project (F5)")
        self.run_button.clicked.connect(self.run)
        self.stop_button = QPushButton(get_icon("stop"), "Stop")
        self.stop_button.setToolTip("Stop the script; the project stays as it was")
        self.stop_button.clicked.connect(api.stop_script)
        self.vscode_button = QPushButton(get_icon("launch"), "Open in VS Code")
        self.vscode_button.setToolTip("Edit the script in VS Code; what you save there is here too")
        self.vscode_button.clicked.connect(
            lambda: api.publish(StudioEvents.SCRIPT_VSCODE_ASKED, script)
        )
        self.status = QLabel()
        set_text_style(self.status, color="text-secondary")
        bar = QHBoxLayout()
        bar.setContentsMargins(4, 2, 4, 2)
        bar.setSpacing(8)
        bar.addWidget(self.run_button)
        bar.addWidget(self.stop_button)
        bar.addWidget(self.status)
        bar.addStretch()
        bar.addWidget(self.vscode_button)

        self.editor = CodeEditor()
        self.editor.setPlainText(api.script_text(script))
        self.editor.complete_with(partial(completion.ask, script))
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(text_font(TextRole.CODE))
        self.output.setMaximumBlockCount(_OUTPUT_LINES)
        self.output.setPlaceholderText("What the script prints is shown here.")
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self.editor)
        splitter.addWidget(self.output)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        layout.addLayout(bar)
        layout.addWidget(splitter)
        self.setFocusProxy(self.editor)

        self._write_later = QTimer(self)
        self._write_later.setSingleShot(True)
        self._write_later.setInterval(_WRITE_AFTER_MS)
        self._write_later.timeout.connect(self.keep)
        self.editor.textChanged.connect(self._on_text_changed)
        self.editor.installEventFilter(self)
        shortcut = QShortcut(QKeySequence(Qt.Key.Key_F5), self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.run)
        api.subscribe(StudioEvents.SCRIPT_RUN_CHANGED, self._sync_buttons)
        self._sync_buttons()

    # The code
    def _on_text_changed(self) -> None:
        if self.editor.toPlainText() == self._api.script_text(self._script):
            return
        self.editor.mark_failed(None)
        if is_mine(self._script):
            self._write_later.start()
        else:
            self.keep()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.FocusOut and self._write_later.isActive():
            self.keep()
        return super().eventFilter(watched, event)

    def keep(self) -> None:
        """Keep the code as it is shown."""
        self._write_later.stop()
        self._api.set_script_text(self._script, self.editor.toPlainText())
        self.kept.emit(self._script)

    def close_script(self) -> None:
        """Keep the code; the tab is closed."""
        if self._write_later.isActive() and self._script in self._api.scripts():
            self.keep()
        self._write_later.stop()

    def reload(self) -> None:
        """Show the code as it is kept, if it was changed elsewhere."""
        text = self._api.script_text(self._script)
        if not self._write_later.isActive() and text != self.editor.toPlainText():
            self.editor.replace_text(text)

    # The run
    def _sync_buttons(self, _script: object = None) -> None:
        running = self._api.running_script
        self.run_button.setEnabled(running is None)
        self.stop_button.setEnabled(running == self._script)

    def run(self) -> None:
        """Run the script, once the user said so for one that came with the project."""
        if self._api.running_script is not None:
            return
        self.keep()
        if not self._api.is_known_script(self._script) and not self._confirm_unknown():
            return
        self.editor.mark_failed(None)
        self.output.clear()
        self.status.setText("Running…")
        self._started = time.monotonic()
        self._api.run_script(self._script, on_output=self._print, on_end=self._on_end)

    def _confirm_unknown(self) -> bool:
        run, cancel = MessageDialog.StandardButton.Yes, MessageDialog.StandardButton.Cancel
        answer = MessageDialog.question(
            self,
            "Run Script",
            f"{name_of(self._script)} came with the project and has not run on this computer.\n\n"
            "A script can do all you can on this computer, such as change your files. Run it "
            "if you know who wrote it.",
            run | cancel,
            cancel,
            button_labels={run: "Run"},
        )
        return answer == run

    def _print(self, text: str) -> None:
        bar = self.output.verticalScrollBar()
        follow = bar.value() == bar.maximum()
        cursor = QTextCursor(self.output.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text)
        if follow:
            bar.setValue(bar.maximum())

    def _on_end(self, ended: Ended | None) -> None:
        seconds = time.monotonic() - self._started
        if ended is None:
            self.status.setText("Stopped")
        elif ended.failure is None:
            self.status.setText(f"Finished in {seconds:.1f} s")
            if ended.saves:
                self._save_project()
        else:
            line = ended.failure.line
            self.status.setText("Failed" if line is None else f"Failed at line {line}")
            self._print(f"{ended.failure}\n")
            self.editor.mark_failed(line)
        if not self.isVisible():
            failed = ended is not None and ended.failure is not None
            text = f"{name_of(self._script)}: {self.status.text()}"
            self._api.show_status(text, "error" if failed else "info", 5000)


__all__ = ["ScriptPanel"]
