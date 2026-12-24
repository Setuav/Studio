"""A project a script works on."""

from __future__ import annotations

import warnings
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from setuav_studio.formula import Formula
from setuav_studio.kinds import Analysis, Component, Kind, Record
from setuav_studio.model.constraint import CONSTRAINT_TYPE
from setuav_studio.units.measures import (
    Length,
    Mass,
    Measure,
    Number,
    Source,
    number_of,
    read,
)

from .items import AnalysisItem, ConstraintItem, Item
from .outputs import Output

if TYPE_CHECKING:
    from setuav_studio.api.problem import Problem
    from setuav_studio.operations import Session
    from setuav_studio.project import ProjectDocument

#: What a copy of a project leaves behind: results are of the design they ran on.
_RESULTS = ("solver_results", "outputs", "script_results")


class Point(NamedTuple):
    """A place in the vehicle's frame."""

    x: Length
    y: Length
    z: Length

    def __repr__(self) -> str:
        return f"x = {self.x:.1f}, y = {self.y:.1f}, z = {self.z:.1f}"


class Project:
    """A project a script works on; as many are open at once as it needs.

    What it has is its attributes: components, records and constants by the names
    formulas use, and analyses by theirs, ``Level Flight`` as ``level_flight``. The
    fields of one are that one's: ``project.main_wing.span = Length.m(1.2)``.

    A name the project has not is added by what it is set to: a class of
    ``setuav_studio.components``, ``records`` or ``analyses`` adds one of those, a
    measure, a :class:`Number` or a :class:`Formula` a constant. Set to a bare number it
    is an error, as a name that is mistyped is. ``del project.fin`` removes what has
    the name.
    """

    session: Session

    def __init__(self, session: Session) -> None:
        object.__setattr__(self, "session", session)

    @classmethod
    def active(cls) -> Project:
        """The project the script is run on: the one open in Studio, or the one given to
        ``setuav-studio script``.

        @throws RuntimeError The script was not run on a project.
        """
        from .active import active

        return active().project

    @classmethod
    def open(cls, path: str | Path) -> Project:
        """The project of the ``.suav`` file at ``path``."""
        from setuav_studio.operations import Session

        project = cls(Session.headless())
        info = project.session.run("project.open", path=str(path))
        for issue in filter(None, (*info["plugin_issues"], info["format_warning"])):
            warnings.warn(issue, stacklevel=2)
        project.document.output_files.defer()
        return project

    @classmethod
    def of(cls, path: Path, data: dict[str, Any], *, untitled: bool = True) -> Project:
        """A project of ``data``, named as ``path``, which is not its file yet when it is
        ``untitled``."""
        from setuav_studio.operations import Session
        from setuav_studio.project import ProjectDocument

        project = cls(Session.headless())
        document = ProjectDocument(path=path, data=data, modified=True, untitled=untitled)
        project.session.api._host.set_project(document)
        return project

    @property
    def document(self) -> ProjectDocument:
        return self.session.require_project()

    def copy(self) -> Project:
        """A project of its own with this one's design and analyses, without their
        results and the outputs. It has no file until it is saved to one."""
        return self.of(self.document.path, self.design())

    def design(self) -> dict[str, Any]:
        """The data of the project without what was reckoned of it."""
        data = self.document.snapshot().data
        return {key: value for key, value in data.items() if key not in _RESULTS}

    def save(self, path: str | Path | None = None) -> None:
        """Save the project to its file, or to ``path``, which becomes its file. The one
        open in Studio is saved once the script has ended."""
        from .active import saved_by_studio

        own = path is None or Path(path).expanduser().resolve() == self.document.path
        if saved_by_studio(self) and own:
            return
        self.session.run("project.save", path=None if path is None else str(path))

    @property
    def mass(self) -> Mass:
        """The aircraft's mass."""
        kilograms = self.session.api.get_aircraft_mass_properties().mass_kg
        return read(Mass.kg(kilograms).g, "mass", Source.named("total_mass", self))

    @property
    def cg(self) -> Point:
        """The aircraft's center of gravity: ``project.cg.x``."""
        return Point(*map(Length.m, self.session.api.get_aircraft_mass_properties().cg_body_m))

    def problems(self) -> list[Problem]:
        """What Studio reports of the project: constraints that do not hold, formulas
        that fail and what plugins found."""
        from setuav_studio.operations.builtin.project import problems

        return problems(self.session)

    def find(self, kind: type[Kind]) -> Sequence[Any]:
        """The project's components, records or analyses of ``kind``, whatever their
        names: ``project.find(LiftingSurface)``."""
        if issubclass(kind, Analysis):
            configs = self.document.solver_configs.values()
            return [
                AnalysisItem(self, config.config_id)
                for config in configs
                if config.solver_id == kind.type_id
            ]
        return [
            self._item(item.id, item.data)
            for item in self.session.names.items()
            if item.data.get("type") == kind.type_id
        ]

    def _item(self, item_id: str, data: dict[str, Any]) -> Item:
        kind = ConstraintItem if data.get("type") == CONSTRAINT_TYPE else Item
        return kind(self, f"#{item_id}")

    def _analyses(self) -> dict[str, str]:
        """The ids of the analyses by the names scripts use; of two named alike the
        first."""
        from setuav_studio.model.symbol import slugify_identifier

        found: dict[str, str] = {}
        for config in self.document.solver_configs.values():
            found.setdefault(slugify_identifier(config.name, "analysis"), config.config_id)
        return found

    def _outputs(self) -> dict[str, str]:
        """The ids of the outputs by the names scripts use; of two named alike the
        first."""
        from setuav_studio.model.symbol import slugify_identifier

        found: dict[str, str] = {}
        for output_id, output in self.session.api.outputs().items():
            found.setdefault(slugify_identifier(str(output.get("name")), "output"), output_id)
        return found

    def _constant(self, name: str) -> dict[str, Any] | None:
        return next((p for p in self.session.api.parameters() if p["name"] == name), None)

    def _names(self) -> list[str]:
        return [
            *(item.name for item in self.session.names.items()),
            *(constant["name"] for constant in self.session.api.parameters()),
            *self._analyses(),
            *self._outputs(),
        ]

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") or name == "session":
            raise AttributeError(name)
        names = self.session.names
        if name in names:
            item = names.item(name)
            return self._item(item.id, item.data)
        constant = self._constant(name)
        if constant is not None:
            source = Source.named(name, self)
            return read(constant["value"], constant["quantity"], source)
        analyses = self._analyses()
        if name in analyses:
            return AnalysisItem(self, analyses[name])
        outputs = self._outputs()
        if name in outputs:
            return Output(self, outputs[name])
        raise AttributeError(self._not_named(name))

    def __setattr__(self, name: str, value: Any) -> None:
        if hasattr(type(self), name):
            raise AttributeError(f"{name} is not set")
        constant = self._constant(name)
        there = name in self._names()
        if isinstance(value, Kind):
            if there:
                raise AttributeError(f"The project already has {name}; delete it first")
            self._add(name, value)
        elif there and constant is None:
            raise AttributeError(f"{name} is not set; set one of its fields")
        elif there or isinstance(value, Measure | Number | Formula):
            self._set_constant(name, value, constant["quantity"] if constant else None)
        else:
            raise AttributeError(
                f"{self._not_named(name)} A new constant is set to a Length or another "
                "measure, a Number or a Formula."
            )

    def __delattr__(self, name: str) -> None:
        if name in self.session.names:
            item = self.session.names.item(name)
            self.session.run(f"{item.kind}.remove", **{item.kind: f"#{item.id}"})
        elif self._constant(name) is not None:
            self.session.run("constant.remove", name=name)
        elif name in (analyses := self._analyses()):
            self.session.run("analysis.remove", analysis=f"#{analyses[name]}")
        elif name in (outputs := self._outputs()):
            self.session.run("output.remove", output=f"#{outputs[name]}")
        else:
            raise AttributeError(self._not_named(name))

    def _set_constant(self, name: str, value: Any, quantity: str | None) -> None:
        """Set the constant ``name``, of ``quantity``, or add it."""
        from setuav_studio.operations.errors import api_errors

        given = value.value if isinstance(value, Formula) else value
        measured = given.quantity if isinstance(given, Measure) else ""
        inputs: dict[str, Any] = {}
        with api_errors():
            if self._constant(name) is None and measured:
                quantity = inputs["quantity"] = measured
            if isinstance(value, Formula):
                inputs["formula"] = value.text(quantity, name, self)
            elif isinstance(value, Measure):
                inputs["value"] = value.kept_as(quantity, name)[0]
            else:
                inputs["value"] = number_of(value) if isinstance(value, Number) else value
        self.session.run("constant.set", name=name, **inputs)

    def _add(self, name: str, new: Kind) -> None:
        """Add ``new`` as ``name`` with its fields set, or nothing when one is refused.
        The name it is shown by, when it has one, must be ``name`` in formulas."""
        from setuav_studio.model.symbol import slugify_identifier

        label = name if new.name is None else new.name
        if new.name is not None and (symbol := slugify_identifier(new.name)) != name:
            raise ValueError(
                f"{new.name!r} is {symbol} in scripts and formulas, not {name}; add it as {symbol}"
            )
        about = getattr(new, "attach_to", None)
        if about is not None and not isinstance(about, Item):
            raise TypeError(f"{name} attaches to a component, not {about!r}")
        there = None if about is None else about._name
        with self.session.transaction(f"Add {label}"):
            if isinstance(new, Analysis):
                self.session.run("analysis.add", solver=new.type_id, name=label)
            elif isinstance(new, Record):
                record_id = name.replace("_", "-")
                self.session.run(
                    "record.add", type=new.type_id, target=there, name=label, id=record_id
                )
            else:
                assert isinstance(new, Component)
                self.session.run("component.add", type=new.type_id, name=label, attach_to=there)
            if name not in self._names():
                raise AttributeError(f"The project cannot have the name {name!r}")
            added = getattr(self, name)
            for key, value in new.fields.items():
                setattr(added, key, value)

    def _not_named(self, name: str) -> str:
        """Why ``name`` names nothing in the project."""
        import difflib

        closest = difflib.get_close_matches(name, self._names())
        hint = f"; did you mean {' or '.join(closest)}?" if closest else "."
        return f"The project has no {name!r}{hint}"

    def __dir__(self) -> list[str]:
        own = ["active", "cg", "copy", "find", "mass", "open", "problems", "save"]
        return [*own, *self._names()]

    def __repr__(self) -> str:
        names = [f"  {name}" for name in self._names()]
        return "\n".join([f"{self.document.name}, {self.mass:.0f}", *names])


__all__ = ["Point", "Project"]
