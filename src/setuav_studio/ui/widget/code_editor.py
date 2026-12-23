"""An editor of Python code: colors, line numbers and indentation."""

from __future__ import annotations

import builtins
import keyword
import re
from collections.abc import Callable

import shiboken6
from PySide6.QtCore import QEvent, QRect, QSize, QStringListModel, Qt
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import QCompleter, QListView, QPlainTextEdit, QTextEdit, QWidget

from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.carbon import TextRole, text_font

INDENT = 4
# What an editor asks for completions: with its text, the line, counted from 1, and the
# column of the cursor, and what takes the names found.
AskCompletions = Callable[[str, int, int, Callable[[list[str]], None]], None]

_TOKENS = re.compile(
    r"""(?P<comment>\#.*)
    | (?P<string>(?i:rb|br|rf|fr|[rbuf])?(?P<quote>'{3}|"{3}|'|"))
    | (?P<decorator>^\s*@[\w.]+)
    | (?P<defined>(?<=\bdef[ ])\w+ | (?<=\bclass[ ])\w+)
    | (?P<number>\b\d[\w.]*)
    | (?P<word>\b[^\W\d]\w*)(?P<called>\s*\()?""",
    re.VERBOSE,
)
_BUILTINS = frozenset(name for name in dir(builtins) if not name.startswith("_"))
_TRIPLE = ("'''", '"""')
_WORD_BEFORE = re.compile(r"[^\W\d]\w*$")
_KIND = QTextFormat.Property.UserProperty


class _PythonHighlighter(QSyntaxHighlighter):
    """Colors Python with Carbon's syntax tokens."""

    def highlightBlock(self, text: str) -> None:
        self.setCurrentBlockState(-1)
        start = 0
        inside = self.previousBlockState()
        if inside >= 0:
            start = self._string(text, 0, 0, _TRIPLE[inside])
        while (token := _TOKENS.search(text, start)) is not None:
            start = token.end()
            if token["quote"]:
                start = self._string(text, token.start(), token.end(), token["quote"])
            elif token["word"]:
                start = token.end("word")
                self._word(token["word"], token.start(), called=token["called"] is not None)
            else:
                kind = {"decorator": "annotation", "defined": "definition"}
                name = str(token.lastgroup)
                self._color(token.start(), token.end(), kind.get(name, name))

    def _string(self, text: str, start: int, content: int, quote: str) -> int:
        """Color the string whose content starts at ``content``; return where it ends. A
        triple quoted one goes on in the lines below."""
        end = content
        while end < len(text) and not text.startswith(quote, end):
            end += 2 if text[end] == "\\" else 1
        closed = end < len(text)
        end = min(end + len(quote), len(text)) if closed else len(text)
        if not closed and quote in _TRIPLE:
            self.setCurrentBlockState(_TRIPLE.index(quote))
        self._color(start, end, "string")
        return end

    def _word(self, word: str, start: int, *, called: bool) -> None:
        if keyword.iskeyword(word):
            kind = "keyword"
        elif word == "self":
            kind = "self"
        elif word[0].isupper():
            kind = "type-name"
        elif called or word in _BUILTINS:
            kind = "function"
        else:
            return
        self._color(start, start + len(word), kind)

    def _color(self, start: int, end: int, kind: str) -> None:
        color = QTextCharFormat()
        color.setForeground(carbon.color(f"syntax-{kind}"))
        color.setProperty(_KIND, kind)
        self.setFormat(start, end - start, color)


class _LineNumbers(QWidget):
    def __init__(self, editor: CodeEditor) -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_numbers_width(), 0)

    def paintEvent(self, event: QPaintEvent) -> None:
        self._editor.paint_line_numbers(event)


class CodeEditor(QPlainTextEdit):
    """Python code with its line numbers, one of which may be marked as failed."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._highlighter = _PythonHighlighter(self.document())
        self.setFont(text_font(TextRole.CODE))
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(INDENT * self.fontMetrics().horizontalAdvance(" "))
        self._failed_line: int | None = None
        self._ask_completions: AskCompletions | None = None
        self._names = QStringListModel(self)
        self._proposals = QListView()
        self._proposals.setFont(self.font())
        self._completer = QCompleter(self._names, self)
        self._completer.setPopup(self._proposals)
        self._completer.setWidget(self)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.activated.connect(self._complete)
        self._line_numbers = _LineNumbers(self)
        self.blockCountChanged.connect(lambda _count: self._fit_margin())
        self.updateRequest.connect(self._scroll_line_numbers)
        self.cursorPositionChanged.connect(self._mark_lines)
        self._fit_margin()
        self._mark_lines()

    def replace_text(self, text: str) -> None:
        """Show ``text``, changed elsewhere, as an edit that can be undone; the cursor
        stays at its line."""
        cursor = self.textCursor()
        line, column = cursor.blockNumber(), cursor.positionInBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(text)
        block = self.document().findBlockByNumber(min(line, self.blockCount() - 1))
        cursor.setPosition(block.position() + min(column, block.length() - 1))
        self.setTextCursor(cursor)

    def mark_failed(self, line: int | None) -> None:
        """Mark ``line``, counted from 1, as the one that failed and show it; None marks
        none."""
        self._failed_line = line
        if line is not None:
            block = self.document().findBlockByNumber(line - 1)
            if block.isValid():
                self.setTextCursor(QTextCursor(block))
                self.centerCursor()
        self._mark_lines()
        self._line_numbers.update()

    def _mark_lines(self) -> None:
        marks = [self._line_mark(self.textCursor(), carbon.color("layer-hover-01"))]
        if self._failed_line is not None:
            block = self.document().findBlockByNumber(self._failed_line - 1)
            if block.isValid():
                failed = carbon.color("support-error")
                failed.setAlpha(70)
                marks.append(self._line_mark(QTextCursor(block), failed))
        self.setExtraSelections(marks)

    @staticmethod
    def _line_mark(cursor: QTextCursor, color: QColor) -> QTextEdit.ExtraSelection:
        mark = QTextEdit.ExtraSelection()
        line = QTextCursor(cursor)
        line.clearSelection()
        mark.cursor = line  # type: ignore[attr-defined]
        shown = QTextCharFormat()
        shown.setBackground(color)
        shown.setProperty(QTextFormat.Property.FullWidthSelection, True)
        mark.format = shown  # type: ignore[attr-defined]
        return mark

    # Line numbers
    def line_numbers_width(self) -> int:
        digits = max(3, len(str(self.blockCount())))
        return 2 * carbon.PADDING + digits * self.fontMetrics().horizontalAdvance("9")

    def paint_line_numbers(self, event: QPaintEvent) -> None:
        painter = QPainter(self._line_numbers)
        painter.fillRect(event.rect(), self.palette().base())
        painter.setFont(self.font())
        current = self.textCursor().blockNumber()
        block = self.firstVisibleBlock()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        width = self._line_numbers.width() - carbon.PADDING
        while block.isValid() and top <= event.rect().bottom():
            height = self.blockBoundingRect(block).height()
            number = block.blockNumber()
            token = "text-primary" if number == current else "text-helper"
            if self._failed_line == number + 1:
                token = "support-error"
            painter.setPen(carbon.color(token))
            area = QRect(0, round(top), width, round(height))
            painter.drawText(area, Qt.AlignmentFlag.AlignRight, str(number + 1))
            top += height
            block = block.next()

    def _fit_margin(self) -> None:
        self.setViewportMargins(self.line_numbers_width(), 0, 0, 0)

    def _scroll_line_numbers(self, rect: QRect, dy: int) -> None:
        if dy:
            self._line_numbers.scroll(0, dy)
        else:
            self._line_numbers.update(0, rect.y(), self._line_numbers.width(), rect.height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        area = self.contentsRect()
        self._line_numbers.setGeometry(
            area.left(), area.top(), self.line_numbers_width(), area.height()
        )

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._highlighter.rehighlight()
            self._mark_lines()

    # Completion
    def complete_with(self, ask: AskCompletions) -> None:
        """Propose the names ``ask`` finds, after a point, within a name and at
        Ctrl+Space."""
        self._ask_completions = ask

    def _word(self) -> str:
        """The name before the cursor, as far as it is written."""
        cursor = self.textCursor()
        found = _WORD_BEFORE.search(cursor.block().text()[: cursor.positionInBlock()])
        return found[0] if found else ""

    def _kind_before_cursor(self) -> str:
        """What the character before the cursor is part of, as its color says."""
        cursor = self.textCursor()
        layout, at = cursor.block().layout(), cursor.positionInBlock() - 1
        for part in layout.formats() if layout is not None else ():
            if part.start <= at < part.start + part.length:  # type: ignore[attr-defined]
                return str(part.format.property(_KIND) or "")  # type: ignore[attr-defined]
        return ""

    def _propose(self) -> None:
        """Ask how the code before the cursor goes on, and show it."""
        if self._ask_completions is None:
            return
        cursor = self.textCursor()
        start = cursor.position() - len(self._word())

        def show(names: list[str]) -> None:
            if not shiboken6.isValid(self) or not self.hasFocus():
                return
            word = self._word()
            if self.textCursor().position() - len(word) != start:
                return  # The cursor has moved on.
            names = [name for name in names if word.startswith("_") or not name.startswith("_")]
            self._names.setStringList(names)
            self._show_proposals()

        self._ask_completions(
            self.toPlainText(), cursor.blockNumber() + 1, cursor.positionInBlock(), show
        )

    def _show_proposals(self) -> None:
        """Show the names that go on from what is written, unless that is the only one."""
        completer, popup, word = self._completer, self._proposals, self._word()
        completer.setCompletionPrefix(word)
        count = completer.completionCount()
        if count == 0 or (count == 1 and completer.currentCompletion() == word):
            popup.hide()
            return
        popup.setCurrentIndex(completer.completionModel().index(0, 0))
        place = self.cursorRect()
        place.translate(self.viewportMargins().left(), 0)
        bar = popup.verticalScrollBar().sizeHint().width()
        place.setWidth(popup.sizeHintForColumn(0) + bar + 2 * carbon.PADDING)
        completer.complete(place)

    def _complete(self, name: str) -> None:
        cursor = self.textCursor()
        back, keep = QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor
        cursor.movePosition(back, keep, len(self._word()))
        cursor.insertText(name)
        self.setTextCursor(cursor)

    def _follow_typing(self, typed: str) -> None:
        """Propose after a point and at the start of a name, and narrow what is shown."""
        shown = self._proposals.isVisible()
        if typed == "." or (typed.isidentifier() and not (shown and len(self._word()) > 1)):
            if self._kind_before_cursor() not in ("comment", "string", "number"):
                self._propose()
        elif shown and self._word():
            self._show_proposals()
        else:
            self._proposals.hide()

    # Keys
    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        proposed = self._proposals.isVisible()
        if proposed and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
            event.ignore()  # The list takes it, and gives the name chosen.
        elif key == Qt.Key.Key_Space and event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            self._propose()
        elif key == Qt.Key.Key_Slash and event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            self._toggle_comment()
        elif key == Qt.Key.Key_Backtab:
            self._edit_lines(lambda text: text[min(INDENT, len(text) - len(text.lstrip(" "))) :])
        elif key == Qt.Key.Key_Tab and self.textCursor().hasSelection():
            self._edit_lines(lambda text: " " * INDENT + text if text else text)
        elif key == Qt.Key.Key_Tab:
            column = self.textCursor().positionInBlock()
            self.insertPlainText(" " * (INDENT - column % INDENT))
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers():
            self._break_line()
        elif key == Qt.Key.Key_Backspace and not event.modifiers() and self._is_in_indent():
            cursor = self.textCursor()
            back = (cursor.positionInBlock() - 1) % INDENT + 1
            move, keep = QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor
            cursor.movePosition(move, keep, back)
            cursor.removeSelectedText()
        else:
            super().keyPressEvent(event)
            if event.text():
                self._follow_typing(event.text())

    def _is_in_indent(self) -> bool:
        cursor = self.textCursor()
        before = cursor.block().text()[: cursor.positionInBlock()]
        return not cursor.hasSelection() and bool(before) and not before.strip(" ")

    def _break_line(self) -> None:
        """Start a line as far in as this one, and further after a colon."""
        cursor = self.textCursor()
        before = cursor.block().text()[: cursor.positionInBlock()]
        indent = len(before) - len(before.lstrip(" "))
        if before.rstrip().endswith(":"):
            indent += INDENT
        cursor.insertText("\n" + " " * indent)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def _toggle_comment(self) -> None:
        texts = [text for text in self._selected_lines() if text.strip()]
        if texts and all(text.lstrip().startswith("#") for text in texts):
            self._edit_lines(lambda text: re.sub(r"^(\s*)# ?", r"\1", text))
            return
        column = min((len(text) - len(text.lstrip()) for text in texts), default=0)
        self._edit_lines(lambda text: f"{text[:column]}# {text[column:]}" if text.strip() else text)

    def _line_range(self) -> tuple[int, int]:
        """The first and the last line of the selection."""
        cursor, document = self.textCursor(), self.document()
        first = document.findBlock(cursor.selectionStart()).blockNumber()
        end = document.findBlock(cursor.selectionEnd())
        last = end.blockNumber()
        # A selection that ends at the start of a line leaves that one out.
        if last > first and end.position() == cursor.selectionEnd():
            last -= 1
        return first, last

    def _selected_lines(self) -> list[str]:
        first, last = self._line_range()
        return [
            self.document().findBlockByNumber(number).text() for number in range(first, last + 1)
        ]

    def _edit_lines(self, change: Callable[[str], str]) -> None:
        """Put each selected line through ``change``, as one step of undo."""
        first, last = self._line_range()
        cursor = self.textCursor()
        cursor.beginEditBlock()
        for number in range(first, last + 1):
            block = self.document().findBlockByNumber(number)
            text = block.text()
            changed = change(text)
            if changed == text:
                continue
            # Only the start changes, so the cursor keeps its place in the text.
            shared = len(_common_end(text, changed))
            cursor.setPosition(block.position())
            keep = QTextCursor.MoveMode.KeepAnchor
            cursor.setPosition(block.position() + len(text) - shared, keep)
            cursor.insertText(changed[: len(changed) - shared])
        cursor.endEditBlock()


def _common_end(first: str, second: str) -> str:
    """The longest end ``first`` and ``second`` have in common."""
    length = 0
    while length < min(len(first), len(second)) and first[-1 - length] == second[-1 - length]:
        length += 1
    return first[len(first) - length :]


__all__ = ["CodeEditor"]
