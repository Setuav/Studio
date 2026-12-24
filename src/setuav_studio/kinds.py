"""What scripts add to a project by setting a name to it: components, records and
analyses, each a class named by the end of its id, with the choices of its fields::

    talon.rear_tube = Spar(attach_to=talon.v_tail, sweep_mode=Spar.sweep_mode.follow_chord)
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from typing import TYPE_CHECKING, Any, ClassVar, cast

if TYPE_CHECKING:
    from setuav_studio.api import ParameterField, StudioAPI


class Choice:
    """One of the values a field chooses between, such as ``Spar.sweep_mode.follow_chord``."""

    __slots__ = ("name", "value")

    def __init__(self, name: str, value: str) -> None:
        self.name = name
        self.value = value

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Choice) and other.value == self.value

    def __hash__(self) -> int:
        return hash(self.value)

    def __repr__(self) -> str:
        return self.name


def _choice_name(value: str, label: str) -> str:
    from setuav_studio.model.symbol import slugify_identifier

    signs = {"+": "plus ", "-": "minus "}
    return slugify_identifier(signs.get(value[:1], value[:1]) + value[1:] or label)


class Choices:
    """The values a field chooses between, by name; going through it gives them all."""

    def __init__(self, options: Iterable[Any]) -> None:
        pairs = [option if isinstance(option, tuple) else (option, option) for option in options]
        self._by_name = {
            (name := _choice_name(value, str(label))): Choice(name, value) for value, label in pairs
        }

    def of(self, value: Any) -> Choice | None:
        """The choice kept as ``value``."""
        return next((choice for choice in self if choice.value == value), None)

    def merged(self, other: Choices) -> Choices:
        both = Choices(())
        both._by_name = {**self._by_name, **other._by_name}
        return both

    def __iter__(self) -> Iterator[Choice]:
        return iter(self._by_name.values())

    def __getattr__(self, name: str) -> Choice:
        if name.startswith("_") or name not in self._by_name:
            raise AttributeError(f"{name!r} is not one of {', '.join(self._by_name)}")
        return self._by_name[name]

    def __dir__(self) -> list[str]:
        return list(self._by_name)

    def __repr__(self) -> str:
        return ", ".join(self._by_name)


def choices_of(field: ParameterField) -> Choices | None:
    """The choices of a field that keeps one, or a list of them, as text; numbers and
    flags are given as they are."""
    return Choices(field.options) if field.options and field.field_type in (str, list) else None


class _Group:
    """The fields of a group or a table's rows that have choices, by name."""


def _add_choices(place: Any, fields: Iterable[ParameterField]) -> None:
    """Give ``place`` the choices of ``fields``, by the names of the fields; those of
    a group and of a table's rows under its name."""
    from setuav_studio.api import TableParameterField

    for field in fields:
        *groups, key = field.key.split(".")
        choices = choices_of(field)
        if choices is None and not isinstance(field, TableParameterField):
            continue
        inner = place
        for group in groups:
            if not isinstance(vars(inner).get(group), _Group):
                setattr(inner, group, _Group())
            inner = vars(inner)[group]
        if isinstance(field, TableParameterField):
            rows = vars(inner).get(key) or _Group()
            _add_choices(rows, field.columns)
            if vars(rows):
                setattr(inner, key, rows)
        elif choices is not None:
            known = vars(inner).get(key)
            setattr(inner, key, known.merged(choices) if known is not None else choices)


class Kind:
    """Something to add to a project, with its fields set to ``fields`` and the others
    as Studio's own editors start them. Studio shows it by ``name``, or by the name it is
    added as when it has none."""

    type_id: ClassVar[str]
    #: The fields one may have, whatever it is set to.
    known_fields: ClassVar[tuple[ParameterField, ...]]

    def __init__(self, *, name: str | None = None, **fields: Any) -> None:
        self.name = name
        self.fields = fields

    def __repr__(self) -> str:
        fields = ", ".join(f"{key}={value!r}" for key, value in self.fields.items())
        return f"{type(self).__name__}({fields})"


class Component(Kind):
    """A component to add to a project. It is made as Studio's toolbar makes one of its
    type, attached to ``attach_to`` or where its type puts it."""

    def __init__(self, *, attach_to: Any = None, name: str | None = None, **fields: Any) -> None:
        super().__init__(name=name, **fields)
        self.attach_to = attach_to


class Record(Kind):
    """Data of a plugin to add to a project, about the component ``attach_to``; one
    about the project as a whole has none."""

    def __init__(self, *, attach_to: Any = None, name: str | None = None, **fields: Any) -> None:
        super().__init__(name=name, **fields)
        self.attach_to = attach_to


class Analysis(Kind):
    """An analysis to add to a project, with the fields not given at their defaults for
    that project.

    @throws AttributeError It has no field of a name given.
    """

    def __init__(self, *, name: str | None = None, **fields: Any) -> None:
        known = [field.key for field in self.known_fields]
        for key in fields:
            if key not in known:
                closest = difflib.get_close_matches(key, known)
                hint = f"did you mean {' or '.join(closest)}?" if closest else ""
                hint = hint or f"it has {', '.join(known)}"
                raise AttributeError(f"{type(self).__name__} has no field {key!r}; {hint}")
        super().__init__(name=name, **fields)


def class_name(words: str) -> str:
    """``tip-cap`` and ``level_flight`` as a class is named: ``TipCap``, ``LevelFlight``."""
    return "".join(word[:1].upper() + word[1:] for word in re.split(r"[\W_]+", words))


def kind[K: Kind](
    base: type[K], name: str, type_id: str, about: str, fields: Iterable[ParameterField]
) -> type[K]:
    """The class ``name`` of the type ``type_id``, with the choices of ``fields``."""
    known: dict[str, ParameterField] = {}
    fields = tuple(fields)
    for field in fields:
        known.setdefault(field.key, field)
    own = {"type_id": type_id, "__doc__": about, "known_fields": tuple(known.values())}
    made = cast("type[K]", type(name, (base,), own))
    _add_choices(made, fields)
    return made


class Kinds[K: Kind]:
    """The kinds a module of scripts gives by name, found when first asked for."""

    def __init__(self, module: str, find: Callable[[StudioAPI], Iterable[type[K]]]) -> None:
        self._module = module
        self._find = find
        self._found: dict[str, list[type[K]]] | None = None

    def _by_name(self) -> dict[str, list[type[K]]]:
        if self._found is None:
            from setuav_studio.operations import Session

            self._found = self._of(Session.headless().api)
        return self._found

    def _of(self, api: StudioAPI) -> dict[str, list[type[K]]]:
        kinds: dict[str, list[type[K]]] = {}
        for found in self._find(api):
            found.__module__ = self._module
            kinds.setdefault(found.__name__, []).append(found)
        return kinds

    def of(self, api: StudioAPI) -> Mapping[str, type[K]]:
        """The kinds of the plugins ``api`` has, by the names that are one kind's."""
        return {name: found[0] for name, found in self._of(api).items() if len(found) == 1}

    def names(self) -> list[str]:
        return sorted(self._by_name())

    def get(self, name: str) -> type[K]:
        """The kind ``name``.

        @throws AttributeError None has the name, or the types of two plugins have.
        """
        if name.startswith("_"):
            raise AttributeError(name)
        found = self._by_name().get(name, [])
        if len(found) == 1:
            return found[0]
        ids = " and ".join(each.type_id for each in found)
        reason = f"is the name of {ids}" if found else f"is not one of {', '.join(self.names())}"
        raise AttributeError(f"{name!r} {reason}")


__all__ = [
    "Analysis",
    "Choice",
    "Choices",
    "Component",
    "Kind",
    "Kinds",
    "Record",
    "choices_of",
    "class_name",
    "kind",
]
