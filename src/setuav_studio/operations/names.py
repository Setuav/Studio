"""The names operations take: components and records by their formula names, fields
as ``<name>.<field>``, and anything by its id as ``#<id>``."""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from .errors import CONFLICT, INVALID_VALUE, NOT_FOUND, OperationError

if TYPE_CHECKING:
    from setuav_studio.api import ParameterField, StudioAPI
    from setuav_studio.solver import SolverConfig


@dataclass(frozen=True)
class Item:
    """A component or a record of the project, with the name formulas give it."""

    kind: Literal["component", "record"]
    id: str
    name: str
    data: dict[str, Any]


@dataclass(frozen=True)
class FieldRef:
    """A parameter field of a component or a record."""

    item: Item
    field: ParameterField

    @property
    def name(self) -> str:
        return f"{self.item.name}.{self.field.key}"


class Names:
    """The names of the open project's components and records, as formulas use them.

    A component is named by its formula symbol (``main_wing``) or its id with
    hyphens as underscores (``wing_1``); a record by its id so written. ``#<id>``
    names either by its stored id. A field is ``<name>.<field key>``, a table's cell
    ``<name>.<table>[<row>].<column>``, rows from 0.
    """

    def __init__(self, api: StudioAPI) -> None:
        from setuav_studio.model.symbol import build_component_symbol_map

        self._api = api
        project = api.project
        if project is None:
            from .errors import NO_PROJECT

            raise OperationError(NO_PROJECT, "No project is open")
        symbols = build_component_symbol_map(project.data)
        self._items: list[Item] = []
        self._by_name: dict[str, list[Item]] = {}
        self._by_id: dict[str, list[Item]] = {}
        for component in project.data.get("components") or ():
            if not isinstance(component, dict) or not component.get("id"):
                continue
            raw = str(component["id"])
            clean = raw.replace("-", "_")
            item = Item("component", raw, symbols.id_to_symbol.get(clean, clean), component)
            self._add(item, {item.name, clean})
        for record in project.records:
            if not record.get("id"):
                continue
            raw = str(record["id"])
            self._add(Item("record", raw, raw.replace("-", "_"), record), {raw.replace("-", "_")})

    def _add(self, item: Item, names: set[str]) -> None:
        self._items.append(item)
        self._by_id.setdefault(item.id, []).append(item)
        for name in names:
            self._by_name.setdefault(name, []).append(item)

    def items(self) -> list[Item]:
        """Every component and record, components first."""
        return list(self._items)

    def __contains__(self, name: str) -> bool:
        return name in self._by_name

    def item(self, name: str) -> Item:
        """The component or record ``name`` names.

        @throws OperationError ``not_found`` with the closest names, or
            ``conflict`` when it names two.
        """
        name = name.strip()
        if not name:
            raise OperationError(INVALID_VALUE, "An empty name names nothing")
        if name.startswith("#"):
            found = self._by_id.get(name[1:], [])
            if len(found) > 1:
                raise OperationError(
                    CONFLICT, f"A component and a record share the id {name[1:]!r}"
                )
            if not found:
                raise OperationError(
                    NOT_FOUND,
                    f"No component or record with id {name[1:]!r}",
                    closest=["#" + i for i in difflib.get_close_matches(name[1:], self._by_id)],
                )
            return found[0]
        matches = self._by_name.get(name, [])
        if len(matches) > 1:
            ids = ["#" + item.id for item in matches]
            hint = "use its id" if len(set(ids)) == len(ids) else "they share an id too"
            raise OperationError(CONFLICT, f"{name!r} names more than one thing; {hint}", ids=ids)
        if not matches:
            raise OperationError(
                NOT_FOUND,
                f"No component or record named {name!r}",
                closest=difflib.get_close_matches(name, [item.name for item in self._items]),
            )
        return matches[0]

    def component(self, name: str) -> Item:
        """The component ``name`` names.

        @throws OperationError as :meth:`item`, or ``invalid_value`` for a record.
        """
        item = self.item(name)
        if item.kind != "component":
            raise OperationError(INVALID_VALUE, f"{item.name} is a record, not a component")
        return item

    def analysis(self, name: str) -> SolverConfig:
        """The analysis ``name`` names: its name as shown, or ``#<config id>``.

        @throws OperationError ``not_found`` with the closest names.
        """
        configs = list(self._api.get_solver_configs().values())
        name = name.strip()
        if name.startswith("#"):
            found = next((c for c in configs if c.config_id == name[1:]), None)
        else:
            found = next((c for c in configs if c.name == name), None)
        if found is None:
            raise OperationError(
                NOT_FOUND,
                f"No analysis named {name!r}",
                closest=difflib.get_close_matches(name, [c.name for c in configs]),
            )
        return found

    def output(self, name: str) -> str:
        """The id of the output ``name`` names: its name as shown, or ``#<id>``.

        @throws OperationError ``not_found`` with the closest names.
        """
        outputs = self._api.outputs()
        name = name.strip()
        if name.startswith("#") and name[1:] in outputs:
            return name[1:]
        names = {str(output.get("name")): output_id for output_id, output in outputs.items()}
        if name not in names:
            raise OperationError(
                NOT_FOUND,
                f"No output named {name!r}",
                closest=difflib.get_close_matches(name, names),
            )
        return names[name]

    def solver(self, name: str) -> str:
        """The id of the kind of analysis ``name`` names: its id, or its last words
        when no other ends in them (``level_flight``, ``propulsion.operating_point``).

        @throws OperationError ``not_found`` with the closest ids, or ``conflict``
            when it names two.
        """
        ids = [
            solver_id
            for solver_id in self._api.solver_ids()
            if (cls := self._api.get_solver_class(solver_id)) and cls.KIND == "analysis"
        ]
        found = [i for i in ids if i == name] or [i for i in ids if i.endswith(f".{name}")]
        if len(found) > 1:
            raise OperationError(
                CONFLICT, f"{name!r} names more than one analysis: {', '.join(found)}", ids=found
            )
        if not found:
            by_last_word = {i.split(".")[-1]: i for i in ids}
            close = difflib.get_close_matches(name.split(".")[-1], by_last_word)
            raise OperationError(
                NOT_FOUND, f"No analysis named {name!r}", closest=[by_last_word[c] for c in close]
            )
        return found[0]

    def field(self, name: str) -> FieldRef:
        """The field ``<item name>.<field key>`` names.

        @throws OperationError ``not_found`` with the item's field keys.
        """
        head, dot, key = name.strip().partition(".")
        if not dot or not key:
            raise OperationError(INVALID_VALUE, f"{name!r} names no field; write <name>.<field>")
        item = self.item(head)
        try:
            return FieldRef(item, self._api.field(item.data, key))
        except KeyError as error:
            raise OperationError(
                NOT_FOUND,
                f"{item.name} has no field {key!r}",
                closest=difflib.get_close_matches(key, keys := self._keys_beside(item, key)),
                fields=keys,
            ) from error
        except ValueError as error:
            raise OperationError(NOT_FOUND, f"{item.name}: {error}") from error

    def _keys_beside(self, item: Item, key: str) -> list[str]:
        """The keys ``key`` could have meant: the cells of the table row it is in, else
        the item's fields."""
        place, _, _ = key.rpartition("].")
        table, _, row = place.rpartition("[")
        if table and row.isdigit():
            try:
                return [cell.key for cell in self._api.row_fields(item.data, table, int(row))]
            except (KeyError, ValueError):
                pass
        return [field.key for field in self._api.fields(item.data)]


__all__ = ["FieldRef", "Item", "Names"]
