"""Clean, theme-aware NumericSpinBox widget for embedding in table cells and parameter forms."""

from __future__ import annotations

import math
import weakref
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QDoubleSpinBox,
    QSizePolicy,
    QTableWidget,
    QWidget,
)

if TYPE_CHECKING:
    from setuav_studio.api import ParameterField
    from setuav_studio.ui.widget.table import ExpressionPropertyCell

from setuav_studio.model.expression import (
    ExpressionEvaluationError,
    ExpressionEvaluator,
    evaluate_numeric_input,
)
from setuav_studio.ui.style.carbon import TextRole, text_font

translate = QCoreApplication.translate


class NoWheelComboBox(QComboBox):
    """QComboBox that ignores mouse wheel events to prevent accidental changes while scrolling."""

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()


class NumericSpinBox(QDoubleSpinBox):
    """QDoubleSpinBox with up/down arrows and safe wheel scrolling (only active when focused)."""

    def __init__(
        self,
        value: float = 0.0,
        min_value: float = -1e6,
        max_value: float = 1e6,
        step: float = 1.0,
        decimals: int = 2,
        suffix: str = "",
        quantity: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._quantity = quantity
        self.setFont(text_font(TextRole.BODY))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setRange(float(min_value), float(max_value))
        self.setSingleStep(float(step))
        self.setDecimals(int(decimals))

        from setuav_studio.units import get_unit_manager

        if self._quantity:
            sym = get_unit_manager().get_unit_symbol(self._quantity)
            self.setSuffix(f" {sym}" if sym else "")
            get_unit_manager().units_changed.connect(self._on_units_changed)
            self.destroyed.connect(self._disconnect_units_changed)
        elif suffix:
            s = str(suffix).strip()
            self.setSuffix(f" {s}" if s else "")

        self.setValue(float(value))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.UpDownArrows)
        self.setKeyboardTracking(False)
        self._setup_focus_and_filter()

    def _setup_focus_and_filter(self) -> None:
        # By default QAbstractSpinBox uses WheelFocus (which steals focus & scrolls on mouse hover).
        # We enforce StrongFocus so wheel never focuses the widget during casual page scrolling.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        line_edit = self.lineEdit()
        if line_edit is not None:
            line_edit.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            line_edit.installEventFilter(self)

    def _disconnect_units_changed(self) -> None:
        try:
            from setuav_studio.units import get_unit_manager

            get_unit_manager().units_changed.disconnect(self._on_units_changed)
        except (RuntimeError, TypeError):
            pass

    def _on_units_changed(self) -> None:
        if self._quantity:
            from setuav_studio.units import get_unit_manager

            sym = get_unit_manager().get_unit_symbol(self._quantity)
            self.setSuffix(f" {sym}" if sym else "")

        self._setup_focus_and_filter()

    def _is_active_focus(self) -> bool:
        return self.hasFocus() or (self.lineEdit() is not None and self.lineEdit().hasFocus())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            watched == self.lineEdit()
            and event.type() == QEvent.Type.Wheel
            and not self._is_active_focus()
        ):
            event.ignore()
            return False
        return super().eventFilter(watched, event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        # Crucial UX rule: Only adjust value when the spinbox is explicitly focused (clicked/selected)!
        if not self._is_active_focus():
            event.ignore()
            return

        delta = event.angleDelta().y()
        if delta == 0:
            return

        direction = 1.0 if delta > 0 else -1.0
        mult = (
            0.1
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            else (5.0 if event.modifiers() & Qt.KeyboardModifier.ControlModifier else 1.0)
        )
        self.setValue(self.value() + direction * self.singleStep() * mult)
        event.accept()


def _range_error(field: ParameterField, value: float) -> str | None:
    """``ParameterField.range_error`` in the language of the interface."""
    unit = f" {field.unit}" if field.unit else ""
    if not math.isfinite(value):
        text = translate("spinbox", "{name} must be a finite number, not {value}")
        return text.format(name=field.label, value=f"{value:g}")
    broken = field.broken_limit(value)
    if broken is None:
        return None
    bound, limit = broken
    text = {
        "above": translate("spinbox", "{name} is above {limit}, not {value}"),
        "at least": translate("spinbox", "{name} is at least {limit}, not {value}"),
        "below": translate("spinbox", "{name} is below {limit}, not {value}"),
        "at most": translate("spinbox", "{name} is at most {limit}, not {value}"),
    }[bound]
    return text.format(name=field.label, limit=f"{limit:g}{unit}", value=f"{value:g}{unit}")


def evaluate_table_cell_input(
    value: Any,
    api: Any | None,
    *,
    cell: ExpressionPropertyCell | None = None,
    label: str = "",
    min_val: float | None = None,
    max_val: float | None = None,
    exclusive_min: bool = False,
    exclusive_max: bool = False,
) -> tuple[float, str | None] | None:
    """Evaluate a number or '=...' expression for an editor cell without mutating model state.

    A formula is written as the editors show formulas, with formula symbols.
    Returns ``(numeric_value, formula_or_none)`` on success, the formula as given. On failure,
    including a typed value outside the limits, marks ``cell`` erroneous, shows a status
    bar error, and returns ``None``. A formula's value outside the limits is kept, as
    ``StudioAPI.set_field`` keeps it; the expression diagnostics warn of it.
    """
    try:
        scope: dict[str, Any] = {}
        evaluated = value
        if ExpressionEvaluator.is_expression(value) and api is not None and api.project is not None:
            from setuav_studio.model.symbol import build_component_symbol_map

            evaluated = build_component_symbol_map(api.project.data).to_storage(str(value))
            scope = api.project.get_scope(api=api)
        num_val, expr = evaluate_numeric_input(evaluated, scope)
        if expr is not None:
            expr = str(value).strip()
    except (ExpressionEvaluationError, ValueError, TypeError) as exc:
        msg = translate("spinbox", "{name} cannot be read: {error}").format(
            name=label or translate("spinbox", "Value"), error=exc
        )
        if cell is not None:
            cell.set_error(msg)
        if api is not None:
            api.show_status(msg, "error")
        return None

    from setuav_studio.api.contributions import ParameterField

    bounds_field = ParameterField(
        key="value",
        label=label or translate("spinbox", "Value"),
        unit=cell._base_unit_symbol() if cell is not None else "",
        min_value=min_val,
        max_value=max_val,
        exclusive_min=exclusive_min,
        exclusive_max=exclusive_max,
    )
    err = _range_error(bounds_field, num_val) if expr is None else None
    if err is not None:
        if cell is not None:
            cell.set_error(err)
        if api is not None:
            api.show_status(err, "error")
        return None
    if cell is not None:
        cell.clear_error()
    return num_val, expr


def set_table_spinbox(
    table: QTableWidget,
    row: int,
    column: int,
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
    property_key: str | None = None,
    on_changed: Callable[[Any], None] | None = None,
    on_open_assistant: Callable[[str], None] | None = None,
    raw_callback: bool = False,
    allow_empty: bool = False,
    api: Any | None,
    label: str = "",
) -> ExpressionPropertyCell:
    """Place an ExpressionPropertyCell with fx assistant into a QTableWidget cell,
    showing ``expression``, a formula as the editors show it, or else ``value``.

    A cell that is there for ``property_key`` stays, with its focus and the text being
    typed in it.
    """
    from setuav_studio.ui.widget.table import ExpressionPropertyCell

    item = table.item(row, column)
    if item is not None:
        item.setText("")
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)

    if not label:
        col0_item = table.item(row, 0)
        label = col0_item.text() if col0_item else ""

    prop_k = property_key
    if not prop_k:
        item0 = table.item(row, 0)
        prop_k = str(item0.data(Qt.ItemDataRole.UserRole) or "") if item0 else ""

    on_changed_ref = (
        weakref.WeakMethod(on_changed)
        if callable(on_changed) and hasattr(on_changed, "__self__")
        else on_changed
    )

    def handle_cell_changed(new_text: str) -> None:
        clean = new_text.strip()
        cb = on_changed_ref() if isinstance(on_changed_ref, weakref.WeakMethod) else on_changed_ref
        if cb is None:
            return
        if raw_callback:
            cb(clean)
            return

        parsed = evaluate_table_cell_input(
            clean,
            api,
            cell=cell,
            label=label or prop_k,
            min_val=min_val,
            max_val=max_val,
        )
        if parsed is None:
            return
        cb(parsed[0])

    shown = table.cellWidget(row, column)
    if isinstance(shown, ExpressionPropertyCell) and prop_k and shown.field == prop_k:
        cell = shown
    else:
        cell = ExpressionPropertyCell(api=api, field=prop_k)
        table.setCellWidget(row, column, cell)
    cell.show_value(
        expression or value,
        handle_cell_changed if on_changed else None,
        on_open_assistant,
        label=label,
        decimals=decimals,
        quantity=quantity,
        unit=unit or suffix.strip(),
        allow_empty=allow_empty,
    )
    return cell
