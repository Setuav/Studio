"""Searching the catalogs of plugins, such as motors and screws."""

from __future__ import annotations

from itertools import islice
from typing import TYPE_CHECKING, Any

from setuav_studio.api.contributions import OperationContribution

from ..errors import NOT_FOUND, OperationError
from .component import _text

if TYPE_CHECKING:
    from ..session import Session

# The most a search gives; a catalog may have thousands.
_LIMIT = 500


def _search(session: Session, inputs: dict[str, Any]) -> list[dict[str, Any]]:
    catalogs = {each.name: each for each in session.api.catalogs()}
    catalog = catalogs.get(inputs["catalog"])
    if catalog is None:
        raise OperationError(
            NOT_FOUND, f"No catalog {inputs['catalog']!r}", catalogs=list(catalogs)
        )
    return [
        {"id": entry, "title": title, **(catalog.values(entry) if catalog.values else {})}
        for entry, title in islice(catalog.search(inputs["query"] or "").items(), _LIMIT)
    ]


OPERATIONS = (
    OperationContribution(
        "catalog.search",
        "Search Catalog",
        f"The first {_LIMIT} entries of `catalog` (motors, propellers, screws, ...) whose id and "
        "title hold every word of `query`, each with its id, its title and its values.",
        _search,
        inputs=(_text("catalog", "Catalog"), _text("query", "Search", optional=True)),
    ),
)

__all__ = ["OPERATIONS"]
