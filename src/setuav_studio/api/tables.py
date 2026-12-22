"""Editing the rows and cells of table fields."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from .contributions import ParameterField, TableParameterField
from .fields import FieldsAPI


@dataclasses.dataclass
class _Rows:
    """The rows of a table to edit, in a copy of the rows of the field holding them:
    ``top`` with ``top_rows``, the table itself when it is no table in a row."""

    top: TableParameterField
    top_rows: list[dict[str, Any]]
    field: TableParameterField
    rows: list[dict[str, Any]]


class TablesAPI(FieldsAPI):
    """The rows and cells of table fields."""

    def add_row(self, item: dict[str, Any], key: str, index: int | None = None) -> int:
        """Add a row to the table field ``key`` of a component or record at ``index``,
        at the end when None, as its field makes it; return the row's index.

        @throws KeyError The item has no such field.
        @throws ValueError The field is no editable table, ``index`` is not a place in
            it, or it takes no more rows.
        """
        table = self._table_rows(self._live_item(item), key)
        field, rows = table.field, table.rows
        at = len(rows) if index is None else index
        if not 0 <= at <= len(rows):
            raise ValueError(f"{field.label} has no place {at + 1} for a row")
        rows.insert(at, field.make_row(rows, at))
        self._write_rows(item, table, f"Add {field.label} row")
        return at

    def duplicate_row(self, item: dict[str, Any], key: str, index: int) -> int:
        """Copy row ``index`` of the table field ``key``, with its formulas, to just
        after it, a unique column's value marked as a copy; return the copy's index.

        @throws KeyError The item has no such field.
        @throws ValueError The field is no editable table, has no such row, or takes
            no more rows.
        """
        table = self._table_rows(self._live_item(item), key)
        field, rows = table.field, table.rows
        self._check_row(field, rows, index)
        copy = deepcopy(rows[index])
        for column in field.columns_of(copy):
            if column.unique:
                taken = {column.read(row) for row in rows}
                name = base = f"{column.read(copy)}-copy"
                number = 2
                while name in taken:
                    name, number = f"{base}-{number}", number + 1
                column.write(copy, name)
        rows.insert(index + 1, copy)
        self._write_rows(item, table, f"Duplicate {field.label} row")
        return index + 1

    def move_row(self, item: dict[str, Any], key: str, index: int, to: int) -> None:
        """Move row ``index`` of the table field ``key`` to ``to``.

        @throws KeyError The item has no such field.
        @throws ValueError The field is no editable table, or has no row ``index`` or ``to``.
        """
        table = self._table_rows(self._live_item(item), key)
        field, rows = table.field, table.rows
        self._check_row(field, rows, index)
        self._check_row(field, rows, to)
        rows.insert(to, rows.pop(index))
        self._write_rows(item, table, f"Move {field.label} row")

    def remove_row(self, item: dict[str, Any], key: str, index: int) -> None:
        """Remove row ``index`` of the table field ``key``.

        @throws KeyError The item has no such field.
        @throws ValueError The field is no editable table, has no such row, or needs
            its rows.
        """
        table = self._table_rows(self._live_item(item), key)
        field, rows = table.field, table.rows
        self._check_row(field, rows, index)
        rows.pop(index)
        self._write_rows(item, table, f"Remove {field.label} row")

    def get_cell(self, item: Mapping[str, Any], key: str, index: int, column: str) -> Any:
        """The value of ``column`` of row ``index`` of the table field ``key``: measured
        when the column measures it, else as it is kept.

        @throws KeyError The item has no such field, or the row no such column.
        @throws ValueError The field is no editable table or has no such row.
        """
        table = self._table_rows(item, key)
        cell = self._column(table.field, table.rows, index, column)
        if cell.measure is not None:
            return cell.measure(table.rows[index], self._components_by_id())
        return cell.read(table.rows[index])

    def set_cell(
        self,
        item: dict[str, Any],
        key: str,
        index: int,
        column: str,
        value: Any = None,
        *,
        formula: str | None = None,
    ) -> None:
        """Set ``column`` of row ``index`` of the table field ``key`` to ``value``, or to
        the ``formula`` it is evaluated from, as ``set_field`` sets a field: a column
        that changes other data of the row too puts a value in with its
        ``apply(row, value, components)``.

        @throws KeyError The item has no such field, or the table no such column.
        @throws ValueError The field is no editable table, has no such row, the
            column is read-only or does not take the value, or the formula does not
            evaluate to a number.
        """
        table = self._table_rows(self._live_item(item), key)
        field, rows = table.field, table.rows
        cell = self._column(field, rows, index, column)
        if cell.readonly or (formula is None and cell.measure is not None and cell.apply is None):
            raise ValueError(f"{field.label} {cell.label} is read-only")
        if formula is None:
            value = cell.check(value)
        else:
            formula, value = self._field_formula_value(cell, formula)
        row = rows[index]
        cell.put(row, row, value, formula, self._components_by_id())
        if cell.unique:
            # Only the row set must differ: one kept from before is set right a row
            # at a time.
            name, kept = cell.label or cell.key, cell.read(row)
            if kept in (None, ""):
                raise ValueError(f"{field.label} row {index + 1}: {name} cannot be empty")
            if any(cell.read(other) == kept for other in rows if other is not row):
                raise ValueError(f"{field.label} has another row with the {name} {kept!r}")

        def apply_to(target: dict[str, Any]) -> None:
            table.top.write(self._field_base(target, table.top, create=True), table.top_rows)

        self._edit_item(item, f"Set {field.label} {cell.label}", apply_to)

    def cell_formula(
        self, item: Mapping[str, Any], key: str, index: int, column: str
    ) -> str | None:
        """The formula of ``column`` of row ``index`` of the table field ``key``, with
        formula symbols; None when it holds a value.

        @throws KeyError The item has no such field, or the row no such column.
        @throws ValueError The field is no editable table or has no such row.
        """
        from setuav_studio.model.expression import get_expression
        from setuav_studio.model.symbol import build_component_symbol_map

        table = self._table_rows(item, key)
        cell = self._column(table.field, table.rows, index, column)
        node = cell.container(table.rows[index])
        formula = get_expression(node, cell.location[-1]) if isinstance(node, dict) else None
        if formula is None or self._project is None:
            return formula
        return build_component_symbol_map(self._project.data).to_display(formula)

    def _table_rows(self, item: Mapping[str, Any], key: str) -> _Rows:
        """The rows of the table field ``key``, a copy to edit; ``key`` names a table
        in a row of another as ``"segments.2.sections"``: column ``sections`` of row
        2 of ``segments``."""
        name, *steps = key.split(".")
        top = self._field(item, name)
        if not isinstance(top, TableParameterField) or top.readonly:
            raise ValueError(f"{top.label} is no table whose rows can be edited")
        top_rows: list[dict[str, Any]] = deepcopy(list(top.read(self._field_base(item, top)) or ()))
        if len(steps) % 2:
            raise KeyError(f"{key!r} names no table: give a row and a column after {name!r}")
        field: TableParameterField = top
        rows: list[dict[str, Any]] = top_rows
        for at, column in zip(steps[::2], steps[1::2], strict=True):
            if not at.isdigit():
                raise KeyError(f"{key!r} names no table: {at!r} is no row")
            row = rows[int(at)] if int(at) < len(rows) else None
            if row is None:
                raise ValueError(f"{field.label} has no row {int(at) + 1}")
            inner = next((c for c in field.columns_of(row) if c.key == column), None)
            if not isinstance(inner, TableParameterField) or inner.readonly:
                raise ValueError(f"{field.label} {column!r} is no table whose rows can be edited")
            if not isinstance(inner.read(row), list):
                inner.write(row, [deepcopy(r) for r in inner.default or ()])
            field, rows = inner, inner.read(row)
        return _Rows(top, top_rows, field, rows)

    def _write_rows(self, item: dict[str, Any], table: _Rows, description: str) -> None:
        table.rows[:] = table.field.check(table.rows)
        checked = table.top.check(table.top_rows)

        def apply_to(target: dict[str, Any]) -> None:
            table.top.write(self._field_base(target, table.top, create=True), deepcopy(checked))

        self._edit_item(item, description, apply_to)

    @staticmethod
    def _check_row(field: TableParameterField, rows: list[dict[str, Any]], index: int) -> None:
        if not 0 <= index < len(rows):
            raise ValueError(f"{field.label} has no row {index + 1}")

    def _column(
        self, field: TableParameterField, rows: list[dict[str, Any]], index: int, column: str
    ) -> ParameterField:
        self._check_row(field, rows, index)
        cell = next((c for c in field.columns_of(rows[index]) if c.key == column), None)
        if cell is None:
            raise KeyError(f"{field.label} row {index + 1} has no column {column!r}")
        return cell
