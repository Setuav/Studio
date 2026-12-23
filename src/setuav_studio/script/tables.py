"""Tables as scripts read and make them."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from numbers import Real
from pathlib import Path
from typing import Any, overload

from setuav_studio.solver.results import TableColumn, TableDefinition
from setuav_studio.units.measures import MEASURES, Measure, number_of, read_in
from setuav_studio.units.quantities import QUANTITIES


class Tables:
    """The tables of a result, by name; going through it gives them all."""

    def __init__(self, tables: Mapping[str, TableDefinition]) -> None:
        self._tables = {key.replace("-", "_"): Table._of(table) for key, table in tables.items()}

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

    A script makes one of its own with a title and columns, each the values that stand
    under its name, or a :class:`Column` with a title of its own::

        Table("Spans", span=Column("Wing span", spans), mass=masses)

    @throws ValueError Its columns are not of one length.
    """

    def __init__(self, title: str, /, **columns: Column | Iterable[Any]) -> None:
        given = {
            key: values if isinstance(values, Column) else Column(key, values)
            for key, values in columns.items()
        }
        lengths = {len(column) for column in given.values()}
        if len(lengths) > 1:
            each = ", ".join(f"{key} {len(column)}" for key, column in given.items())
            raise ValueError(f"The columns of {title!r} differ in length: {each}")
        self._table = TableDefinition(
            title,
            title,
            [replace(column._column, key=key) for key, column in given.items()],
            {key: list(column.numbers) for key, column in given.items()},
        )

    @classmethod
    def _of(cls, table: TableDefinition) -> Table:
        """The table of a result."""
        made = cls.__new__(cls)
        made._table = table
        return made

    def to_csv(self, path: str | Path) -> None:
        """Write the table to the CSV file ``path``, its values as they were reckoned."""
        Path(path).write_text(self._table.to_csv(), encoding="utf-8", newline="")

    def _column(self, key: str) -> Column:
        column = self._table.get_column_def(key)
        if column is None:
            raise AttributeError(f"The table has no {key!r}; it has {', '.join(dir(self))}")
        return Column._of(column, self._table.get_column(key), self._table)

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
        return ["to_csv", *(column.key for column in self._table.columns)]

    def __repr__(self) -> str:
        columns = ", ".join(column.key for column in self._table.columns)
        return f"{self._table.title}, {len(self)} rows of {columns}"


def _measured(title: str, values: list[Any]) -> tuple[TableColumn, list[Any]]:
    """The column ``title`` of ``values``, and them as it keeps them."""
    quantity = next((value.quantity for value in values if isinstance(value, Measure)), None)
    if quantity is None:
        plain = [number_of(value) if _is_number(value) else value for value in values]
        return TableColumn(title, title), plain
    if quantity not in MEASURES:
        raise TypeError(f"{title} has values of a quantity Studio has no unit for")
    definition = QUANTITIES[quantity]
    numbers = []
    for value in values:
        if isinstance(value, Measure):
            numbers.append(value.kept_as(quantity, title)[0])
        elif value is None or _is_number(value):
            numbers.append(value if value is None else number_of(value))
        else:
            raise TypeError(f"{title} takes {MEASURES[quantity].__name__}, not {value!r}")
    unit = definition.units[definition.base_unit_id].symbol
    return TableColumn(title, title, unit, quantity), numbers


def _is_number(value: Any) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool)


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
    are numbers in one of its units by its name: ``table.velocity.km_h``.

    A script gives one to a :class:`Table` with the title the column is shown by. Its
    values are of one quantity, or plain; an empty one is None.

    @throws TypeError The values are not of one quantity.
    """

    def __init__(self, title: str, values: Iterable[Any], /) -> None:
        self._column, self.numbers = _measured(title, list(values))
        self._table: TableDefinition | None = None

    @classmethod
    def _of(cls, column: TableColumn, numbers: list[Any], table: TableDefinition) -> Column:
        """The column of ``table``."""
        made = cls.__new__(cls)
        made._column = column
        #: The values as numbers in :attr:`unit`.
        made.numbers = numbers
        made._table = table
        return made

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


__all__ = ["Column", "Row", "Table", "Tables"]
