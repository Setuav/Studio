"""Shapes kept from one edit to the next: a builder runs again only for new input."""

from __future__ import annotations

import json
from collections.abc import Callable, Hashable
from functools import wraps
from inspect import signature
from threading import Lock
from typing import Generic, ParamSpec, TypeVar, cast

_P = ParamSpec("_P")
_R = TypeVar("_R")

# An edit asks for each shape in use again, within fewer calls than this. Counting calls
# instead of shapes drops the outdated ones soon: a detailed fuselage takes a few MB.
_CALLS = 100


class RecentResults(Generic[_R]):
    """The results asked for within the last calls, by key."""

    def __init__(self) -> None:
        self._lock = Lock()  # Analyses ask from other threads.
        self._call = 0
        self._results: dict[Hashable, tuple[int, _R]] = {}  # The latest asked for last.

    def get(self, key: Hashable, build: Callable[[], _R]) -> _R:
        """The result kept for ``key``, or the one ``build`` gives now."""
        with self._lock:
            self._call += 1
            found = self._results.pop(key, None)
            if found is not None:
                self._results[key] = (self._call, found[1])
            while self._results:
                oldest = next(iter(self._results))
                if self._results[oldest][0] > self._call - _CALLS:
                    break
                del self._results[oldest]
        if found is not None:
            return found[1]
        result = build()
        with self._lock:
            self._results.pop(key, None)
            self._results[key] = (self._call, result)
        return result


def kept_shape(*fields: str) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    """Keep what a shape builder returns and give it again for equal arguments.

    The arguments are JSON data. Of a component among them the builder gets only
    ``fields``, so that a change to any other, such as its name or mass, builds nothing
    again. The builder works on a copy made from what the arguments are compared by:
    it cannot depend on anything else. Its result is shared, so it must be immutable.
    """

    def keep(build: Callable[_P, _R]) -> Callable[_P, _R]:
        parameters = signature(build)
        results = RecentResults[_R]()

        def needed(value: object) -> object:
            if isinstance(value, dict) and "parameters" in value:
                return {field: value[field] for field in fields if field in value}
            return value

        @wraps(build)
        def kept(*args: _P.args, **kwargs: _P.kwargs) -> _R:
            # The same call, however its arguments were written.
            given = parameters.bind(*args, **kwargs)
            given.apply_defaults()
            text = json.dumps(
                {name: needed(value) for name, value in given.arguments.items()}, sort_keys=True
            )
            return results.get(text, lambda: cast(Callable[..., _R], build)(**json.loads(text)))

        return kept

    return keep
