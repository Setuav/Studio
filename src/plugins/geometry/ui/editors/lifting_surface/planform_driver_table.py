"""A planform driver table: the lifting surface's eight values or a section's six,
driven by three checked values.

Each row is a value of the planform. Column 0 holds its name behind a check
box that makes it a driver; once the drivers are complete, and for a value
that sets the same thing as a driver, the box cannot be checked. Column 1 holds the value: an editable number
cell (number or formula) for a driver, a read-only one for a value
calculated from the drivers, so every value and unit lines up.

The table reports an edited driver as its value, formula and cell; the editor sets it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from plugins.geometry.ui.description import PLUGIN_ID
from setuav_studio.api import StudioEvents
from setuav_studio.ui.language import shown
from setuav_studio.ui.style.theme import table_row_height
from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input
from setuav_studio.ui.widget.table import ExpressionPropertyCell

from ....engine.lifting_surface_driver_solver import (
    PLANFORM_PARAM_KEYS,
    PLANFORM_PARAM_LABELS,
    PLANFORM_PARAM_UNITS,
)


class DriverPlanformTable(QTableWidget):
    """Planform values; checking a value's box makes it one of ``max_drivers`` drivers."""

    def __init__(
        self,
        active_drivers: list[str],
        on_driver_changed: Callable[[str, float, str | None, ExpressionPropertyCell], None],
        on_drivers_changed: Callable[[list[str]], None],
        api: Any,
        parent: QWidget | None = None,
        *,
        keys: tuple[str, ...] | list[str] = tuple(PLANFORM_PARAM_KEYS),
        labels: dict[str, str] = PLANFORM_PARAM_LABELS,
        units: dict[str, str] = PLANFORM_PARAM_UNITS,
        max_drivers: int = 3,
        dependent_groups: tuple[frozenset[str], ...] = (),
    ) -> None:
        """``dependent_groups`` holds groups of values that cannot all be drivers at once."""
        self._keys = tuple(keys)
        self._labels = {key: shown(label, PLUGIN_ID) for key, label in labels.items()}
        self._units = units
        self._max_drivers = max_drivers
        self._dependent_groups = dependent_groups
        super().__init__(len(self._keys), 2, parent)
        self._api = api
        self._active_drivers = list(active_drivers)
        self._on_driver_changed = on_driver_changed
        self._on_drivers_changed = on_drivers_changed
        self._driver_expressions: dict[str, str] = {}
        self._current_values: dict[str, float] = {}
        self._prefix = ""
        self._updating = False

        self._setup_ui()

    def _setup_ui(self) -> None:
        self.horizontalHeader().setVisible(False)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(table_row_height())
        self.setAlternatingRowColors(True)

        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setTabKeyNavigation(False)
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFixedHeight(table_row_height() * len(self._keys) + 2)

        for row, key in enumerate(self._keys):
            label_item = QTableWidgetItem(self._labels[key])
            label_item.setData(Qt.ItemDataRole.UserRole, key)
            self.setItem(row, 0, label_item)
        self.itemChanged.connect(self._on_item_changed)

        if self._api is not None and hasattr(self._api, "subscribe"):
            self._api.subscribe(StudioEvents.UNITS_CHANGED, self._on_units_changed)
        else:
            from setuav_studio.units import get_unit_manager

            get_unit_manager().units_changed.connect(self._on_units_changed)
            self.destroyed.connect(self._disconnect_units_changed)
        self._update_checkbox_states()

    def _disconnect_units_changed(self) -> None:
        try:
            from setuav_studio.units import get_unit_manager

            get_unit_manager().units_changed.disconnect(self._on_units_changed)
        except (RuntimeError, TypeError):
            pass

    def _on_units_changed(self, _payload: object = None) -> None:
        self._refresh_table_widgets()

    def set_parameters(
        self,
        values: dict[str, float],
        *,
        active_drivers: list[str],
        expressions: dict[str, str],
        prefix: str = "",
    ) -> None:
        """Show the planform values, the active drivers and the drivers' formulas.
        ``prefix`` leads to the values of a section, as ``"sections[0]."``."""
        self._prefix = prefix
        self._current_values = {key: values[key] for key in self._keys}
        self._active_drivers = list(active_drivers)
        self._driver_expressions = dict(expressions)
        self._refresh_table_widgets()

    def get_active_drivers(self) -> list[str]:
        return list(self._active_drivers)

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating or item.column() != 0:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        self._on_driver_toggled(key, item.checkState() == Qt.CheckState.Checked)

    def _on_driver_toggled(self, key: str, checked: bool) -> None:
        if self._updating:
            return

        if checked:
            if key in self._active_drivers:
                return
            if not self._can_check(key):
                self._update_checkbox_states()
                return
            self._active_drivers.append(key)
        else:
            if key not in self._active_drivers:
                return
            self._active_drivers.remove(key)

        self._refresh_table_widgets()
        self._on_drivers_changed(list(self._active_drivers))

    def _blocking_reason(self, key: str) -> str:
        """Why ``key`` cannot become a driver now; empty when it can."""
        if len(self._active_drivers) >= self._max_drivers:
            return self.tr("{count} values set the planform: uncheck one of them first.").format(
                count=self._max_drivers
            )
        active = set(self._active_drivers)
        for group in self._dependent_groups:
            if key in group and (group - {key}) <= active:
                others = self.tr(" and ").join(
                    self._labels[k] for k in self._keys if k in group and k != key
                )
                return self.tr("{values} already set this value: uncheck one first.").format(
                    values=others
                )
        return ""

    def _can_check(self, key: str) -> bool:
        return not self._blocking_reason(key)

    def _update_checkbox_states(self) -> None:
        """Check the drivers; a value that cannot become a driver cannot be checked."""
        was = self._updating
        self._updating = True
        try:
            for row, key in enumerate(self._keys):
                item = self.item(row, 0)
                if item is None:
                    continue
                is_active = key in self._active_drivers
                reason = "" if is_active else self._blocking_reason(key)
                flags = Qt.ItemFlag.ItemIsEnabled
                if not reason:
                    flags |= Qt.ItemFlag.ItemIsUserCheckable
                item.setFlags(flags)
                item.setCheckState(Qt.CheckState.Checked if is_active else Qt.CheckState.Unchecked)
                item.setToolTip(reason)
        finally:
            self._updating = was

    def _refresh_table_widgets(self) -> None:
        was = self._updating
        self._updating = True
        try:
            self._update_checkbox_states()
            from setuav_studio.units import get_quantity_for_unit

            for row, key in enumerate(self._keys):
                is_driver = key in self._active_drivers
                unit = self._units[key]
                val = self._current_values.get(key, 0.0)
                raw_expr = self._driver_expressions.get(key) if is_driver else None
                field = self._prefix + key
                cell = self.cellWidget(row, 1)
                if not isinstance(cell, ExpressionPropertyCell) or cell.field != field:
                    cell = ExpressionPropertyCell(api=self._api, parent=self, field=field)
                    self.setCellWidget(row, 1, cell)
                cell.show_value(
                    raw_expr or val,
                    (
                        (lambda s, k=key: self._on_expression_cell_changed(k, s))
                        if is_driver
                        else None
                    ),
                    label=self._labels[key],
                    decimals=3 if key in ("area", "taper_ratio", "aspect_ratio") else 2,
                    quantity=get_quantity_for_unit(unit),
                    unit=unit,
                )
                cell.setReadOnly(not is_driver)
        finally:
            self._updating = was

    def _on_expression_cell_changed(self, edited_key: str, text: str) -> None:
        if self._updating:
            return
        clean = text.strip()
        if not clean:
            return

        cell = self.cellWidget(self._keys.index(edited_key), 1)
        assert isinstance(cell, ExpressionPropertyCell)
        parsed = evaluate_table_cell_input(
            clean, self._api, cell=cell, label=self._labels[edited_key]
        )
        if parsed is None:
            return

        # The cell hands over typed numbers already converted to base units.
        num_val, expr_to_store = parsed
        self._on_driver_changed(edited_key, num_val, expr_to_store, cell)
