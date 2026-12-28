"""Editing the rows of table fields; their cells are fields, set as fields are."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from .contributions import TableParameterField
from .fields import FieldsAPI


class TablesAPI(FieldsAPI):
    """The rows of table fields. A table in a row of another is named by the row and
    its column, ``segments[2].sections``."""

    def add_row(self, item: dict[str, Any], key: str, index: int | None = None) -> int:
        """Add a row to the table field ``key`` of a component or record at ``index``,
        at the end when None, as its field makes it; return the row's index.

        @throws KeyError The item has no such field.
        @throws ValueError The field is no editable table, ``index`` is not a place in
            it, or it takes no more rows.
        """
        table, old = self._table(self._live_item(item), key)
        rows = list(old)
        at = len(rows) if index is None else index
        if not 0 <= at <= len(rows):
            raise ValueError(f"{table.label} has no place {at + 1} for a row")
        rows.insert(at, table.make_row(rows, at))
        self._write_rows(item, key, table, old, rows, f"Add {table.label} row")
        return at

    def duplicate_row(self, item: dict[str, Any], key: str, index: int) -> int:
        """Copy row ``index`` of the table field ``key``, with its formulas, to just
        after it, a unique column's value marked as a copy; return the copy's index.

        @throws KeyError The item has no such field.
        @throws ValueError The field is no editable table, has no such row, or takes
            no more rows.
        """
        table, old = self._table(self._live_item(item), key)
        rows = list(old)
        self._check_row(table, rows, index)
        copy = deepcopy(rows[index])
        for column in table.columns_of(copy):
            if column.unique:
                taken = {column.read(row) for row in rows}
                name = base = f"{column.read(copy)}-copy"
                number = 2
                while name in taken:
                    name, number = f"{base}-{number}", number + 1
                column.write(copy, name)
        rows.insert(index + 1, copy)
        self._write_rows(item, key, table, old, rows, f"Duplicate {table.label} row")
        return index + 1

    def move_row(self, item: dict[str, Any], key: str, index: int, to: int) -> None:
        """Move row ``index`` of the table field ``key`` to ``to``.

        @throws KeyError The item has no such field.
        @throws ValueError The field is no editable table, or has no row ``index`` or ``to``.
        """
        table, old = self._table(self._live_item(item), key)
        rows = list(old)
        self._check_row(table, rows, index)
        self._check_row(table, rows, to)
        rows.insert(to, rows.pop(index))
        self._write_rows(item, key, table, old, rows, f"Move {table.label} row")

    def remove_row(self, item: dict[str, Any], key: str, index: int) -> None:
        """Remove row ``index`` of the table field ``key``.

        @throws KeyError The item has no such field.
        @throws ValueError The field is no editable table, has no such row, or needs
            its rows.
        """
        table, old = self._table(self._live_item(item), key)
        rows = list(old)
        self._check_row(table, rows, index)
        rows.pop(index)
        self._write_rows(item, key, table, old, rows, f"Remove {table.label} row")

    def _table(
        self, item: Mapping[str, Any], key: str
    ) -> tuple[TableParameterField, list[dict[str, Any]]]:
        """The table field ``key`` and a copy of its rows."""
        table = self.field(item, key)
        if not isinstance(table, TableParameterField) or table.readonly:
            raise ValueError(f"{table.label} is no table whose rows can be edited")
        return table, deepcopy(list(self.get_field(item, key) or ()))

    def _write_rows(
        self,
        item: dict[str, Any],
        key: str,
        table: TableParameterField,
        old: list[dict[str, Any]],
        rows: list[dict[str, Any]],
        description: str,
    ) -> None:
        """Put ``rows`` in place of the ``old`` ones, some of them the same, and have
        formulas read those where they are now."""
        from setuav_studio.model.symbol import rewrite_row_indexes

        checked = table.check(rows)
        places = {id(row): index for index, row in enumerate(rows)}
        # A row that is gone is at None.
        moved = {
            index: places.get(id(row))
            for index, row in enumerate(old)
            if places.get(id(row)) != index
        }
        live = self._live_item(item)

        def apply_to(target: dict[str, Any]) -> None:
            self._keep_rows(target, key)
            table.write(self._field_base(target, table, create=True), deepcopy(checked))
            if moved and target is live and self._project is not None:
                rewrite_row_indexes(self._project.data, live, key, moved)

        self._edit_item(item, description, apply_to)

    @staticmethod
    def _check_row(table: TableParameterField, rows: list[dict[str, Any]], index: int) -> None:
        if not 0 <= index < len(rows):
            raise ValueError(f"{table.label} has no row {index + 1}")
