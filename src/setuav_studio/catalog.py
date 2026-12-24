"""What plugins have to pick from, for scripts::

from setuav_studio.catalog import motors, screws

talon.wing_joint.lugs[0].fastener = screws.iso7046_m3
talon.propulsor.motor = motors.search("sunnysky x2216")[0]
"""

from __future__ import annotations

import functools
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from setuav_studio.units.measures import MEASURES, read

if TYPE_CHECKING:
    from setuav_studio.api import CatalogContribution


class Entry:
    """One of a catalog's, such as ``screws.iso7046_m3``, with what the catalog knows of it:
    the ``kv`` of a motor."""

    __slots__ = ("_catalog", "id", "title")

    def __init__(self, catalog: CatalogContribution, entry_id: str, title: str) -> None:
        self._catalog = catalog
        self.id = entry_id
        self.title = title

    @property
    def pick(self) -> str | None:
        """The operation that puts it in a component or record; None when a field takes its
        id."""
        return self._catalog.pick

    def __getattr__(self, key: str) -> Any:
        field = next((each for each in self._catalog.fields if each.key == key), None)
        if key.startswith("_") or field is None or self._catalog.values is None:
            raise AttributeError(f"{self.id} has no {key!r}; it has {', '.join(dir(self))}")
        value = self._catalog.values(self.id)[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return value
        return read(value, field.quantity if field.quantity in MEASURES else None)

    def __dir__(self) -> list[str]:
        return ["id", "title", *(field.key for field in self._catalog.fields)]

    def __repr__(self) -> str:
        return f"{self.id} ({self.title})"


class Catalog:
    """The entries of a catalog; going through it gives them all. ``search`` finds some, and
    those with a name are had by it: ``screws.iso7046_m3``."""

    def __init__(self, given: CatalogContribution) -> None:
        self._given = given

    def search(self, text: str) -> list[Entry]:
        """The entries that hold every word of ``text``: ``motors.search("sunnysky 2216")``."""
        return [Entry(self._given, *found) for found in self._given.search(text).items()]

    def __getattr__(self, name: str) -> Entry:
        given = self._given
        if name.startswith("_"):
            raise AttributeError(name)
        if not given.named:
            raise AttributeError(f"{given.name} are found with {given.name}.search(...)")
        entries = given.entries()
        if name not in entries:
            raise AttributeError(f"{name!r} is not one of {given.name}: {', '.join(entries)}")
        return Entry(given, name, entries[name])

    def __iter__(self) -> Iterator[Entry]:
        return iter(self.search(""))

    def __dir__(self) -> list[str]:
        return ["search", *(self._given.entries() if self._given.named else ())]

    def __repr__(self) -> str:
        return "\n".join(map(repr, self))


@functools.cache
def _catalogs() -> dict[str, Catalog]:
    from setuav_studio.operations import Session

    return {given.name: Catalog(given) for given in Session.headless().api.catalogs()}


def __getattr__(name: str) -> Catalog:
    if name.startswith("_"):  # What an import asks for: no reason to load the plugins.
        raise AttributeError(name)
    if name not in _catalogs():
        raise AttributeError(f"{name!r} is not one of {', '.join(_catalogs())}")
    return _catalogs()[name]


def __dir__() -> list[str]:
    return list(_catalogs())
