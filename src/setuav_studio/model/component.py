"""Universal Component domain model for UAV entities and plugin components."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from typing import TYPE_CHECKING, Any, ClassVar, cast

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

    # The quantities of the values formulas read that are no fields of the component,
    # by name; a subclass declares its own beside these.
    QUANTITIES: ClassVar[Mapping[str, str]] = {
        "x": "length",
        "y": "length",
        "z": "length",
        "roll": "angle",
        "pitch": "angle",
        "yaw": "angle",
    }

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
        self._attach_target_model: Component | None = None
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
        from setuav_studio.api.contributions import TableParameterField

        self._raw_data["kind"] = "component"
        if self.COMPONENT_TYPE:
            self._raw_data["type"] = self.COMPONENT_TYPE
        self._raw_data["transform"] = {
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
        }
        params = self._raw_data["parameters"]
        for field in self.get_fields():
            if field.measure is not None:
                continue
            node = field.container(params)
            if isinstance(node, dict) and field.location[-1] in node:
                continue
            default = field.default
            if isinstance(field, TableParameterField):
                default = [dict(row) if isinstance(row, dict) else row for row in default or ()]
            field.write(params, deepcopy(default))

    def _stored(self, key: str) -> dict[str, Any]:
        """The data's mapping ``key``; empty when it has none."""
        value = self._raw_data.get(key)
        return value if isinstance(value, dict) else {}

    @classmethod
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
    def get_scalar_fields(cls) -> tuple[ParameterField, ...]:
        """Return all scalar ParameterField descriptors defined on this component class."""
        from setuav_studio.api.contributions import TableParameterField

        return tuple(f for f in cls.get_fields() if not isinstance(f, TableParameterField))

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
    def local_cg(self) -> dict[str, float]:
        """Local center of gravity offset in mm relative to component origin."""
        val = self._raw_data.get("local_cg_mm")
        return val if isinstance(val, dict) else {"x": 0.0, "y": 0.0, "z": 0.0}

    @local_cg.setter
    def local_cg(self, value: dict[str, float]) -> None:
        self._raw_data["local_cg_mm"] = {
            "x": float(value.get("x", 0.0) or 0.0),
            "y": float(value.get("y", 0.0) or 0.0),
            "z": float(value.get("z", 0.0) or 0.0),
        }

    @property
    def inertia(self) -> dict[str, float]:
        """Local inertia tensor moments and products in kg·m²."""
        val = self._raw_data.get("inertia_kg_m2")
        if isinstance(val, dict):
            return val
        return {"ixx": 0.0, "iyy": 0.0, "izz": 0.0, "ixy": 0.0, "ixz": 0.0, "iyz": 0.0}

    @inertia.setter
    def inertia(self, value: dict[str, float]) -> None:
        self._raw_data["inertia_kg_m2"] = {
            "ixx": float(value.get("ixx", 0.0) or 0.0),
            "iyy": float(value.get("iyy", 0.0) or 0.0),
            "izz": float(value.get("izz", 0.0) or 0.0),
            "ixy": float(value.get("ixy", 0.0) or 0.0),
            "ixz": float(value.get("ixz", 0.0) or 0.0),
            "iyz": float(value.get("iyz", 0.0) or 0.0),
        }

    @property
    def inertia_tensor(self) -> Any:
        from setuav_studio.model.mass import InertiaTensor

        return InertiaTensor.from_dict(self.inertia)

    @property
    def transform(self) -> dict[str, Any]:
        """The transform, readable by attribute; a view, edited through the API."""
        from setuav_studio.model.scope import to_dot_dict

        return cast(dict[str, Any], to_dot_dict(self._stored("transform")))

    @property
    def envelope(self) -> dict[str, Any]:
        return self._stored("envelope")

    @envelope.setter
    def envelope(self, value: dict[str, Any]) -> None:
        self._raw_data["envelope"] = value

    @property
    def position(self) -> dict[str, float]:
        """The position in mm, readable by attribute; a view, edited through the API."""
        from setuav_studio.model.scope import to_dot_dict

        position = self.transform.get("position")
        if not isinstance(position, dict):
            position = {"x": 0.0, "y": 0.0, "z": 0.0}
        return cast(dict[str, float], to_dot_dict(position))

    @property
    def rotation(self) -> dict[str, float]:
        """The rotation in degrees, readable by attribute; a view, edited through the API."""
        from setuav_studio.model.scope import to_dot_dict

        rotation = self.transform.get("rotation")
        if not isinstance(rotation, dict):
            rotation = {"roll": 0.0, "pitch": 0.0, "yaw": 0.0}
        return cast(dict[str, float], to_dot_dict(rotation))

    def _set_position(self, axis: str, value: float) -> None:
        transform = self._raw_data.setdefault("transform", {})
        transform.setdefault("position", {})[axis] = float(value)

    @property
    def x(self) -> float:
        return float(self.position.get("x", 0.0))

    @x.setter
    def x(self, val: float) -> None:
        self._set_position("x", val)

    @property
    def y(self) -> float:
        return float(self.position.get("y", 0.0))

    @y.setter
    def y(self, val: float) -> None:
        self._set_position("y", val)

    @property
    def z(self) -> float:
        return float(self.position.get("z", 0.0))

    @z.setter
    def z(self, val: float) -> None:
        self._set_position("z", val)

    @property
    def roll(self) -> float:
        return float(self.rotation.get("roll", 0.0))

    @property
    def pitch(self) -> float:
        return float(self.rotation.get("pitch", 0.0))

    @property
    def yaw(self) -> float:
        return float(self.rotation.get("yaw", 0.0))

    @property
    def parameters(self) -> dict[str, Any]:
        """The parameters, readable by attribute; a view, edited through the API."""
        from setuav_studio.model.scope import to_dot_dict

        return cast(dict[str, Any], to_dot_dict(self._stored("parameters")))

    @property
    def extensions(self) -> dict[str, Any]:
        """Extension namespaced data storage for plugin contributions."""
        return self._stored("extensions")

    @property
    def cg_x(self) -> float:
        """Local CG x in mm, from the Mass tab or else the envelope."""
        return self._resolved_local_cg()[0]

    @property
    def cg_y(self) -> float:
        return self._resolved_local_cg()[1]

    @property
    def cg_z(self) -> float:
        return self._resolved_local_cg()[2]

    def _resolved_local_cg(self) -> tuple[float, float, float]:
        from setuav_studio.utilities.mass_balance import resolve_component_local_cg

        return resolve_component_local_cg(self._raw_data)

    def get_exposed_properties(self) -> dict[str, Any]:
        """Return a dictionary of all property names and their current values."""
        cg_x, cg_y, cg_z = self._resolved_local_cg()
        props: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "mass": self.mass,
            "x": self.x,
            "y": self.y,
            "z": self.z,
            "roll": self.roll,
            "pitch": self.pitch,
            "yaw": self.yaw,
            "cg_x": cg_x,
            "cg_y": cg_y,
            "cg_z": cg_z,
        }
        for k, v in self._stored("parameters").items():
            if isinstance(v, (int, float, str, bool)):
                props[k] = v
            elif isinstance(v, list):
                from setuav_studio.model.scope import to_dot_dict

                props[k] = [to_dot_dict(x) for x in v]
        return props

    def to_dict(self) -> dict[str, Any]:
        """Export lossless dictionary representation."""
        return deepcopy(self._raw_data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Component:
        """Instantiate model from dictionary."""
        return cls(data)

    def set_attach_target_model(self, target_model: Component | None) -> None:
        """Link the model of the component this one attaches to."""
        self._attach_target_model = target_model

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
            listed = (
                self.get_fields()
                if self._read_fields is None
                else self._read_fields(self._raw_data)
            )
            self._fields = {field.key: field for field in listed}
        return self._fields.get(name)

    def value_of(self, field: ParameterField) -> Any:
        """The value of ``field`` as its editor shows it, measured or kept; of a table
        its rows.

        @throws AttributeError It cannot be read now.
        """
        from setuav_studio.api.contributions import TableParameterField

        try:
            value = field.value(self._raw_data, self._among or {self.id: self._raw_data})
        except ValueError as error:
            raise AttributeError(f"{self.name or self.id}.{field.key}: {error}") from error
        if isinstance(field, TableParameterField):
            return [Row(self, field, index) for index in range(len(value or ()))]
        return value

    def measured_value(self, key: str) -> Any:
        """What the field ``key``, kept empty, is measured as; None when it is not."""
        field = self.find_field(key)
        return None if field is None or field.measure is None else self.value_of(field)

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

    @property
    def profiles(self) -> list[Any]:
        """The geometry's profile stations, readable by attribute."""
        from setuav_studio.model.scope import to_dot_dict

        geom = self._stored("parameters").get("geometry")
        profs = geom.get("profiles", []) if isinstance(geom, dict) else []
        return [to_dot_dict(x) for x in profs] if isinstance(profs, list) else []

    def __getattr__(self, name: str) -> Any:
        from setuav_studio.api.contributions import TableParameterField
        from setuav_studio.model.scope import to_dot_dict

        if name.startswith("_"):
            raise AttributeError(name)
        field = self.find_field(name)
        if isinstance(field, TableParameterField):
            return self.value_of(field)
        params = self._stored("parameters")
        hyphen = name.replace("_", "-")
        geom = params.get("geometry")
        for source in (params, geom if isinstance(geom, dict) else {}):
            for key in (name, hyphen):
                if key in source:
                    return to_dot_dict(source[key])
        name_lower = name.lower()
        if hasattr(self, "_children") and name_lower in self._children:
            return self._children[name_lower]
        raw_exts = self._raw_data.get("extensions")
        if isinstance(raw_exts, dict):
            from setuav_studio.model.scope import extension_alias, to_dot_dict

            for ext_ns, ext_val in raw_exts.items():
                if not isinstance(ext_val, dict):
                    continue
                if ext_ns == name or extension_alias(str(ext_ns)).lower() == name_lower:
                    return to_dot_dict(ext_val)
        if field is None:
            raise AttributeError(
                f"'{self.__class__.__name__}' object has no attribute or parameter '{name}'"
            )
        return to_dot_dict(self.value_of(field))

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
