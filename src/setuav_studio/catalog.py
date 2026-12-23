"""What plugins have to pick from, by name, for scripts::

from setuav_studio.catalog import screws

talon.wing_joint.lugs[0].fastener = screws.iso7046_m3
"""

from __future__ import annotations

import functools
from collections.abc import Iterator
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from setuav_studio.api import CatalogContribution


class Entry:
    """One of a catalog's, such as ``screws.iso7046_m3``."""

    __slots__ = ("id", "pick", "title")

    def __init__(self, entry_id: str, title: str, pick: str) -> None:
        self.id = entry_id
        self.title = title
        #: The operation that puts it in a record.
        self.pick = pick

    def __repr__(self) -> str:
        return f"{self.id} ({self.title})"


class Catalog:
    """The entries of a catalog, by name; going through it gives them all."""

    def __init__(self, given: CatalogContribution) -> None:
        self._name = given.name
        self._entries = {
            entry_id: Entry(entry_id, title, given.pick)
            for entry_id, title in given.entries().items()
        }

    def __getattr__(self, name: str) -> Entry:
        if name.startswith("_") or name not in self._entries:
            raise AttributeError(f"{name!r} is not one of {self._name}: {', '.join(self._entries)}")
        return self._entries[name]

    def __iter__(self) -> Iterator[Entry]:
        return iter(self._entries.values())

    def __dir__(self) -> list[str]:
        return list(self._entries)

    def __repr__(self) -> str:
        return "\n".join(map(repr, self))


@functools.cache
def _catalogs() -> dict[str, Catalog]:
    from setuav_studio.operations import Session

    return {given.name: Catalog(given) for given in Session.headless().api.catalogs()}


def __getattr__(name: str) -> Catalog:
    if name.startswith("_") or name not in _catalogs():
        raise AttributeError(f"{name!r} is not one of {', '.join(_catalogs())}")
    return _catalogs()[name]


def __dir__() -> list[str]:
    return list(_catalogs())
