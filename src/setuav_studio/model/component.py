"""Universal Component domain model for UAV entities and plugin components."""

from __future__ import annotations

import functools
from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from setuav_studio.api.contributions import ParameterField, TableParameterField


class Row:
    """A row of a component's table as formulas read it: its cells by the names of
    their columns, such as ``main_wing.sections[0].tip_chord``."""

    def __init__(self, component: Component, table: TableParameterField, index: int) -> None:
        start = len(f"{table.key}[{index}].")
        self._component = component
        self._label = f"{table.label} row {index + 1}"
        self._cells = {cell.key[start:]: cell for cell in table.cells(component.raw_data, index)}

    def find_field(self, name: str) -> ParameterField | None:
        """The row's cell ``name``; None when it has none."""
        return self._cells.get(name)

    def __getattr__(self, name: str) -> Any:
        cell = self.__dict__.get("_cells", {}).get(name)
        if cell is None:
            raise AttributeError(f"{self.__dict__.get('_label', 'The row')} has no {name!r}")
        return self._component.value_of(cell)


class Component:
    """Core domain entity model for a UAV component."""

    COMPONENT_TYPE: str = ""

    def __init__(
        self,
        data: dict[str, Any] | None = None,
        *,
        id: str = "",
        name: str = "",
        type: str = "",
        mass: float = 0.0,
        attach_to: str | None = None,
        **kwargs: Any,
    ) -> None:
        # A component's data is wrapped as it is; reading it never changes it. A new
        # component, from nothing or from bare parameters, starts with its defaults.
        wraps = data is not None and ("parameters" in data or "kind" in data or "id" in data)
        self._raw_data: dict[str, Any] = (
            data if data is not None and wraps else {"parameters": dict(data or {})}
        )
        self._children: dict[str, Any] = {}
        self._read_fields: Callable[[Mapping[str, Any]], Iterable[ParameterField]] | None = None
        self._fields: dict[str, ParameterField] | None = None
        self._among: Mapping[str, Mapping[str, Any]] = {}
        if not wraps:
            self._fill_defaults()

        if id:
            self.id = id
        if name:
            self.name = name
        if type:
            self.type = type
        if mass:
            self.mass = mass
        if attach_to:
            self.attach_to = attach_to

        for k, v in kwargs.items():
            if hasattr(self.__class__, k):
                setattr(self, k, v)
            else:
                self._raw_data.setdefault("parameters", {})[k] = v

    def _fill_defaults(self) -> None:
        """Give new data its kind, type, transform and its fields' defaults."""
        self._raw_data["kind"] = "component"
        if self.COMPONENT_TYPE:
            self._raw_data["type"] = self.COMPONENT_TYPE
        self._raw_data["transform"] = {
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
        }
        self._raw_data["parameters"] = {
            **self.default_parameters(),
            **self._raw_data["parameters"],
        }

    @classmethod
    def default_parameters(cls) -> dict[str, Any]:
        """The parameters of a new component: its fields' defaults, each where it is
        kept; one that follows others while it is empty is empty."""
        parameters: dict[str, Any] = {}
        for field in cls.get_fields():
            if field.in_parameters and (field.measure is None or field.optional):
                default = deepcopy(field.default)
                field.write(parameters, list(default) if isinstance(default, tuple) else default)
        return parameters

    def _stored(self, key: str) -> dict[str, Any]:
        """The data's mapping ``key``; empty when it has none."""
        value = self._raw_data.get(key)
        return value if isinstance(value, dict) else {}

    @classmethod
    @functools.cache
    def get_fields(cls) -> tuple[ParameterField, ...]:
        """Return all ParameterField descriptors defined on this component class."""
        from setuav_studio.api.contributions import ParameterField

        fields: list[ParameterField] = []
        for base in reversed(cls.__mro__):
            for v in base.__dict__.values():
                if isinstance(v, ParameterField) and v not in fields:
                    fields.append(v)
        return tuple(fields)

    @classmethod
    def fields_of(cls, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The fields of ``component``, data of this class, as they are now; a class
        whose fields follow from the component's choices gives them itself."""
        return cls.get_fields()

    @property
    def raw_data(self) -> dict[str, Any]:
        """Underlying component dictionary."""
        return self._raw_data

    @property
    def id(self) -> str:
        return str(self._raw_data.get("id", ""))

    @id.setter
    def id(self, value: str) -> None:
        self._raw_data["id"] = value

    @property
    def name(self) -> str:
        return str(self._raw_data.get("name", self.id))

    @name.setter
    def name(self, value: str) -> None:
        self._raw_data["name"] = value

    @property
    def type(self) -> str:
        return str(self._raw_data.get("type") or self.COMPONENT_TYPE)

    @type.setter
    def type(self, value: str) -> None:
        self._raw_data["type"] = value

    @property
    def attach_to(self) -> str | None:
        """ID of the component this one is mounted on and placed relative to."""
        val = self._raw_data.get("attach_to")
        return str(val) if val else None

    @attach_to.setter
    def attach_to(self, value: str | None) -> None:
        if value is None:
            self._raw_data.pop("attach_to", None)
        else:
            self._raw_data["attach_to"] = value

    def attach(
        self,
        target_id: str | None,
        comps_or_project: Any,
        *,
        preserve_world_transform: bool,
    ) -> None:
        """Attach this component to ``target_id``, or to the vehicle when it is None."""
        from setuav_studio.utilities.transform import attach_component

        attach_component(
            self._raw_data,
            target_id,
            comps_or_project,
            preserve_world_transform=preserve_world_transform,
        )

    @property
    def mass(self) -> float:
        val = self._raw_data.get("mass", 0.0)
        try:
            return float(val) if val is not None else 0.0
        except (ValueError, TypeError):
            return 0.0

    @mass.setter
    def mass(self, value: float) -> None:
        self._raw_data["mass"] = float(value)

    @property
    def parameters(self) -> dict[str, Any]:
        """The parameters, readable by attribute; a view, edited through the API."""
        from setuav_studio.model.scope import to_dot_dict

        return cast(dict[str, Any], to_dot_dict(self._stored("parameters")))

    def to_dict(self) -> dict[str, Any]:
        """Export lossless dictionary representation."""
        return deepcopy(self._raw_data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Component:
        """Instantiate model from dictionary."""
        return cls(data)

    def read_fields_with(
        self,
        fields: Callable[[Mapping[str, Any]], Iterable[ParameterField]],
        components: Mapping[str, Mapping[str, Any]],
    ) -> None:
        """Give formulas the component's fields by their names, those ``fields`` lists
        for its data, measured among ``components``, by id."""
        self._read_fields = fields
        self._fields = None
        self._among = components

    def find_field(self, name: str) -> ParameterField | None:
        """The component's field ``name``; None when it has none."""
        if self._fields is None:
            listed = (self._read_fields or self.fields_of)(self._raw_data)
            self._fields = {field.key: field for field in listed}
        return self._fields.get(name)

    def value_of(self, field: ParameterField) -> Any:
        """The value of ``field`` as its editor shows it, measured or kept; of a table
        its rows, and a mapping readable by attribute.

        @throws AttributeError It cannot be read now.
        """
        from setuav_studio.api.contributions import TableParameterField
        from setuav_studio.model.scope import to_dot_dict

        try:
            value = field.value(self._raw_data, self._among or {self.id: self._raw_data})
        except ValueError as error:
            raise AttributeError(f"{self.name or self.id}.{field.key}: {error}") from error
        if isinstance(field, TableParameterField):
            return [Row(self, field, index) for index in range(len(value or ()))]
        return to_dot_dict(value)

    def add_child_model(self, child: Component) -> None:
        """Register the model of a component attached to this one."""
        from setuav_studio.model.symbol import slugify_identifier

        child_id = child.id
        if child_id:
            clean_id = child_id.replace("-", "_").lower()
            self._children[clean_id] = child

            own_clean = self.id.replace("-", "_").lower()
            if clean_id.startswith(f"{own_clean}_"):
                short_name = clean_id[len(own_clean) + 1 :]
                if short_name and short_name.isidentifier():
                    self._children.setdefault(short_name, child)
            elif "-" in child_id:
                short_name = child_id.split("-")[-1].replace("-", "_").lower()
                if short_name and short_name.isidentifier():
                    self._children.setdefault(short_name, child)

        raw_name = str(child.raw_data.get("name") or "").strip()
        if raw_name:
            name_slug = slugify_identifier(raw_name, fallback="")
            if name_slug:
                self._children.setdefault(name_slug, child)

    @property
    def children(self) -> dict[str, Any]:
        """Models of the components attached to this one, indexed by identifier and tag."""
        return self._children

    @property
    def anchor(self) -> Any:
        """Attachment anchor parameters, readable by attribute (e.g. ``boom.anchor.eta``)."""
        from setuav_studio.model.scope import to_dot_dict

        raw = self._raw_data.get("anchor")
        return to_dot_dict(raw) if isinstance(raw, dict) else None

    def __getattr__(self, name: str) -> Any:
        """The value formulas read as ``name``: a field, a component attached to this
        one, a plugin's data by its short name (``fuselage.print3d.total_mass``), else
        what the parameters hold under it, of a type no active plugin declares."""
        if name.startswith("_"):
            raise AttributeError(name)
        field = self.find_field(name)
        if field is not None:
            return self.value_of(field)
        child = self._children.get(name.lower())
        if child is not None:
            return child
        from setuav_studio.model.scope import extension_alias, to_dot_dict

        for namespace, data in self._stored("extensions").items():
            if isinstance(data, dict) and name in (namespace, extension_alias(str(namespace))):
                return to_dot_dict(data)
        parameters = self._stored("parameters")
        geometry = parameters.get("geometry")
        for source in (parameters, geometry if isinstance(geometry, dict) else {}):
            for key in (name, name.replace("_", "-")):
                if key in source:
                    return to_dot_dict(source[key])
        raise AttributeError(f"{self.name or self.id} has no {name!r}")

    def __repr__(self) -> str:
        return f"<Component id='{self.id}' name='{self.name}' type='{self.type}'>"


class GenericComponent(Component):
    """Fallback component model for types with no specialized domain class."""

    pass


__all__ = [
    "Component",
    "GenericComponent",
    "Row",
]
