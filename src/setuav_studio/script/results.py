"""What an analysis gave, as a script reads it."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, overload

from setuav_studio.units.measures import MEASURES, read_in

if TYPE_CHECKING:
    from setuav_studio.operations import OperationError
    from setuav_studio.solver.results import SolverResult, TableColumn, TableDefinition


class Result:
    """What an analysis gave: its summary's values are its attributes, those of a
    quantity as measures (``result.stall_speed.km_h``), and :attr:`tables` has its
    tables. ``print(result)`` shows them all.

    A run of :func:`run_all` that failed has why in :attr:`error`, which reading
    anything else of it raises.
    """

    def __init__(self, result: SolverResult | None, error: OperationError | None = None) -> None:
        self._result = result
        self.error = error

    def _get(self) -> SolverResult:
        if self._result is None:
            assert self.error is not None
            raise self.error
        return self._result

    @property
    def tables(self) -> Tables:
        """The tables by name, such as ``result.tables.level_flight``."""
        return Tables(self._get().tables)

    @property
    def warnings(self) -> list[str]:
        """What keeps the result from being what it is taken for."""
        return self._get().warnings

    def __getattr__(self, key: str) -> Any:
        if key.startswith("_"):
            raise AttributeError(key)
        summary = self._get().summary
        item = summary.get(key)
        if item is None:
            raise AttributeError(f"The result has no {key!r}; it has {', '.join(summary)}")
        return read_in(item.value, item.quantity_id, item.unit)

    def __dir__(self) -> list[str]:
        summary = () if self._result is None else self._result.summary
        return ["error", "tables", "warnings", *summary]

    def __repr__(self) -> str:
        if self.error is not None:
            return f"Failed: {self.error}"
        lines = []
        for key, item in self._get().summary.items():
            unit = "" if item.quantity_id in MEASURES else item.unit
            lines.append(f"{key} = {getattr(self, key)!s} {unit}".rstrip())
        return "\n".join(lines)


class Tables:
    """The tables of a result, by name; going through it gives them all."""

    def __init__(self, tables: Mapping[str, TableDefinition]) -> None:
        self._tables = {key.replace("-", "_"): Table(table) for key, table in tables.items()}

    def __getattr__(self, name: str) -> Table:
        if name.startswith("_") or name not in self._tables:
            raise AttributeError(f"{name!r} is not one of {', '.join(self._tables)}")
        return self._tables[name]

    def __iter__(self) -> Iterator[Table]:
        return iter(self._tables.values())

    def __len__(self) -> int:
        return len(self._tables)

    def __dir__(self) -> list[str]:
        return list(self._tables)

    def __repr__(self) -> str:
        return "\n".join(f"{name}: {table!r}" for name, table in self._tables.items())


class Table(Sequence["Row"]):
    """The rows of a table; its columns are its attributes::

    for row in result.tables.level_flight:
        print(row.velocity.m_s, row.drag.N)
    """

    def __init__(self, table: TableDefinition) -> None:
        self._table = table

    def save(self, path: str | Path) -> None:
        """Write the table to the CSV file ``path``, its values as they were reckoned."""
        Path(path).write_text(self._table.to_csv(), encoding="utf-8", newline="")

    def _column(self, key: str) -> Column:
        column = self._table.get_column_def(key)
        if column is None:
            raise AttributeError(f"The table has no {key!r}; it has {', '.join(dir(self))}")
        return Column(column, self._table.get_column(key))

    def __getattr__(self, key: str) -> Column:
        if key.startswith("_"):
            raise AttributeError(key)
        return self._column(key)

    def __len__(self) -> int:
        return self._table.row_count()

    @overload
    def __getitem__(self, index: int) -> Row: ...
    @overload
    def __getitem__(self, index: slice) -> list[Row]: ...
    def __getitem__(self, index: int | slice) -> Row | list[Row]:
        if isinstance(index, slice):
            return [self[row] for row in range(*index.indices(len(self)))]
        return Row(self, range(len(self))[index])

    def __dir__(self) -> list[str]:
        return ["save", *(column.key for column in self._table.columns)]

    def __repr__(self) -> str:
        columns = ", ".join(column.key for column in self._table.columns)
        return f"{self._table.title}, {len(self)} rows of {columns}"


class Row:
    """A row of a table; its values are its attributes."""

    def __init__(self, table: Table, index: int) -> None:
        self._table = table
        self._index = index

    def __getattr__(self, key: str) -> Any:
        if key.startswith("_"):
            raise AttributeError(key)
        return self._table._column(key)[self._index]

    def __dir__(self) -> list[str]:
        return [column.key for column in self._table._table.columns]

    def __repr__(self) -> str:
        return ", ".join(f"{key} = {getattr(self, key)!s}" for key in dir(self))


class Column(Sequence[Any]):
    """The values of a table's column; those of a quantity are measures, and all of them
    are numbers in one of its units by its name: ``table.velocity.km_h``."""

    def __init__(self, column: TableColumn, values: list[Any]) -> None:
        self._column = column
        #: The values as numbers in :attr:`unit`.
        self.numbers = values

    @property
    def label(self) -> str:
        """The column's title with its unit, as the axis of a chart shows it."""
        return self._column.header_text() if self._column.unit else self._column.label

    @property
    def unit(self) -> str:
        """The unit of :attr:`numbers`."""
        return self._column.unit

    def __len__(self) -> int:
        return len(self.numbers)

    @overload
    def __getitem__(self, index: int) -> Any: ...
    @overload
    def __getitem__(self, index: slice) -> list[Any]: ...
    def __getitem__(self, index: int | slice) -> Any:
        if isinstance(index, slice):
            return [self[row] for row in range(*index.indices(len(self)))]
        return read_in(self.numbers[index], self._column.quantity_id, self._column.unit)

    def __getattr__(self, name: str) -> list[Any]:
        measure = MEASURES.get(self.__dict__["_column"].quantity_id or "")
        if measure is None or name not in measure.units():
            units = f"its units are {', '.join(measure.units())}" if measure else "it has no unit"
            raise AttributeError(f"The column has no {name!r}; {units}")
        return [None if value is None else getattr(value, name) for value in self]

    def __dir__(self) -> list[str]:
        measure = MEASURES.get(self._column.quantity_id or "")
        return ["label", "numbers", "unit", *(measure.units() if measure else ())]

    def __repr__(self) -> str:
        return f"{self.label}: {', '.join(map(str, self))}"


__all__ = ["Column", "Result", "Row", "Table", "Tables"]
