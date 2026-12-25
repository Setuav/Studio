"""Shared property-table helpers for editors, docks and dialogs.

`PropertyTableMixin` provides shared "Property / Value" table building blocks
for component editors, docks and results panels. Subclasses tune behaviour
via class attributes instead of reimplementing table plumbing:

    table_headers                 column labels for _property_table
    table_edit_triggers           edit triggers enabled on the table
    table_value_placeholder       initial text for value cells
    table_value_editable_default  editable flag used when _set_property_value
                                  is called without an explicit editable
    table_combo_cls               widget class used for combo cells
    table_max_visible_rows        height cap for _fit_table_height (None = all)
    table_scroll_policy_off       disable horizontal/vertical scroll bars
    table_property_text_spinbox   _property_text also reads QDoubleSpinBox cells
"""

from __future__ import annotations

import math
import re
import weakref
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Any, ClassVar, Protocol

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QObject,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QKeyEvent,
    QPalette,
    QResizeEvent,
    QStandardItem,
    QStandardItemModel,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionFrame,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from setuav_studio.ui.language import QT_TRANSLATE_NOOP, edit_refusal, named, shown
from setuav_studio.ui.style.carbon import TextRole, color, text_font
from setuav_studio.ui.style.theme import (
    set_text_style,
    table_header_height,
    table_row_height,
    unit_suffix_style,
)
from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input
from setuav_studio.utilities.listeners import dispatch_listeners

if TYPE_CHECKING:
    from setuav_studio.api import ParameterField

translate = QCoreApplication.translate

# Receives a bound field's key, its new value and the formula it came from.
ParameterChanged = Callable[[str, Any, "str | None"], None]

# What a line edit keeps free around its text, and for its cursor.
_TEXT_MARGINS = 5


class ContentFitTableWidget(QTableWidget):
    """Keep columns content-sized, then share any spare viewport width."""

    def __init__(self, rows: int, columns: int, parent=None) -> None:
        super().__init__(rows, columns, parent)
        self._column_fit_pending = False
        self._fitting_columns = False

    def schedule_column_fit(self) -> None:
        if self._column_fit_pending:
            return
        self._column_fit_pending = True
        QTimer.singleShot(0, self._fit_columns_to_viewport)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.schedule_column_fit()

    def _fit_columns_to_viewport(self) -> None:
        self._column_fit_pending = False
        if self._fitting_columns or self.columnCount() == 0:
            return

        self._fitting_columns = True
        try:
            # Reset expanded columns to their real header/data requirements.
            self.resizeColumnsToContents()
            visible_columns = [
                column for column in range(self.columnCount()) if not self.isColumnHidden(column)
            ]
            if not visible_columns:
                return

            natural_widths = {column: self.columnWidth(column) for column in visible_columns}
            spare_width = self.viewport().width() - sum(natural_widths.values())
            if spare_width <= 0:
                return

            share, remainder = divmod(spare_width, len(visible_columns))
            for index, column in enumerate(visible_columns):
                self.setColumnWidth(
                    column,
                    natural_widths[column] + share + (1 if index < remainder else 0),
                )
        finally:
            self._fitting_columns = False


class ExpressionAssistantEditor(Protocol):
    """A focused formula-capable editor that can open the equation assistant."""

    def open_assistant(self) -> None: ...


class ExpressionFocusTracker:
    """Tracks the currently active/focused formula-capable editor across the studio."""

    _active_editor: ExpressionAssistantEditor | None = None
    _listeners: ClassVar[list[Callable[[], None]]] = []

    @classmethod
    def set_active_editor(cls, editor: ExpressionAssistantEditor | None) -> None:
        if cls._active_editor is not editor:
            cls._active_editor = editor
            dispatch_listeners(cls._listeners)

    @classmethod
    def get_active_editor(cls) -> ExpressionAssistantEditor | None:
        return cls._active_editor

    @classmethod
    def has_active_editor(cls) -> bool:
        return cls._active_editor is not None

    @classmethod
    def add_listener(cls, cb: Callable[[], None]) -> None:
        if cb not in cls._listeners:
            cls._listeners.append(cb)

    @classmethod
    def remove_listener(cls, cb: Callable[[], None]) -> None:
        if cb in cls._listeners:
            cls._listeners.remove(cb)


class FocusAwareLineEdit(QLineEdit):
    """QLineEdit that emits focus signals and provides token-aware formula autocompletion."""

    focused_in = Signal()
    focused_out = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        api: Any | None = None,
        enable_autocomplete: bool = True,
    ) -> None:
        super().__init__(parent)
        self._api = api
        self._enable_autocomplete = enable_autocomplete
        self._completer: Any | None = None
        self.installEventFilter(self)
        self.textChanged.connect(self._on_text_changed)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.focused_in.emit()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if self._completer is not None:
            popup = self._completer.popup()
            if popup is not None and popup.isVisible():
                return
        self.focused_out.emit()

    def _handle_tab_key(self, popup: QAbstractItemView | None, completer: Any | None) -> bool:
        if popup is None or not popup.isVisible() or completer is None:
            return False
        current_idx = popup.currentIndex()
        if not current_idx.isValid() and popup.model() is not None and popup.model().rowCount() > 0:
            current_idx = popup.model().index(0, 0)

        completion = ""
        if current_idx.isValid():
            val = current_idx.data(Qt.ItemDataRole.UserRole)
            if not val:
                val = current_idx.data(Qt.ItemDataRole.DisplayRole)
                if val:
                    val = str(val).split()[0]
            if val:
                completion = str(val)
        if not completion:
            completion = str(completer.currentCompletion() or "")
        if completion:
            self._insert_completion(completion)
        self.setCursorPosition(len(self.text()))
        popup.hide()
        return True

    def _handle_navigation_key(self, popup: QAbstractItemView | None, event: QKeyEvent) -> bool:
        if popup is not None and popup.isVisible():
            popup.keyPressEvent(event)
            event.accept()
            return True
        return False

    def _trigger_manual_completion(self) -> None:
        if not self._enable_autocomplete:
            return
        self._ensure_completer()
        if self._completer is not None:
            token, _, _ = self._get_current_token()
            self._completer.setCompletionPrefix(token)
            cr = self.cursorRect()
            pop = self._completer.popup()
            if pop is not None:
                col_w = pop.sizeHintForColumn(0)
                sb_w = pop.verticalScrollBar().sizeHint().width()
                cr.setWidth(max(col_w + sb_w + 30, 240))
            self._completer.complete(cr)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        completer = self._completer
        popup = completer.popup() if completer is not None else None
        popup_visible = popup is not None and popup.isVisible()

        if event.type() == QEvent.Type.ShortcutOverride and isinstance(event, QKeyEvent):
            key = event.key()
            if popup_visible and key in (
                Qt.Key.Key_Tab,
                Qt.Key.Key_Backtab,
                Qt.Key.Key_Down,
                Qt.Key.Key_Up,
                Qt.Key.Key_PageDown,
                Qt.Key.Key_PageUp,
            ):
                event.accept()
                return True

        if event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            key = event.key()

            if (
                watched is self
                and popup_visible
                and key
                in (
                    Qt.Key.Key_Down,
                    Qt.Key.Key_Up,
                    Qt.Key.Key_PageDown,
                    Qt.Key.Key_PageUp,
                )
            ):
                return self._handle_navigation_key(popup, event)

            if key == Qt.Key.Key_Tab:
                if self._handle_tab_key(popup, completer):
                    event.accept()
                    return True

            elif key == Qt.Key.Key_Escape:
                if popup_visible and popup is not None:
                    popup.hide()
                    event.accept()
                    return True

            elif (
                key == Qt.Key.Key_Space and event.modifiers() == Qt.KeyboardModifier.ControlModifier
            ):
                self._trigger_manual_completion()
                event.accept()
                return True

            elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if popup_visible and popup is not None:
                    current_idx = popup.currentIndex()
                    if current_idx.isValid():
                        val = current_idx.data(Qt.ItemDataRole.UserRole)
                        if val:
                            self._insert_completion(str(val))
                    popup.hide()
                self._finish_and_exit_editing()
                event.accept()
                return True

        return super().eventFilter(watched, event)

    def _finish_and_exit_editing(self) -> None:
        if self._completer is not None:
            popup = self._completer.popup()
            if popup is not None and popup.isVisible():
                popup.hide()

        p: QWidget | None = self.parentWidget()
        is_delegate_editor = False
        view: QAbstractItemView | None = None
        if p is not None:
            if isinstance(p, QAbstractItemView):
                view = p
                is_delegate_editor = True
            else:
                grandparent = p.parentWidget()
                if (
                    grandparent is not None
                    and isinstance(grandparent, QAbstractItemView)
                    and not isinstance(p, ExpressionPropertyCell)
                ):
                    view = grandparent
                    is_delegate_editor = True

        if is_delegate_editor and view is not None:
            view.commitData(self)
            view.closeEditor(self, QStyledItemDelegate.EndEditHint.SubmitModelCache)
            view.setFocus()
        else:
            self.returnPressed.emit()
            self.editingFinished.emit()
            self.clearFocus()

    def _build_completion_items(self) -> list[tuple[str, str]]:
        """Return list of (insert_text, display_text) in priority order."""
        items: list[tuple[str, str]] = []

        resolved_api = self._api
        if resolved_api is not None and resolved_api.project is not None:
            # The same names and values the Formula Assistant lists.
            from setuav_studio.model.symbol import get_available_symbols_metadata

            metadata = get_available_symbols_metadata(resolved_api.project.data, api=resolved_api)
            for constant in metadata["constants"]:
                name = str(constant["expression"])
                items.append((name, f"{name:<18} ({_completion_value(constant['value'])})"))
            for component in metadata["components"]:
                component_sym = str(component.get("symbol") or component["id"])
                type_id = str(component["type"])
                record_type = (
                    resolved_api.get_record_type(type_id)
                    if resolved_api.get_component_type(type_id) is None
                    else None
                )
                type_label = (
                    record_type.name
                    if record_type is not None and record_type.name
                    else resolved_api.get_component_type_label(type_id)
                )
                items.append((component_sym, f"{component_sym:<18} [{type_label}]"))
                for prop in component["properties"]:
                    # Formulas compute with numbers; text values only lengthen the list.
                    if isinstance(prop["value"], str):
                        continue
                    name = str(prop["expression"])
                    items.append((name, f"{name:<18} ({_completion_value(prop['value'])})"))

        # 3. Mathematical Constants
        items.append(("pi", f"{'pi':<18} (3.14159...)"))
        items.append(("e", f"{'e':<18} (2.71828...)"))
        items.append(("g", f"{'g':<18} (9.80665 m/s²)"))

        # 4. Mathematical Functions
        funcs = [
            ("sqrt(", f"{'sqrt(x)':<18} [func]"),
            ("sin(", f"{'sin(x)':<18} [func]"),
            ("cos(", f"{'cos(x)':<18} [func]"),
            ("tan(", f"{'tan(x)':<18} [func]"),
            ("asin(", f"{'asin(x)':<18} [func]"),
            ("acos(", f"{'acos(x)':<18} [func]"),
            ("atan(", f"{'atan(x)':<18} [func]"),
            ("atan2(", f"{'atan2(y, x)':<18} [func]"),
            ("radians(", f"{'radians(deg)':<18} [func]"),
            ("degrees(", f"{'degrees(rad)':<18} [func]"),
            ("exp(", f"{'exp(x)':<18} [func]"),
            ("log(", f"{'log(x)':<18} [func]"),
            ("log10(", f"{'log10(x)':<18} [func]"),
            ("pow(", f"{'pow(x, y)':<18} [func]"),
            ("abs(", f"{'abs(x)':<18} [func]"),
            ("min(", f"{'min(a, b)':<18} [func]"),
            ("max(", f"{'max(a, b)':<18} [func]"),
            ("ceil(", f"{'ceil(x)':<18} [func]"),
            ("floor(", f"{'floor(x)':<18} [func]"),
            ("round(", f"{'round(x, n)':<18} [func]"),
        ]
        for insert_t, disp_t in funcs:
            items.append((insert_t, disp_t))

        return items

    def _ensure_completer(self) -> None:
        if self._completer is not None:
            return
        from PySide6.QtWidgets import QCompleter

        model = QStandardItemModel(self)
        items = self._build_completion_items()
        for insert_text, display_text in items:
            item = QStandardItem(display_text)
            item.setData(insert_text, Qt.ItemDataRole.UserRole)
            model.appendRow(item)

        completer = QCompleter(model, self)
        completer.setCompletionRole(Qt.ItemDataRole.UserRole)
        completer.setWidget(self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchStartsWith)
        completer.activated.connect(self._insert_completion)
        self._completer = completer
        self.removeEventFilter(self)
        self.installEventFilter(self)
        popup = completer.popup()
        if popup is not None:
            set_text_style(popup, role=TextRole.CODE)
            popup.installEventFilter(self)

    def _on_text_changed(self, text: str) -> None:
        if not self._enable_autocomplete:
            return

        token, _, _ = self._get_current_token()
        # Open completion popup only when at least 1 character of an identifier is typed
        if len(token) >= 1:
            self._ensure_completer()
            if self._completer is not None:
                self._completer.setCompletionPrefix(token)
                cr = self.cursorRect()
                popup = self._completer.popup()
                if popup is not None:
                    col_w = popup.sizeHintForColumn(0)
                    sb_w = popup.verticalScrollBar().sizeHint().width()
                    cr.setWidth(max(col_w + sb_w + 30, 240))
                self._completer.complete(cr)
        else:
            if self._completer is not None:
                popup = self._completer.popup()
                if popup is not None and popup.isVisible():
                    popup.hide()

    def _get_current_token(self) -> tuple[str, int, int]:
        text = self.text()
        cursor_pos = self.cursorPosition()
        left_text = text[:cursor_pos]
        match = re.search(r"([A-Za-z_][A-Za-z_0-9\.\-\[\]]*)$", left_text)
        if not match:
            return "", cursor_pos, cursor_pos
        token = match.group(1)
        start_pos = cursor_pos - len(token)
        return token, start_pos, cursor_pos

    def _insert_completion(self, completion: str) -> None:
        _, start_pos, end_pos = self._get_current_token()
        text = self.text()
        new_text = text[:start_pos] + completion + text[end_pos:]
        self.setText(new_text)
        self.setCursorPosition(len(self.text()))


class ExpressionPropertyCell(QWidget):
    """Table cell editor widget with dual display (evaluated value when idle, formula when editing).

    A formula is given to it and handed on as the editors show formulas, with
    formula symbols; it keeps it with component ids, as the project does, so it
    follows a renamed component.
    """

    def __init__(
        self,
        initial_value: float | str = "",
        on_changed: Callable[[str], None] | None = None,
        on_open_assistant: Callable[[str], None] | None = None,
        api: Any | None = None,
        label: str = "",
        decimals: int | None = None,
        quantity: str | None = None,
        unit: str | None = None,
        allow_empty: bool = False,
        parent: QWidget | None = None,
        field: str = "",
    ) -> None:
        super().__init__(parent)
        self._api = api
        # What the cell edits; a table keeps the cell for as long as it shows this field.
        self.field = field
        self._base_value: float | None = None
        self._formula: str | None = None
        self._invalid_text: str | None = None
        self._edit_start_text: str | None = None
        self._is_focused = False
        self._has_error = False
        self._read_only = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.line_edit = FocusAwareLineEdit(self, api=api)
        self.line_edit.focused_in.connect(self._on_focus_in)
        self.line_edit.focused_out.connect(self._on_focus_out)
        self.line_edit.returnPressed.connect(self._on_return_pressed)
        self.line_edit.textChanged.connect(self._on_edit_text_changed)
        layout.addWidget(self.line_edit, 1)

        self.unit_label = QLabel(self)
        self.unit_label.setObjectName("cellUnitBadge")
        self.unit_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.unit_label)
        self._layout = layout

        from setuav_studio.api import StudioAPI
        from setuav_studio.units import get_unit_manager

        if isinstance(api, StudioAPI):
            api.on_project_content_changed(self._on_project_content_changed)
        get_unit_manager().units_changed.connect(self._refresh_display)
        self.destroyed.connect(self._disconnect_units_changed)
        self.show_value(
            initial_value,
            on_changed,
            on_open_assistant,
            label=label,
            decimals=decimals,
            quantity=quantity,
            unit=unit,
            allow_empty=allow_empty,
        )

    def show_value(
        self,
        value: float | str,
        on_changed: Callable[[str], None] | None = None,
        on_open_assistant: Callable[[str], None] | None = None,
        *,
        label: str = "",
        decimals: int | None = None,
        quantity: str | None = None,
        unit: str | None = None,
        allow_empty: bool = False,
    ) -> None:
        """Show ``value`` and give what is typed to ``on_changed``. Text that is being
        typed stays, and is compared with ``value`` as the focus leaves it."""
        if callable(on_changed):
            if hasattr(on_changed, "__self__"):
                self._on_changed = weakref.WeakMethod(on_changed)
            else:
                self._on_changed = on_changed
        else:
            self._on_changed = None
        self._on_open_assistant = on_open_assistant
        self._label = label
        self._set_stored_value(value)
        self._allow_empty = allow_empty
        if not self._is_focused:
            self.clear_error()

        from setuav_studio.units import get_quantity_for_unit

        self._quantity = quantity or get_quantity_for_unit(unit)
        self._suffix = unit or ""
        self._decimals: int
        if decimals is not None:
            self._decimals = decimals
        else:
            lbl = self._label.lower()
            if any(
                w in lbl
                for w in (
                    "eta",
                    "fraction",
                    "taper",
                    "aspect",
                    "ratio",
                    "area",
                    "dm2",
                    "m2",
                    "dm²",
                    "m²",
                )
            ):
                self._decimals = 3
            else:
                self._decimals = 2
        self._refresh_display()

    def _on_project_content_changed(self, _project: Any) -> None:
        if not self._is_focused:
            self._refresh_display()

    def set_error(self, message: str, *, display_text: str | None = None) -> None:
        """Mark the input cell as erroneous with red highlighting and diagnostic tooltip."""
        self._has_error = True
        self.setProperty("expressionError", True)
        self.line_edit.setProperty("expressionError", True)
        if display_text is not None:
            self.line_edit.setText(display_text)
        self._set_edit_state("error")
        self.line_edit.setToolTip(message)

    def _set_edit_state(self, state: str) -> None:
        """Write the value as ``state`` reads: "plain", "formula" (a formula
        being typed), "bound" (a formula's value) or "error"; the style
        outlines a cell in error."""
        success = "support-success"
        emphasis = TextRole.HEADING
        role, color = {
            "plain": (TextRole.BODY, None),
            "formula": (emphasis, success),
            "bound": (emphasis, success),
            "error": (emphasis, "support-error"),
        }[state]
        set_text_style(self.line_edit, role=role, color=color)
        self.update()

    def clear_error(self) -> None:
        """Clear any erroneous state styling on the input cell."""
        self._has_error = False
        self.setProperty("expressionError", False)
        self.line_edit.setProperty("expressionError", False)

    def _disconnect_units_changed(self) -> None:
        try:
            from setuav_studio.units import get_unit_manager

            get_unit_manager().units_changed.disconnect(self._refresh_display)
        except (RuntimeError, TypeError):
            pass

    def _shown(self, formula: str) -> str:
        """``formula``, kept with component ids, as the editors show it."""
        if self._api is None or self._api.project is None:
            return formula
        from setuav_studio.model.symbol import build_component_symbol_map

        return build_component_symbol_map(self._api.project.data).to_display(formula)

    def _kept(self, formula: str) -> str:
        """``formula``, as the editors show it, with component ids."""
        if self._api is None or self._api.project is None:
            return formula
        from setuav_studio.model.symbol import build_component_symbol_map

        return build_component_symbol_map(self._api.project.data).to_storage(formula)

    @property
    def _raw_expression(self) -> str:
        if self._formula is not None:
            return self._shown(self._formula)
        if self._base_value is not None:
            return str(self._base_value)
        if self._invalid_text is not None:
            return self._invalid_text
        return ""

    def _set_stored_value(self, raw: float | int | str | None) -> None:
        self._base_value = None
        self._formula = None
        self._invalid_text = None
        if raw is None:
            return
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            num = float(raw)
            if math.isfinite(num):
                self._base_value = num
            else:
                self._invalid_text = str(raw)
            return
        text = str(raw).strip()
        if not text:
            return
        if self._is_formula(text):
            self._formula = self._kept(text)
            return
        try:
            num = float(text)
        except ValueError:
            self._invalid_text = str(raw)
            return
        if math.isfinite(num):
            self._base_value = num
        else:
            self._invalid_text = str(raw)

    def _is_formula(self, text: str) -> bool:
        from setuav_studio.model.expression import ExpressionEvaluator

        return ExpressionEvaluator.is_expression(text)

    def _evaluate_expression(self, expr_text: str) -> tuple[bool, Any, str | None]:
        """Evaluate a formula kept with component ids against the project's scope (or
        math alone without a project)."""
        from setuav_studio.model.expression import (
            ExpressionEvaluationError,
            ExpressionEvaluator,
        )

        try:
            evaluator = ExpressionEvaluator()
            scope = self._api.formula_scope() if self._api is not None else {}
            expr = expr_text.lstrip("=").strip()
            val = evaluator.evaluate(expr, scope)
            return True, val, None
        except ExpressionEvaluationError as exc:
            return False, None, str(exc)

    def _display_number(self, base_val: float) -> tuple[str, str]:
        from setuav_studio.units import format_engineering_value, get_unit_manager

        um = get_unit_manager()
        if self._quantity:
            disp_num = um.to_display(base_val, self._quantity)
            sym = um.get_unit_symbol(self._quantity)
            decimals = um.display_decimals(self._quantity, self._decimals)
            return format_engineering_value(disp_num, decimals), sym
        return format_engineering_value(base_val, self._decimals), self._suffix

    def _base_unit_symbol(self) -> str:
        from setuav_studio.units import QUANTITIES

        if self._quantity:
            qty = QUANTITIES.get(self._quantity)
            if qty is not None:
                return qty.units[qty.base_unit_id].symbol
        return self._suffix or ""

    def _unit_problem(self, formula: str) -> str | None:
        """What is wrong with the units of ``formula``, which Problems reports too."""
        from setuav_studio.model.formula_units import FormulaUnits

        project = self._api.project if self._api is not None else None
        if self._api is None or project is None:
            return None
        units = FormulaUnits(self._api.formula_scope(), project.data)
        return units.problem(formula, self._quantity)

    def _paint_unit_badge(self, *, formula: bool) -> None:
        """The unit suffix as the theme writes it, drawn by the application
        style (a style sheet would take it out of the theme)."""
        suffix = unit_suffix_style(formula=formula)
        self.unit_label.setFont(text_font(suffix.role))
        palette = self.unit_label.palette()
        palette.setColor(QPalette.ColorRole.WindowText, QColor(suffix.color))
        self.unit_label.setPalette(palette)
        self.unit_label.setContentsMargins(*suffix.margins)

    def _update_unit_badge(self, *, formula_edit: bool) -> None:
        from setuav_studio.units import get_unit_manager

        if formula_edit:
            sym = self._base_unit_symbol()
            self.unit_label.setText(sym)
            self.unit_label.setVisible(bool(sym))
            self._paint_unit_badge(formula=True)
            self.unit_label.setToolTip(
                self.tr("Formulas evaluate in base unit ({unit})").format(unit=sym) if sym else ""
            )
            return

        um = get_unit_manager()
        active_sym = um.get_unit_symbol(self._quantity) if self._quantity else (self._suffix or "")
        self.unit_label.setText(active_sym)
        self._paint_unit_badge(formula=False)
        self.unit_label.setToolTip("")
        self._fit_unit()

    def _fit_unit(self) -> None:
        """Show the unit where the cell has room for it beside the whole number; the
        tooltip has it too."""
        edit = self.line_edit
        option = QStyleOptionFrame()
        edit.initStyleOption(option)
        contents = QStyle.SubElement.SE_LineEditContents
        padding = edit.width() - edit.style().subElementRect(contents, option, edit).width()
        number = edit.fontMetrics().horizontalAdvance(edit.text()) + padding + _TEXT_MARGINS
        unit = self.unit_label.sizeHint().width() + self._layout.spacing()
        self.unit_label.setVisible(bool(self.unit_label.text()) and number + unit <= self.width())
        if not self.isWindow():
            # A cell not in its table yet would keep the size it has now as its least.
            self._layout.activate()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if not self._is_focused:
            self._fit_unit()

    def _on_edit_text_changed(self, text: str) -> None:
        if not self._is_focused:
            return
        is_formula = self._is_formula(text.strip())
        self._update_unit_badge(formula_edit=is_formula)
        self._set_edit_state("formula" if is_formula else "plain")

    def _refresh_display(self) -> None:
        if self._is_focused and self.line_edit.text().strip() == self._edit_start_text:
            # Nothing is typed yet: the value that is kept now is the one to edit.
            self._show_for_typing()
            return
        is_formula_edit = self._is_focused and self._is_formula(self.line_edit.text().strip())
        self._update_unit_badge(formula_edit=is_formula_edit)

        # While being actively edited by the user, only update styling, DO NOT overwrite ongoing input!
        if self._is_focused:
            self._set_edit_state("formula" if is_formula_edit else "plain")
            return

        if self._formula is None and self._base_value is None and self._invalid_text is None:
            self.line_edit.blockSignals(True)
            self.clear_error()
            self.line_edit.setText("")
            self._set_edit_state("plain")
            self.line_edit.setToolTip("")
            self.line_edit.blockSignals(False)
            self._fit_unit()
            return

        # Idle / Display mode: show evaluated calculated value if it is a formula
        if self._formula is not None:
            disp_formula = self._shown(self._formula)
            ok, val, err_msg = self._evaluate_expression(self._formula)
            self.line_edit.blockSignals(True)
            if ok and not isinstance(val, bool) and isinstance(val, (int, float)):
                self.clear_error()
                disp_val, sym = self._display_number(float(val))
                self.line_edit.setText(disp_val)
                self._set_edit_state("bound")
                tip = self.tr("Bound to: {formula}\nCalculated value: {value}").format(
                    formula=disp_formula, value=f"{disp_val} {sym}" if sym else disp_val
                )
                if (problem := self._unit_problem(self._formula)) is not None:
                    tip += f"\n{problem}"
                self.line_edit.setToolTip(tip)
            else:
                tip = self.tr("Formula Error in '{formula}':\n{error}").format(
                    formula=disp_formula, error=err_msg or self.tr("Failed to evaluate")
                )
                self.set_error(tip, display_text=f"#REF! {disp_formula}")
            self.line_edit.blockSignals(False)
        elif self._base_value is not None:
            self.line_edit.blockSignals(True)
            disp_val, sym = self._display_number(self._base_value)
            self.line_edit.setText(disp_val)
            if not self._has_error:
                self.line_edit.setToolTip(f"{disp_val} {sym}" if sym else "")
                self._set_edit_state("plain")
            self.line_edit.blockSignals(False)
        else:
            invalid = self._invalid_text or ""
            self.line_edit.blockSignals(True)
            self.set_error(
                self.tr("Invalid numeric value: '{text}'").format(text=invalid.strip()),
                display_text=invalid,
            )
            self.line_edit.blockSignals(False)
        # A value too long for the cell shows its beginning.
        self.line_edit.setCursorPosition(0)
        self._fit_unit()

    def _on_focus_in(self) -> None:
        if self._is_focused or self._read_only:
            return
        self._is_focused = True
        self.line_edit._completer = None
        ExpressionFocusTracker.set_active_editor(self)
        self._show_for_typing()

    def _show_for_typing(self) -> None:
        """Show the value as it is typed, a formula as itself, all selected."""
        self.line_edit.blockSignals(True)
        if self._formula is not None:
            self.line_edit.setText(self._shown(self._formula))
            self._set_edit_state("formula")
        elif self._base_value is not None:
            disp_val, _ = self._display_number(self._base_value)
            self.line_edit.setText(disp_val)
            self._set_edit_state("plain")
        else:
            self.line_edit.setText(self._invalid_text or "")
            self._set_edit_state("plain")
        self.line_edit.blockSignals(False)
        self._update_unit_badge(formula_edit=self._formula is not None)
        self._edit_start_text = self.line_edit.text().strip()
        self.line_edit.selectAll()

    def _convert_input_to_raw_storage(self, text: str) -> str:
        from setuav_studio.units import get_unit_manager

        if not text or self._is_formula(text):
            return text
        try:
            disp_num = float(text)
            base_num = (
                get_unit_manager().to_base(disp_num, self._quantity) if self._quantity else disp_num
            )
            return str(base_num)
        except ValueError:
            return text

    def _call_on_changed(self, text: str) -> None:
        if self._on_changed is None or self._read_only:
            return
        if isinstance(self._on_changed, weakref.WeakMethod):
            cb = self._on_changed()
            if cb is not None:
                cb(text)
        else:
            self._on_changed(text)

    def _commit_line_edit(self, force: bool = False) -> None:
        if self._read_only or (not self._is_focused and not force):
            return
        new_text = self.line_edit.text().strip()
        if self._edit_start_text is not None and new_text == self._edit_start_text:
            self._refresh_display()
            return
        if not new_text:
            if self._allow_empty:
                if self._raw_expression:
                    self.clear_error()
                    self._set_stored_value(None)
                    self._call_on_changed("")
            else:
                self._refresh_display()
            return
        if self._is_formula(new_text):
            if self._kept(new_text) != self._formula:
                self.clear_error()
                self._set_stored_value(new_text)
                self._call_on_changed(new_text)
            return
        new_raw = self._convert_input_to_raw_storage(new_text)
        if new_raw != self._raw_expression:
            self.clear_error()
            self._set_stored_value(new_raw)
            self._call_on_changed(self._raw_expression)

    def _on_focus_out(self) -> None:
        if not self._is_focused:
            return
        self._commit_line_edit()
        self._edit_start_text = None
        self._is_focused = False
        self._refresh_display()
        QTimer.singleShot(400, self._maybe_clear_focus_tracker)

    def _maybe_clear_focus_tracker(self) -> None:
        if not self._is_focused and ExpressionFocusTracker.get_active_editor() is self:
            ExpressionFocusTracker.set_active_editor(None)

    def get_expression(self) -> str:
        return self._raw_expression.strip()

    def stored_expression(self) -> str | None:
        """The formula, as the editors show it, when the value is one; else None."""
        return None if self._formula is None else self._shown(self._formula)

    def set_expression(self, expr: str) -> None:
        self._set_stored_value(expr.strip())
        self._call_on_changed(self._raw_expression)
        self._refresh_display()

    def get_label(self) -> str:
        return self._label

    def open_assistant(self) -> None:
        self._handle_button_clicked()

    def hideEvent(self, event: Any) -> None:
        if ExpressionFocusTracker.get_active_editor() is self:
            ExpressionFocusTracker.set_active_editor(None)
        super().hideEvent(event)

    def _on_return_pressed(self) -> None:
        self._commit_line_edit(force=True)
        self._edit_start_text = None
        self._is_focused = False
        self._refresh_display()
        self.line_edit.clearFocus()

    def setDecimals(self, dec: int) -> None:
        self._decimals = dec
        self._refresh_display()

    def setReadOnly(self, read_only: bool) -> None:
        """Display the value in the active unit without accepting edits or formulas."""
        self._read_only = read_only
        self.line_edit.setReadOnly(read_only)
        self.line_edit.setFocusPolicy(
            Qt.FocusPolicy.NoFocus if read_only else Qt.FocusPolicy.StrongFocus
        )

    def isReadOnly(self) -> bool:
        return self._read_only

    def _handle_button_clicked(self) -> None:
        # The assistant starts from what was typed, as the cell keeps it.
        self._commit_line_edit()
        if self._on_open_assistant:
            self._on_open_assistant(self._raw_expression)
        elif self._api is not None:
            from setuav_studio.ui.dialog.expression_dialog import AdvancedExpressionDialog

            curr_text = self._raw_expression.strip()
            dlg = AdvancedExpressionDialog(
                api=self._api,
                initial_expression=curr_text,
                title=self.tr("Formula Assistant — {label}").format(label=self._label)
                if self._label
                else self.tr("Formula Assistant"),
                is_boolean_constraint=False,
                result_unit=self._base_unit_symbol(),
                parent=self.window(),
            )
            if dlg.exec():
                from setuav_studio.model.expression import normalize_equation_input

                new_expr = normalize_equation_input(dlg.get_expression())
                self.setText(new_expr)
                self._call_on_changed(new_expr)

    def text(self) -> str:
        return self._raw_expression

    def setText(self, text: str | float) -> None:
        self._set_stored_value(text)
        self._refresh_display()

    def value(self) -> float:
        if self._formula is not None:
            ok, val, _ = self._evaluate_expression(self._formula)
            if ok and not isinstance(val, bool) and isinstance(val, (int, float)):
                return float(val)
            return 0.0
        if self._base_value is not None:
            return self._base_value
        return 0.0

    def setValue(self, val: float | str) -> None:
        self._set_stored_value(val)
        self._refresh_display()
        self._call_on_changed(self._raw_expression)

    def suffix(self) -> str:
        from setuav_studio.units import get_unit_manager

        if self._quantity:
            return f" {get_unit_manager().get_unit_symbol(self._quantity)}"
        return f" {self._suffix}" if self._suffix else ""

    def setRange(self, min_v: float, max_v: float) -> None:
        pass


def set_field_from_cell(
    api: Any,
    item: Any,
    key: str,
    value: Any,
    formula: str | None,
    cell: ExpressionPropertyCell | None = None,
) -> bool:
    """Set the field ``key`` of a component, record or analysis from a property cell's
    value and formula; show why when the API refuses it or the project takes no edits
    and return False, ``cell`` back on what the field keeps and marked."""
    refusal = edit_refusal(api)
    if not refusal:
        try:
            api.set_field(item, key, value, formula=formula)
        except ValueError as exc:
            refusal = str(exc)
        else:
            return True
    if cell is not None:
        kept = api.field_formula(item, key)
        cell.setText(kept if kept is not None else api.get_field(item, key))
        cell.set_error(refusal)
    api.show_status(refusal, "error")
    return False


def rename_from_cell(api: Any, component: Mapping[str, Any], text: str) -> bool:
    """Name ``component`` as its name cell reads; show why when the API refuses the
    name or the project takes no edits and return False, for the editor to show the name
    it keeps."""
    if not api.can_edit_project:
        api.show_status(edit_refusal(api), "warning", 3000)
        return False
    try:
        api.rename_component(str(component.get("id") or ""), text)
    except (KeyError, ValueError) as exc:
        api.show_status(shown(str(exc.args[0] if exc.args else exc)), "warning", 3000)
        return False
    return True


class PropertyTableMixin:
    """Provides the standard property table helpers to QWidget subclasses."""

    table_headers: tuple[str, str] = (
        QT_TRANSLATE_NOOP("PropertyTableMixin", "Property"),
        QT_TRANSLATE_NOOP("PropertyTableMixin", "Value"),
    )
    table_edit_triggers: QAbstractItemView.EditTrigger = (
        QAbstractItemView.EditTrigger.DoubleClicked
        | QAbstractItemView.EditTrigger.EditKeyPressed
        | QAbstractItemView.EditTrigger.SelectedClicked
    )
    table_value_placeholder: str = ""
    table_value_editable_default: bool = True
    table_combo_cls: type[QComboBox] = QComboBox
    table_max_visible_rows: int | None = 15
    table_scroll_policy_off: bool = False
    table_property_text_spinbox: bool = False

    @classmethod
    def _shown_headers(cls) -> list[str]:
        return [translate("PropertyTableMixin", header) for header in cls.table_headers]

    @classmethod
    def _property_table(
        cls,
        definitions: list[tuple[str, str]],
    ) -> QTableWidget:
        table = cls._table(cls._shown_headers())
        # A property is edited in place; there is no row to select.
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        # Tab goes to the next value's cell, not to the next item under the cells.
        table.setTabKeyNavigation(False)
        # A key/value list needs no column header: the section title names it.
        table.horizontalHeader().hide()
        if cls.table_scroll_policy_off:
            table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setEditTriggers(cls.table_edit_triggers)
        cls._configure_property_table(table, definitions)
        return table

    @classmethod
    def _configure_property_table(
        cls,
        table: QTableWidget,
        definitions: list[tuple[str, str]],
    ) -> None:
        for row in range(table.rowCount()):
            widget = table.cellWidget(row, 1)
            if widget is not None:
                table.removeCellWidget(row, 1)
                widget.deleteLater()
        table.clearContents()
        table.setRowCount(len(definitions))
        if table.columnCount() < 2:
            table.setColumnCount(2)
            table.setHorizontalHeaderLabels(cls._shown_headers())
        for row, (key, label) in enumerate(definitions):
            label_item = QTableWidgetItem(label)
            label_item.setData(Qt.ItemDataRole.UserRole, key)
            label_item.setFlags(label_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(row, 0, label_item)
            val_item = QTableWidgetItem(cls.table_value_placeholder)
            if cls.table_value_editable_default:
                val_item.setFlags(val_item.flags() | Qt.ItemFlag.ItemIsEditable)
            else:
                val_item.setFlags(val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(row, 1, val_item)
        cls._fit_table_height(table, len(definitions))

    def _set_property_combo(
        self,
        table: QTableWidget,
        key: str,
        value: str,
        options: Sequence[tuple[str, str] | str],
        on_changed: Callable[[str], Any],
    ) -> None:
        for row in range(table.rowCount()):
            if self._property_key(table, row) != key:
                continue
            self._set_table_combo(
                table,
                row,
                1,
                value,
                options,
                on_changed,
            )
            return

    @classmethod
    def _set_table_combo(
        cls,
        table: QTableWidget,
        row: int,
        column: int,
        value: str,
        options: Sequence[tuple[str, str] | str],
        on_changed: Callable[[str], Any],
    ) -> None:
        item = table.item(row, column)
        if item is not None:
            item.setText("")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        shown = table.cellWidget(row, column)
        if isinstance(shown, cls.table_combo_cls):
            # The combo stays, so a click that ended another edit still opens it.
            combo = shown
            combo.currentIndexChanged.disconnect()
        else:
            combo = cls.table_combo_cls(table)
            combo.setFont(text_font(TextRole.BODY))
            combo.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Expanding,
            )
            combo.view().setProperty("tableComboPopup", True)
            combo.view().setFont(text_font(TextRole.BODY))
            table.setCellWidget(row, column, combo)
        entries = [
            opt if isinstance(opt, tuple) and len(opt) == 2 else (str(opt), str(opt))
            for opt in options
        ]
        if entries != [(combo.itemData(i), combo.itemText(i)) for i in range(combo.count())]:
            combo.clear()
            for option_value, label in entries:
                combo.addItem(label, option_value)
        combo.setCurrentIndex(max(combo.findData(value), 0))
        combo.currentIndexChanged.connect(
            lambda _index, editor=combo, callback=on_changed: callback(str(editor.currentData()))
        )

    def _set_property_color(
        self,
        table: QTableWidget,
        key: str,
        value: Any,
        on_changed: Callable[[str], Any] | None = None,
        label: str = "",
    ) -> Any:
        for row in range(table.rowCount()):
            if self._property_key(table, row) != key:
                continue
            col0_item = table.item(row, 0)
            resolved_label = label or (col0_item.text() if col0_item else key)
            return self._set_table_color(
                table,
                row,
                1,
                value,
                on_changed=on_changed,
                label=resolved_label,
            )
        return None

    @classmethod
    def _set_table_color(
        cls,
        table: QTableWidget,
        row: int,
        column: int,
        value: Any,
        on_changed: Callable[[str], Any] | None = None,
        label: str = "",
    ) -> Any:
        from setuav_studio.ui.widget.color_picker import ColorPickerWidget

        item = table.item(row, column)
        if item is not None:
            item.setText("")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)

        picker = ColorPickerWidget(
            initial_color=value,
            on_changed=on_changed,
            label=label,
            parent=table,
        )
        table.setCellWidget(row, column, picker)
        return picker

    @classmethod
    def _set_property_value(
        cls,
        table: QTableWidget,
        key: str,
        value: object,
        *,
        editable: bool | None = None,
    ) -> None:
        if editable is None:
            editable = cls.table_value_editable_default
        for row in range(table.rowCount()):
            if cls._property_key(table, row) != key:
                continue
            item = table.item(row, 1)
            if item is None:
                item = QTableWidgetItem()
                table.setItem(row, 1, item)
            item.setText(str(value))
            flags = item.flags() & ~Qt.ItemFlag.ItemIsEditable
            if editable:
                flags |= Qt.ItemFlag.ItemIsEditable
            # Flags set again, even the same ones, reset the text being typed in the row.
            if flags != item.flags():
                item.setFlags(flags)
            return

    def _set_property_spinbox(
        self,
        table: QTableWidget,
        key: str,
        value: float | str,
        *,
        min_val: float = -1e6,
        max_val: float = 1e6,
        step: float = 1.0,
        decimals: int = 2,
        suffix: str = "",
        quantity: str | None = None,
        unit: str | None = None,
        expression: str | None = None,
        on_changed: Callable[[Any], Any] | None = None,
        on_open_assistant: Callable[[str], None] | None = None,
        raw_callback: bool = False,
        allow_empty: bool = False,
        api: Any | None = None,
        label: str = "",
        read_only: bool = False,
        field: str = "",
    ) -> Any:
        """Put a numeric cell for *key* into *table*, showing *expression*, a formula
        as the editors show it, or else *value*. *field* names what the cell edits when
        *key* does so only in part."""
        for row in range(table.rowCount()):
            if self._property_key(table, row) != key:
                continue
            from setuav_studio.ui.widget.spinbox import set_table_spinbox

            resolved_label = label
            if not resolved_label:
                col0_item = table.item(row, 0)
                resolved_label = col0_item.text() if col0_item else key

            cell = set_table_spinbox(
                table,
                row,
                1,
                value,
                min_val=min_val,
                max_val=max_val,
                step=step,
                decimals=decimals,
                suffix=suffix,
                quantity=quantity,
                unit=unit,
                expression=expression,
                property_key=field or key,
                on_changed=on_changed,
                on_open_assistant=on_open_assistant,
                raw_callback=raw_callback,
                allow_empty=allow_empty,
                api=api or getattr(self, "_api", None),
                label=resolved_label,
            )
            cell.setReadOnly(read_only)
            return cell
        return None

    def _bind_single_parametric_field(
        self,
        table: QTableWidget,
        f: ParameterField,
        val: Any,
        formula: str | None,
        on_changed: ParameterChanged,
        resolved_api: Any,
        field: str = "",
    ) -> None:
        """Bind ``f`` to its row of ``table``, showing ``val``, or ``formula`` as the
        editors show formulas. A numeric cell accepts a number or an '=' formula; it
        is evaluated here, and ``on_changed(key, value, formula)`` receives the
        number and the formula (None for a plain number or a non-numeric field). An
        emptied optional field gives ``(key, None, None)``."""
        numeric = f.field_type in (float, int)

        def number_changed(text: str) -> None:
            if not text.strip() and f.optional:
                on_changed(f.key, None, None)
                return
            parsed = evaluate_table_cell_input(
                text,
                resolved_api,
                cell=self._property_cell(table, f.key),
                label=f.label,
                min_val=f.min_value,
                max_val=f.max_value,
                exclusive_min=f.exclusive_min,
                exclusive_max=f.exclusive_max,
            )
            if parsed is None:
                return
            number, expression = parsed
            # A formula's value is rounded; a typed fraction is refused, not changed.
            if f.field_type is int and expression is not None:
                number = round(number)
            on_changed(f.key, number, expression)

        def _bind_numeric(*, read_only: bool) -> None:
            self._set_property_spinbox(
                table,
                f.key,
                val,
                min_val=f.min_value if f.min_value is not None else -1e6,
                max_val=f.max_value if f.max_value is not None else 1e6,
                step=f.step if f.step is not None else 1.0,
                decimals=0 if f.field_type is int else f.decimals,
                suffix=f.unit,
                quantity=f.quantity,
                unit=f.unit,
                expression=formula,
                on_changed=None if read_only else number_changed,
                raw_callback=True,
                allow_empty=f.optional,
                api=resolved_api,
                label=f.label,
                read_only=read_only,
                field=field,
            )

        if f.readonly and numeric:
            _bind_numeric(read_only=True)
        elif f.readonly:
            unit_str = f" {f.unit}" if f.unit else ""
            disp_str = f"{val}{unit_str}" if isinstance(val, (int, float, str)) else str(val)
            self._set_property_value(table, f.key, disp_str, editable=False)
        elif f.widget_type == "color":
            self._set_property_color(
                table,
                f.key,
                val,
                lambda new_v, k=f.key: on_changed(k, new_v, None),
                label=f.label,
            )
        elif f.component_type is not None:
            self._set_property_combo(
                table,
                f.key,
                str(val),
                _component_options(resolved_api, f.component_type, str(val)),
                lambda new_v, k=f.key: on_changed(k, new_v, None),
            )
        elif f.options:
            # The combo keeps each option as text and gives back the option it names.
            options = {
                str(o[0] if isinstance(o, tuple) else o): o[0] if isinstance(o, tuple) else o
                for o in f.options
            }
            choices = [
                (str(o[0]), o[1]) if isinstance(o, tuple) else (str(o), str(o)) for o in f.options
            ]
            self._set_property_combo(
                table,
                f.key,
                str(val),
                choices,
                lambda new_v, k=f.key: on_changed(k, options[new_v], None),
            )
        elif f.field_type is bool:
            bool_opts = [
                ("true", translate("PropertyTableMixin", "True")),
                ("false", translate("PropertyTableMixin", "False")),
            ]
            self._set_property_combo(
                table,
                f.key,
                "true" if val else "false",
                bool_opts,
                lambda new_v, k=f.key: on_changed(k, new_v == "true", None),
            )
        elif numeric:
            _bind_numeric(read_only=False)
        else:
            self._set_property_value(table, f.key, val, editable=True)

    def bind_item_fields(
        self,
        table: QTableWidget,
        item: Any,
        fields: Sequence[ParameterField],
        api: Any,
        prefix: str = "",
    ) -> None:
        """Show the fields of a component, record or analysis, in the rows of ``table``
        named by their keys, as ``api`` reads them, with their formulas, and set an
        edited one through ``api.set_field``; a cell whose value the API refuses goes
        back and is marked. ``prefix`` leads to columns of a table's row, as
        ``"sections[0]."``. A table without a row for one of them is laid out for
        just these fields."""
        plugin = api._plugin_of(item)
        shown = [
            replace(
                named(f, plugin),
                readonly=f.readonly or (f.measure is not None and f.apply is None),
            )
            for f in fields
        ]

        def changed(key: str, value: Any, formula: str | None) -> None:
            cell = self._property_cell(table, key)
            kept = set_field_from_cell(api, item, prefix + key, value, formula, cell=cell)
            if not kept and cell is None:
                refused = [f for f in fields if f.key == key]
                self.bind_item_fields(table, item, refused, api, prefix)

        owner = item.get("id") if isinstance(item, Mapping) else item.config_id
        keys = [self._property_key(table, row) for row in range(table.rowCount())]
        if not {f.key for f in fields} <= set(keys):
            self._configure_property_table(table, [(f.key, f.label) for f in shown])
        self._name_rows(table, dict(zip([(f.key, f.label) for f in fields], shown, strict=True)))
        for f in shown:
            try:
                value = api.get_field(item, prefix + f.key)
            except ValueError as error:
                # Measured from data its type cannot read; the cell says why.
                self._set_property_unreadable(table, f.key, str(error))
                continue
            formula = api.field_formula(item, prefix + f.key)
            self._bind_single_parametric_field(
                table, f, value, formula, changed, api, field=f"{owner}:{prefix}{f.key}"
            )

    def show_item_fields(
        self, table: QTableWidget, item: Any, fields: Sequence[ParameterField], api: Any
    ) -> bool:
        """Make the rows of ``table`` just ``fields``, bound as ``bind_item_fields`` binds
        them; return whether they were laid out anew."""
        plugin = api._plugin_of(item)
        anew = self._show_rows(table, [named(f, plugin) for f in fields])
        self.bind_item_fields(table, item, fields, api)
        return anew

    @classmethod
    def _name_rows(
        cls, table: QTableWidget, shown: Mapping[tuple[str, str], ParameterField]
    ) -> None:
        """Name the rows laid out with the core's names, by key and name, as shown."""
        for row in range(table.rowCount()):
            label = table.item(row, 0)
            if label is not None:
                field = shown.get((cls._property_key(table, row), label.text()))
                if field is not None:
                    label.setText(field.label)

    @classmethod
    def _show_rows(cls, table: QTableWidget, fields: Sequence[ParameterField]) -> bool:
        """Make the rows of ``table`` just ``fields``; return whether they were laid out
        anew, without the cells they had."""
        rows = [(f.key, f.label) for f in fields]
        labels = [table.item(row, 0) for row in range(table.rowCount())]
        anew = rows != [(i.data(Qt.ItemDataRole.UserRole), i.text()) for i in labels if i]
        if anew:
            cls._configure_property_table(table, rows)
        return anew

    @classmethod
    def _set_property_unreadable(cls, table: QTableWidget, key: str, reason: str) -> None:
        """Show that the value of ``key`` cannot be read, and why."""
        for row in range(table.rowCount()):
            if cls._property_key(table, row) != key:
                continue
            table.removeCellWidget(row, 1)
            cls._set_property_value(
                table, key, translate("PropertyTableMixin", "Cannot be read"), editable=False
            )
            item = table.item(row, 1)
            if item is not None:
                item.setToolTip(reason)
                item.setForeground(QColor(color("support-error")))
            return

    def _set_property_expression(
        self,
        table: QTableWidget,
        key: str,
        value: object,
        on_changed: Callable[[Any], None] | None = None,
        on_open_assistant: Callable[[str], None] | None = None,
        api: Any | None = None,
        label: str = "",
        decimals: int | None = None,
        quantity: str | None = None,
        unit: str | None = None,
        raw_callback: bool = False,
    ) -> None:
        self._set_property_spinbox(
            table,
            key,
            value if isinstance(value, (int, float, str)) else str(value or ""),
            decimals=2 if decimals is None else decimals,
            quantity=quantity,
            unit=unit,
            on_changed=on_changed,
            on_open_assistant=on_open_assistant,
            raw_callback=raw_callback,
            api=api,
            label=label,
        )

    @staticmethod
    def _property_key(table: QTableWidget, row: int) -> str:
        item = table.item(row, 0)
        if item is None:
            return ""
        return str(item.data(Qt.ItemDataRole.UserRole) or "")

    @classmethod
    def _property_cell(cls, table: QTableWidget, key: str) -> ExpressionPropertyCell | None:
        """Return the ExpressionPropertyCell in column 1 matching property key, if any."""
        for row in range(table.rowCount()):
            if cls._property_key(table, row) == key:
                widget = table.cellWidget(row, 1)
                if isinstance(widget, ExpressionPropertyCell):
                    return widget
        return None

    @classmethod
    def _property_text(cls, table: QTableWidget, row: int) -> str:
        editor = table.cellWidget(row, 1)
        if isinstance(editor, QComboBox):
            return str(editor.currentData())
        if isinstance(editor, ExpressionPropertyCell):
            return editor.text()
        from setuav_studio.ui.widget.color_picker import ColorPickerWidget

        if isinstance(editor, ColorPickerWidget):
            return editor.text()
        if cls.table_property_text_spinbox and isinstance(editor, QDoubleSpinBox):
            return str(editor.value())
        item = table.item(row, 1)
        return item.text() if item is not None else ""

    @classmethod
    def _property_value(cls, table: QTableWidget, key: str) -> str:
        for row in range(table.rowCount()):
            if cls._property_key(table, row) == key:
                return cls._property_text(table, row).strip()
        return ""

    @classmethod
    def _property_numeric(cls, table: QTableWidget, key_or_row: str | int) -> float | None:
        row = key_or_row if isinstance(key_or_row, int) else -1
        if isinstance(key_or_row, str):
            for r in range(table.rowCount()):
                if cls._property_key(table, r) == key_or_row:
                    row = r
                    break
        if row < 0 or row >= table.rowCount():
            return None
        editor = table.cellWidget(row, 1)
        if isinstance(editor, ExpressionPropertyCell):
            return editor.value()
        if isinstance(editor, QDoubleSpinBox):
            return float(editor.value())
        txt = cls._property_text(table, row)
        return cls._parse_number(txt)

    @staticmethod
    def _parse_number(value: Any) -> float | None:
        if isinstance(value, (int, float)):
            return float(value)
        if not isinstance(value, str):
            try:
                return float(value)
            except (ValueError, TypeError):
                return None
        text = value.strip()
        try:
            return float(text)
        except ValueError:
            tokens = text.split()
            if tokens:
                try:
                    return float(tokens[0])
                except ValueError:
                    pass
            return None

    @staticmethod
    def _table(headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(table_row_height())
        table.horizontalHeader().setFixedHeight(table_header_height())
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setAlternatingRowColors(True)
        return table

    @classmethod
    def _fit_table_height(
        cls,
        table: QTableWidget,
        row_count: int,
        maximum_visible_rows: int | None = None,
    ) -> None:
        if maximum_visible_rows is None:
            maximum_visible_rows = cls.table_max_visible_rows
        if maximum_visible_rows is None:
            visible_rows = max(row_count, 1)
        else:
            visible_rows = min(max(row_count, 1), maximum_visible_rows)
        header = table.horizontalHeader()
        height = (
            (0 if header.isHidden() else header.height())
            + table.verticalHeader().defaultSectionSize() * visible_rows
            + 2
        )
        table.setFixedHeight(height)


def _completion_value(value: object) -> str:
    """A symbol's value as the completion list shows it."""
    return f"{value:g}" if isinstance(value, (int, float)) else str(value)


def _component_options(api: Any, component_type: str, value: str) -> list[tuple[str, str]]:
    """The project's components of ``component_type`` as (ID, name) choices.

    A value naming no such component shows as an empty choice rather than as
    the first component.
    """
    project = api.project if api is not None else None
    components = project.data["components"] if project is not None else []
    options = [
        (str(c["id"]), str(c.get("name") or c["id"]))
        for c in components
        if isinstance(c, dict) and c.get("type") == component_type
    ]
    if all(option_id != value for option_id, _name in options):
        options.insert(0, ("", "—"))
    return options
