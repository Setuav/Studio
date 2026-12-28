"""A script's panel: its code, running it, and what it prints."""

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
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api.events import StudioEvents
from setuav_studio.project.scripts import is_registered, name_of
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.language import edit_refusal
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
# A registered script's file is written so long after the last key, or once the editor is left.
_WRITE_AFTER_MS = 400
# Qt's own limit, for a widget without one.
_ANY_HEIGHT = 16_777_215


class ScriptPanel(QWidget):
    """The code of a script over what it prints, which is there once the script is run and
    can be folded. What is typed is kept at once: in the project, which is saved with it,
    or in the script's file."""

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

        self.run_button = QPushButton(get_icon("play"), self.tr("Run"))
        self.run_button.clicked.connect(self.run)
        self.stop_button = QPushButton(get_icon("stop"), self.tr("Stop"))
        self.stop_button.setToolTip(self.tr("Stop the script; the project stays as it was"))
        self.stop_button.clicked.connect(api.stop_script)
        self.status = QLabel()
        set_text_style(self.status, color="text-secondary")
        bar = QHBoxLayout()
        bar.setContentsMargins(4, 2, 4, 2)
        bar.setSpacing(8)
        bar.addWidget(self.run_button)
        bar.addWidget(self.stop_button)
        bar.addWidget(self.status)
        bar.addStretch()

        self.editor = CodeEditor()
        self.editor.setPlainText(api.script_text(script))
        self.editor.complete_with(partial(completion.ask, script))
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(text_font(TextRole.CODE))
        self.output.setMaximumBlockCount(_OUTPUT_LINES)
        self.output_title = QToolButton()
        self.output_title.setText(self.tr("Output"))
        self.output_title.setFont(text_font(TextRole.HEADING))
        self.output_title.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.output_title.setAutoRaise(True)
        self.output_title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.output_title.clicked.connect(lambda: self.show_output(self.output.isHidden()))
        self._output_part = QWidget()
        part = QVBoxLayout(self._output_part)
        part.setContentsMargins(0, 0, 0, 0)
        part.setSpacing(0)
        part.addWidget(self.output_title)
        part.addWidget(self.output)
        # Under the output while the script waits for a line.
        self.answer = QLineEdit()
        self.answer.setFont(text_font(TextRole.CODE))
        self.answer.setPlaceholderText(self.tr("Type the answer and press Enter"))
        self.answer.returnPressed.connect(self._on_answer)
        self._asks = False
        part.addWidget(self.answer)
        self.answer.hide()
        self.output.hide()
        self._output_part.hide()
        self._splitter = splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self.editor)
        splitter.addWidget(self._output_part)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        # The heights of the code and the output when both are shown.
        self._heights = [300, 100]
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
        api.on_project_changed(self._sync_buttons)
        self._sync_buttons()

    # The code
    def _on_text_changed(self) -> None:
        if self.editor.toPlainText() == self._api.script_text(self._script):
            return
        self.editor.mark_failed(None)
        if is_registered(self._script):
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
        """Keep the code; the panel is closed."""
        if self._write_later.isActive() and self._api.has_script(self._script):
            self.keep()
        self._write_later.stop()

    def show_code(self, shown: bool) -> None:
        """Show the code over what the script prints, or that alone."""
        if shown != self.editor.isHidden():
            return
        self.editor.setVisible(shown)
        if shown:
            self._splitter.setSizes(self._heights)

    def show_output(self, shown: bool) -> None:
        """Show what the script prints under its title, or fold it."""
        if shown != self.output.isHidden():
            return
        if not shown and not self.editor.isHidden():
            self._heights = self._splitter.sizes()
        self._output_part.show()
        self.output.setVisible(shown)
        self.answer.setVisible(shown and self._asks)
        arrow = Qt.ArrowType.DownArrow if shown else Qt.ArrowType.RightArrow
        self.output_title.setArrowType(arrow)
        title_alone = self.output_title.sizeHint().height()
        self._output_part.setMaximumHeight(_ANY_HEIGHT if shown else title_alone)
        if shown:
            self._splitter.setSizes(self._heights)

    def reload(self) -> None:
        """Show the code as it is kept, if it was changed elsewhere."""
        text = self._api.script_text(self._script)
        if not self._write_later.isActive() and text != self.editor.toPlainText():
            self.editor.replace_text(text)

    # The run
    def _can_run(self) -> bool:
        return self._api.can_edit_project and self._api.running_script is None

    def _sync_buttons(self, _changed: object = None) -> None:
        self.run_button.setEnabled(self._can_run())
        self.run_button.setToolTip(
            edit_refusal(self._api) or self.tr("Run the script on the project (F5)")
        )
        self.stop_button.setEnabled(self._api.running_script == self._script)

    def run(self) -> None:
        """Run the script, once the user said so for one that came with the project."""
        if not self._can_run():
            return
        self.keep()
        if not self._api.is_known_script(self._script) and not self._confirm_unknown():
            return
        self.editor.mark_failed(None)
        self.output.clear()
        self.show_output(True)
        self.status.setText(self.tr("Running…"))
        self._started = time.monotonic()
        self._api.run_script(
            self._script, on_output=self._print, on_ask=self._on_ask, on_end=self._on_end
        )

    def _confirm_unknown(self) -> bool:
        run, cancel = MessageDialog.StandardButton.Yes, MessageDialog.StandardButton.Cancel
        answer = MessageDialog.question(
            self,
            self.tr("Run Script"),
            self.tr(
                "{name} came with the project and has not run on this computer.\n\nA script can do all you can on this computer, such as change your files. Run it if you know who wrote it."
            ).format(name=name_of(self._script)),
            run | cancel,
            cancel,
            button_labels={run: self.tr("Run")},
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

    def _on_ask(self) -> None:
        """Show where to type what the script asks for with ``input()``."""
        self._asks = True
        self.show_output(True)
        self.answer.show()
        self.status.setText(self.tr("Waiting for your answer"))
        if self.isVisible():
            self.answer.setFocus()
        else:
            self._api.show_status(
                self.tr("{name} waits for your answer").format(name=name_of(self._script)),
                "info",
                5000,
            )

    def _on_answer(self) -> None:
        line = self.answer.text()
        self._end_asking()
        self.status.setText(self.tr("Running…"))
        self._print(f"{line}\n")
        self._api.answer_script(line)

    def _end_asking(self) -> None:
        self._asks = False
        self.answer.clear()
        self.answer.hide()

    def _on_end(self, ended: Ended | None) -> None:
        self._end_asking()
        seconds = time.monotonic() - self._started
        if ended is None:
            self.status.setText(self.tr("Stopped"))
        elif ended.failure is None:
            self.status.setText(self.tr("Finished in {seconds:.1f} s").format(seconds=seconds))
            if ended.saves:
                self._save_project()
        else:
            line = ended.failure.line
            self.status.setText(
                self.tr("Failed")
                if line is None
                else self.tr("Failed at line {line}").format(line=line)
            )
            self._print(f"{ended.failure}\n")
            self.show_code(True)
            self.editor.mark_failed(line)
        if not self.isVisible():
            failed = ended is not None and ended.failure is not None
            text = f"{name_of(self._script)}: {self.status.text()}"
            self._api.show_status(text, "error" if failed else "info", 5000)


__all__ = ["ScriptPanel"]
