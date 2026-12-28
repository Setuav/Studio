"""Descriptors used to contribute component types and project features.

@defgroup contributions Contributions
@brief Immutable descriptors registered by a plugin during activation.
"""

import math
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from setuav_studio.units.measures import Measure
from setuav_studio.units.quantities import QUANTITIES

if TYPE_CHECKING:
    from setuav_studio.operations.session import Session
    from setuav_studio.project.document import ProjectDocument
    from setuav_studio.scene.scene_object import SceneObject

__all__ = [
    "ActionContribution",
    "AnchorResolver",
    "AttachmentAnchorContribution",
    "ComponentDeriver",
    "ComponentMenuItemContribution",
    "ComponentMenuProvider",
    "ComponentTreeNodeContribution",
    "ComponentTreeProvider",
    "ComponentTypeContribution",
    "OperationContribution",
    "ParameterField",
    "ProjectDeriver",
    "ProjectTreeNodeContribution",
    "ProjectTreeProvider",
    "ProjectUpgradeStep",
    "RecordTypeContribution",
    "SceneContribution",
    "TableParameterField",
    "ToolContribution",
    "ToolbarContribution",
    "ToolbarMenuItemContribution",
]

IconSource = str | Path | None


@dataclass(frozen=True)
class ComponentTypeContribution:
    """Descriptor for a component type contributed by core or a plugin.

    @ingroup contributions
    @param id Fully-qualified component type identifier (e.g. ``org.setuav.core:fuselage``).
    @param name Human-readable display label (e.g. ``Fuselage``).
    @param icon Optional icon name or file path.
    @param model Optional domain model class or factory function. Its editor is
        registered with the user interface, ``api.ui.register_component_editor``.
    @param category Optional category group name (e.g. ``Aerodynamics``, ``Propulsion``).
    @param subpart Whether a component of this type is part of the component it attaches
        to, such as a control surface of its lifting surface. Its frame is that
        component's, the explorer nests it there, and that component's mass and envelope
        include it.
    @param derive Optional deriver: how a component of this type derives data, such
        as its envelope or mass, from its parameters. Studio runs it on every such
        component when a project opens and after every change, undo and redo, once
        formulas are evaluated; a component after the one it attaches to, so the
        deriver sees that component's derived data. It raises ``ValueError`` for
        parameters it cannot derive from; Studio reports it and the component keeps
        its previous derived data.
    @param derived_mass Whether ``derive`` derives the component's mass from its
        parameters. The Mass tab then shows it read-only.
    @param derived_envelope Whether ``derive`` derives the shape and size of the
        envelope of a component with this data; they are then read-only.
    @param create Optional maker of a new component of this type:
        ``create(project, target)`` returns its data (parameters, mass, transform,
        envelope, anchor, ``attach_to``), valid as it is; ``target`` is the
        component it is to attach to, or None to choose where it goes. Studio
        gives it its id, name and type. It raises ``ValueError`` when the
        component cannot go there. Without it the type is not added by
        ``add_component``.
    @param parameters_only Whether this component is a pure geometric continuation of its
        parent (e.g. root fairing or winglet) that carries no independent Transform,
        Envelope, or Mass tabs; its placement and mass belong to its parent component.
    @param mirrors Whether a component of this type can mirror across a plane of the
        vehicle, its Symmetry (``setuav_studio.model.mirror``). Whatever attaches to
        a mirrored component mirrors with it, whether its type mirrors or not.
    """

    id: str
    name: str
    icon: IconSource = None
    model: Any = None
    derive: "ComponentDeriver | None" = None
    create: "Callable[[ProjectDocument, dict[str, Any] | None], dict[str, Any]] | None" = None
    category: str | None = None
    subpart: bool = False
    derived_mass: bool = False
    derived_envelope: Callable[[Mapping[str, Any]], bool] | None = None
    parameters_only: bool = False
    mirrors: bool = False
    # Whether other components may attach to components of this type (False for leaf
    # components like propulsors, batteries, and point masses).
    can_be_attach_target: bool = True
    # Optional allowlist of component type IDs this component can attach to (in addition
    # to the vehicle frame); None allows attaching to any attachable non-subpart component.
    attachable_targets: tuple[str, ...] | None = None
    # The type label of one component when it depends on its data, e.g. a
    # control surface's kind; without it every component shows ``name``.
    describe: Callable[[dict[str, Any]], str] | None = None
    # Optional callback invoked inside the undo transaction when the user changes
    # a component's attachment anchor mode (receives component and new anchor ID or None).
    on_anchor_changed: Callable[[dict[str, Any], str | None], None] | None = None
    # Optional callback returning extra anchor fields for this component type when
    # attached via a given anchor ID (receives anchor dict and anchor ID).
    anchor_fields: Callable[[Mapping[str, Any], str], tuple["ParameterField", ...]] | None = None
    # Optional check of one component's data as a whole, such as a bore smaller than
    # its tube, with the project's components by id: it raises ValueError for data
    # the type refuses. An edit of a field, a cell or a row, typed or a formula's
    # value, that would leave the component so is refused; see ``refusal``.
    check: Callable[[Mapping[str, Any], Mapping[str, Mapping[str, Any]]], None] | None = None

    def refusal(
        self,
        component: Mapping[str, Any],
        before: Mapping[str, Any],
        components: Mapping[str, Mapping[str, Any]],
    ) -> str | None:
        """Why ``check`` refuses ``component`` as an edit left it, ``before`` as it was;
        None when it lets it through. A component it refused already, such as one
        read from an older file, is set right a field at a time, each value checked
        by its field: as ``check`` names only one problem, fixing it may show
        another the component had, so such an edit is let through while it stays
        refused, and its problems are shown."""
        error = _refusal(self.check, component, components)
        if error is None or _refusal(self.check, before, components) is not None:
            return None
        return error


def _refusal(
    check: Callable[[Mapping[str, Any], Mapping[str, Mapping[str, Any]]], None] | None,
    component: Mapping[str, Any],
    components: Mapping[str, Mapping[str, Any]],
) -> str | None:
    if check is None:
        return None
    try:
        check(component, components)
    except ValueError as error:
        return str(error)
    return None


_MISSING: Any = object()


def _step(node: Any, step: str) -> Any:
    """The value under ``step`` of a mapping, or at index ``step`` of a list;
    ``_MISSING`` when there is none."""
    if isinstance(node, Mapping):
        return node.get(step, _MISSING)
    if isinstance(node, list) and step.isdigit() and int(step) < len(node):
        return node[int(step)]
    return _MISSING


@dataclass(frozen=True)
class ParameterField:
    """Descriptor for a component or plugin parameter field in a property editor."""

    key: str = ""
    label: str = ""
    unit: str = ""
    quantity: str | None = None
    field_type: type = float
    default: Any = 0.0
    min_value: float | None = None
    max_value: float | None = None
    # Whether the value must be above min_value, or below max_value, not equal to it.
    exclusive_min: bool = False
    exclusive_max: bool = False
    step: float | None = None
    decimals: int = 2
    tooltip: str = ""
    options: tuple[tuple[Any, str], ...] | tuple[Any, ...] | None = None
    # A choice of one project component of this type, stored by its ID.
    component_type: str | None = None
    allow_formula: bool = True
    readonly: bool = False
    widget_type: str | None = None
    # An emptied cell clears the value instead of being invalid.
    optional: bool = False
    # The titled group an editor shows the field under; "" for none.
    group: str = ""
    # Where the value is within the component's parameters, as dotted keys such as
    # "geometry.planform.span"; "" for ``parameters[key]``. A formula is kept here.
    path: str = ""
    # False when ``path`` leads from the component or record itself rather than from
    # its parameters, as Studio's own fields such as "transform.position.x" do.
    in_parameters: bool = True
    # A value measured from other data rather than kept at ``path``:
    # ``measure(item, components)`` gives it for a component or record and the
    # project's components by id.
    measure: Callable[[Mapping[str, Any], Mapping[str, Mapping[str, Any]]], Any] | None = None
    # How a value is put in when it changes other data too, or is measured:
    # ``apply(item, value, components)`` edits the component or record.
    apply: Callable[[dict[str, Any], Any, Mapping[str, Mapping[str, Any]]], None] | None = None
    # A text that names components as formulas do, such as a constraint's rule: read
    # and set with formula symbols, as the editors show them, and kept with component
    # ids, so it holds when a component is renamed.
    names_components: bool = False
    # A text column whose value names its row: set, and unique among the rows of
    # its table; a copied row gets one of its own.
    unique: bool = False

    def __post_init__(self) -> None:
        if self.unique and self.field_type is not str:
            raise TypeError(f"{self.key}: a unique column names its row with a text")

    @property
    def location(self) -> tuple[str, ...]:
        """The keys leading to the value within the component's parameters, or within
        the component itself when the field is not ``in_parameters``; a number steps
        into a list, as ``"geometry.segments.0.sections"``."""
        return tuple(self.path.split(".")) if self.path else (self.key,)

    def base(self, item: Mapping[str, Any]) -> Any:
        """Where the field's path starts in ``item``: its parameters, or itself."""
        return (item.get("parameters") or {}) if self.in_parameters else item

    def value(self, item: Mapping[str, Any], components: Mapping[str, Mapping[str, Any]]) -> Any:
        """The field's value in ``item``: measured among ``components``, by id, when
        the field measures it, else as it is kept."""
        if self.measure is not None:
            return self.measure(item, components)
        return self.read(self.base(item))

    def with_cells(self, item: Mapping[str, Any]) -> Iterator["ParameterField"]:
        """The field and, of a table in ``item``, the cells of its rows, row by row,
        each as it is when it is reached."""
        yield self

    @property
    def kept_unit(self) -> str:
        """The unit the field's values are in, its quantity's when it names none; "" for
        none."""
        definition = QUANTITIES.get(self.quantity or "")
        if self.unit or definition is None:
            return self.unit
        return definition.units[definition.base_unit_id].symbol

    def broken_limit(self, value: float) -> tuple[str, float] | None:
        """The limit the number ``value`` is outside of, after "above", "at least", "below"
        or "at most"; None when it is in the field's range."""
        low, high = self.min_value, self.max_value
        if low is not None and (value <= low if self.exclusive_min else value < low):
            return ("above" if self.exclusive_min else "at least"), low
        if high is not None and (value >= high if self.exclusive_max else value > high):
            return ("below" if self.exclusive_max else "at most"), high
        return None

    def range_error(self, value: float) -> str | None:
        """Why the number ``value`` is outside the field's range; None when it is in."""
        name = self.label or self.key
        unit = f" {self.kept_unit}" if self.kept_unit else ""
        if not math.isfinite(value):
            return f"{name} must be a finite number, not {value:g}"
        if (broken := self.broken_limit(value)) is not None:
            bound, limit = broken
            return f"{name} is {bound} {limit:g}{unit}, not {value:g}{unit}"
        return None

    def check(self, value: Any, *, limits: bool = True) -> Any:
        """``value`` as the field stores it; outside its limits too when ``limits`` is
        False, as a formula's value is kept and reported. A bare number is in the
        field's unit, and a measure, such as a ``Length``, is put in it.

        @throws ValueError It is not of the field's type or quantity, outside its
            limits, or not one of its options.
        """
        if self.optional and value is None:
            return None
        name = self.label or self.key
        if self.field_type in (float, int) and not isinstance(self, TableParameterField):
            if isinstance(value, Measure):
                value, _ = value.kept_as(self.quantity, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{name} takes a number, not {value!r}")
            if self.field_type is int and isinstance(value, float) and not value.is_integer():
                raise ValueError(f"{name} takes a whole number, not {value!r}")
            number = self.field_type(value)
            error = self.range_error(number)
            if error is not None and limits:
                raise ValueError(error)
            value = number
        elif self.field_type is bool and not isinstance(value, bool):
            raise ValueError(f"{name} takes true or false, not {value!r}")
        elif self.field_type is str and not isinstance(value, str):
            raise ValueError(f"{name} takes text, not {value!r}")
        elif self.field_type in (dict, list) and not isinstance(value, self.field_type):
            kind = "a mapping" if self.field_type is dict else "a list"
            raise ValueError(f"{name} takes {kind}, not {value!r}")
        if self.options and not self._is_chosen(value):
            allowed = [
                option[0] if isinstance(option, tuple) else option for option in self.options
            ]
            raise ValueError(f"{name} takes one of {allowed}, not {value!r}")
        return value

    def _is_chosen(self, value: Any) -> bool:
        """Whether ``value`` is one of the options, or a list of them in a list field."""
        options = [
            option[0] if isinstance(option, tuple) else option for option in self.options or ()
        ]
        if self.field_type is list:
            return isinstance(value, (list, tuple)) and all(each in options for each in value)
        return value in options

    def read(self, parameters: Mapping[str, Any]) -> Any:
        """The value in ``parameters``, or the default when it is not there.

        @throws ValueError A value on the way to it is no mapping or list, as in
            data its type cannot read.
        """
        node: Any = parameters
        for index, step in enumerate(self.location):
            if not isinstance(node, (Mapping, list)):
                held = ".".join(self.location[:index]) or "parameters"
                raise ValueError(f"{self.label} cannot be read: {held} holds {node!r}")
            node = _step(node, step)
            if node is _MISSING:
                return self.default
        return node

    def chosen(self, parameters: Mapping[str, Any]) -> Any:
        """The option this field holds in ``parameters``, its default when it holds
        none; None when what it holds cannot be read or is not one of its options."""
        try:
            value = self.read(parameters)
        except ValueError:
            return None
        return value if not self.options or self._is_chosen(value) else None

    def container(self, parameters: Mapping[str, Any]) -> Any:
        """The dictionary in ``parameters`` that holds the value and its formula; None
        when it is not there."""
        node: Any = parameters
        for step in self.location[:-1]:
            node = _step(node, step)
        return node if isinstance(node, Mapping) else None

    @property
    def takes_formula(self) -> bool:
        """Whether a formula can give the field its value: a number's that allows one."""
        return self.allow_formula and self.field_type in (float, int)

    def put(
        self,
        item: dict[str, Any],
        base: dict[str, Any],
        value: Any,
        formula: str | None,
        components: Mapping[str, Mapping[str, Any]],
    ) -> None:
        """Put in ``value`` of ``item`` (a component, a record or a table row), whose
        values start at ``base``: through ``apply`` when the field has it, else at
        its path, and keep ``formula`` with it at its path, or clear it when None. A
        formula's value goes in as a typed one does; it is kept at the path as
        ``apply`` left it there, when it did."""
        from setuav_studio.model.expression import set_expression

        leaf = self.location[-1]
        if self.apply is not None:
            self.apply(item, value, components)
            node = self.container(base)
            if formula is None or (isinstance(node, dict) and leaf in node):
                set_expression(node, leaf, formula)
                return
        set_expression(self.write(base, value), leaf, formula)

    def write(self, parameters: dict[str, Any], value: Any) -> dict[str, Any]:
        """Put ``value`` in ``parameters``, creating the dictionaries on the way; return
        the dictionary that holds it. A list on the way is not grown."""
        node: Any = parameters
        for step in self.location[:-1]:
            if isinstance(node, dict) and step not in node:
                node[step] = {}
            next_node = _step(node, step)
            if not isinstance(next_node, (dict, list)):
                raise ValueError(
                    f"Cannot write {'.'.join(self.location)!r}: {step!r} is not a mapping"
                )
            node = next_node
        if not isinstance(node, dict):
            raise ValueError(f"Cannot write {'.'.join(self.location)!r}: it is not in a mapping")
        node[self.location[-1]] = value
        return node

    def __set_name__(self, owner: type, name: str) -> None:
        if not self.key:
            object.__setattr__(self, "key", name)
        if not self.label:
            object.__setattr__(self, "label", name.replace("_", " ").title())

    def __get__(self, instance: Any, owner: type | None = None) -> Any:
        if instance is None:
            return self
        field = instance.find_field(self.key)
        if field is None:
            # Not one of its fields as it is now; ``Component.__getattr__`` says so.
            raise AttributeError(self.key)
        return instance.value_of(field)


@dataclass(frozen=True)
class TableParameterField(ParameterField):
    """Descriptor for tabular/collection parameters (e.g. wing sections, stages, stations).

    @ingroup contributions
    @param key Parameter key in component parameters dictionary.
    @param label Human-readable table section label.
    @param columns Sequence of ParameterField descriptors defining each column.
    @param default Sequence of default row dictionaries.
    @param min_rows Minimum number of rows required (default 0).
    @param max_rows Optional maximum number of rows allowed.
    @param tooltip Optional explanatory tooltip.
    @param readonly Whether table rows cannot be added/removed/edited.
    """

    columns: tuple[ParameterField, ...] = ()
    default: Any = ()
    min_rows: int = 0
    max_rows: int | None = None
    # The row added at ``index`` of ``rows``, as ``new_row(rows, index)`` makes it;
    # without it a row of the columns' defaults.
    new_row: Callable[[Sequence[Mapping[str, Any]], int], dict[str, Any]] | None = None
    # The columns of one row as it is now, such as a section's profile values that
    # depend on its profile type; without it every row has ``columns``.
    row_columns: Callable[[Mapping[str, Any]], tuple[ParameterField, ...]] | None = None
    # The cells of row ``index`` of ``item``'s table as fields of the item, keyed as
    # columns, for rows whose cells follow from more than the row, such as a wing
    # section's root chord, the tip chord of the section before it:
    # ``item_cells(item, index)``. Without it they are the row's columns.
    item_cells: Callable[[Mapping[str, Any], int], tuple[ParameterField, ...]] | None = None

    @property
    def takes_formula(self) -> bool:
        """A table takes none; its cells do."""
        return False

    def columns_of(self, row: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The columns of ``row`` as it is now."""
        return self.row_columns(row) if self.row_columns is not None else self.columns

    def cells(self, item: Mapping[str, Any], index: int) -> tuple[ParameterField, ...]:
        """The cells of row ``index`` of ``item``'s table as fields of the item, each
        keyed ``<table>[<index>].<column>``.

        @throws ValueError The table has no such row.
        """
        rows = self.read(self.base(item)) or ()
        if not 0 <= index < len(rows):
            raise ValueError(f"{self.label or self.key} has no row {index + 1}")
        if self.item_cells is not None:
            return tuple(
                replace(cell, key=f"{self.key}[{index}].{cell.key}")
                for cell in self.item_cells(item, index)
            )
        return tuple(self._cell(column, index) for column in self.columns_of(rows[index]))

    def with_cells(self, item: Mapping[str, Any]) -> Iterator[ParameterField]:
        yield self
        rows = self.read(self.base(item))
        for index, row in enumerate(rows if isinstance(rows, (list, tuple)) else ()):
            if isinstance(row, Mapping):
                for cell in self.cells(item, index):
                    yield from cell.with_cells(item)

    def _cell(self, column: ParameterField, index: int) -> ParameterField:
        """``column`` of row ``index`` as a field of the item the table is in."""
        place = (*self.location, str(index))
        measure, apply = column.measure, column.apply

        def row(item: Mapping[str, Any]) -> Any:
            node = self.base(item)
            for step in place:
                node = _step(node, step)
            return node

        return replace(
            column,
            key=f"{self.key}[{index}].{column.key}",
            path=".".join((*place, *column.location)),
            in_parameters=self.in_parameters,
            readonly=self.readonly or column.readonly,
            measure=None
            if measure is None
            else lambda item, components: measure(row(item), components),
            apply=None
            if apply is None
            else lambda item, value, components: apply(row(item), value, components),
        )

    def make_row(self, rows: Sequence[Mapping[str, Any]], index: int) -> dict[str, Any]:
        """The row to add at ``index`` of ``rows``."""
        if self.new_row is not None:
            return self.new_row(rows, index)
        row: dict[str, Any] = {}
        for column in self.columns:
            column.write(row, deepcopy(column.default))
        return row

    def check(self, value: Any, *, limits: bool = True) -> Any:
        """``value`` as the table stores it: a list of rows, each a mapping whose
        columns each take their value; a cell a formula gives outside its column's
        limits too, and every cell so when ``limits`` is False.

        @throws ValueError It is not a list of mappings, has too few or too many
            rows, or a column does not take a row's value.
        """
        if self.optional and value is None:
            return None
        name = self.label or self.key
        if not isinstance(value, (list, tuple)) or not all(isinstance(r, Mapping) for r in value):
            raise ValueError(f"{name} takes a list of rows, each a mapping, not {value!r}")
        if len(value) < self.min_rows:
            raise ValueError(f"{name} needs at least {self.min_rows} rows, got {len(value)}")
        if self.max_rows is not None and len(value) > self.max_rows:
            raise ValueError(f"{name} takes at most {self.max_rows} rows, got {len(value)}")
        rows: list[dict[str, Any]] = []
        for index, raw in enumerate(value):
            row = deepcopy(dict(raw))
            for column in self.columns_of(row):
                node = column.container(row)
                if (
                    column.readonly
                    or not isinstance(node, Mapping)
                    or column.location[-1] not in node
                ):
                    continue
                leaf = column.location[-1]
                formula = node.get("_expressions", {}).get(leaf)
                try:
                    checked = column.check(node[leaf], limits=limits and formula is None)
                    column.write(row, checked)
                except ValueError as error:
                    raise ValueError(f"{name} row {index + 1}: {error}") from error
            rows.append(row)
        error = self._unique_error(rows)
        if error is not None:
            raise ValueError(error)
        return rows

    def _unique_error(self, rows: Sequence[Mapping[str, Any]]) -> str | None:
        """Why the unique columns of ``rows`` do not name each row once, or None."""
        name = self.label or self.key
        seen: dict[tuple[str, Any], int] = {}
        for index, row in enumerate(rows):
            for column in self.columns_of(row):
                if not column.unique:
                    continue
                value = column.read(row)
                label = column.label or column.key
                if value in (None, ""):
                    return f"{name} row {index + 1}: {label} cannot be empty"
                if (column.key, value) in seen:
                    first = seen[(column.key, value)] + 1
                    return f"{name} rows {first} and {index + 1} have the same {label} {value!r}"
                seen[(column.key, value)] = index
        return None


@dataclass(frozen=True)
class ComponentTreeNodeContribution:
    """Virtual child displayed beneath a project component.

    @ingroup contributions
    @param id Globally unique, stable node identifier.
    @param title User-visible node label.
    @param selection Object published when the node is selected.
    @param icon Optional icon name or file path.
    @param tooltip Optional explanatory text.
    @param rename Optional callback used to rename the node.
    @param delete Optional callback used to delete the node.
    """

    id: str
    title: str
    selection: dict[str, Any]
    icon: IconSource = None
    tooltip: str | None = None
    rename: Callable[[str], None] | None = None
    delete: Callable[[], None] | None = None


@dataclass(frozen=True)
class ProjectTreeNodeContribution:
    """Plugin-owned node displayed beneath the project root.

    @ingroup contributions
    @param id Globally unique, stable node identifier.
    @param title User-visible node label.
    @param selection Object published when the node is selected.
    @param children Nested project-tree nodes.
    @param icon Optional icon name or file path.
    @param tooltip Optional explanatory text.
    @param rename Optional callback used to rename the node.
    @param delete Optional callback used to delete the node.
    """

    id: str
    title: str
    selection: dict[str, Any]
    children: tuple["ProjectTreeNodeContribution", ...] = ()
    icon: IconSource = None
    tooltip: str | None = None
    rename: Callable[[str], None] | None = None
    delete: Callable[[], None] | None = None


@dataclass(frozen=True)
class ComponentMenuItemContribution:
    """Command shown in the project explorer's context menu of a component.

    Supply exactly one of ``callback`` or ``children``. An item with children is a
    submenu; its children are commands and cannot have children of their own. A
    command that ``adds`` something to the component, such as a subpart or a
    feature, is shown in the menu's one Add submenu, with those of the other
    plugins.

    @ingroup contributions
    @param title User-visible command label.
    @param callback Function invoked when the command is chosen.
    @param children Commands of a submenu.
    @param icon Optional icon name or file path.
    @param enabled Whether the command can be chosen.
    @param tooltip Optional explanatory text.
    @param adds Whether the command adds something to the component.
    @exception ValueError If both or neither of ``callback`` and ``children`` are
        supplied, a child has children, or a submenu adds.
    """

    title: str
    callback: Callable[[], None] | None = None
    children: tuple["ComponentMenuItemContribution", ...] = ()
    icon: IconSource = None
    enabled: bool = True
    tooltip: str | None = None
    adds: bool = False

    def __post_init__(self) -> None:
        if (self.callback is None) == (not self.children):
            raise ValueError("Component menu items require exactly one of callback or children")
        if any(child.children for child in self.children):
            raise ValueError("Component menu submenus cannot contain submenus")
        if self.adds and self.children:
            raise ValueError("A component menu item that adds is a command, not a submenu")


#: Callback that updates the data a component derives from its parameters, such as its
#: envelope, given the component and every component of the project by id.
ComponentDeriver = Callable[[dict[str, Any], Mapping[str, dict[str, Any]]], None]

#: Callback that updates project-wide derived data (e.g. plugin extension metrics)
#: given the active ``ProjectDocument`` before parametric expressions evaluate.
ProjectDeriver = Callable[[Any], None]

#: Callback that rewrites a plugin's data in a project from one version of its layout
#: to the next, in place. It returns whether it changed anything.
ProjectUpgradeStep = Callable[[dict[str, Any]], bool]
AnchorResolver = Callable[
    [
        Mapping[str, Any],
        Mapping[str, Any],
        Mapping[str, Any],
        Mapping[str, dict[str, Any]],
    ],
    tuple[float, float, float] | None,
]


@dataclass(frozen=True)
class AttachmentAnchorContribution:
    """Descriptor for a parametric attachment anchor on a target component type.

    Plugins register anchor types for target component types (e.g., ``wing_surface`` on
    ``org.setuav.core:lifting-surface``). Core's Transform editor displays the anchor's
    fields under Reference Frame and applies the resolved base point plus ``anchor.offset``
    into ``component['transform']['position']`` during component derivation.
    """

    id: str
    name: str
    target_type: str
    fields: tuple[ParameterField, ...] | Callable[[Mapping[str, Any]], tuple[ParameterField, ...]]
    create_default: Callable[[], dict[str, Any]]
    resolve: AnchorResolver
    on_field_changed: Callable[[dict[str, Any], str, Any], None] | None = None
    # Optional condition on the target, given with the project's components by id,
    # for the anchor to be offered and resolved there.
    available_when: Callable[[Mapping[str, Any], Mapping[str, Mapping[str, Any]]], bool] | None = (
        None
    )
    # Optional whitelist of attached component type IDs allowed to use this anchor.
    component_types: frozenset[str] | tuple[str, ...] | None = None


#: Callback that contributes virtual nodes beneath a component.
ComponentTreeProvider = Callable[
    [dict[str, Any]],
    tuple[ComponentTreeNodeContribution, ...],
]

#: Callback that contributes context-menu commands for a component.
ComponentMenuProvider = Callable[
    [dict[str, Any]],
    tuple[ComponentMenuItemContribution, ...],
]


#: Callback that contributes plugin-owned nodes beneath the project root.
ProjectTreeProvider = Callable[
    ["ProjectDocument"],
    tuple[ProjectTreeNodeContribution, ...],
]


@dataclass(frozen=True)
class ToolbarMenuItemContribution:
    """Command inside a contributed toolbar popup menu.

    @ingroup contributions
    @param title User-visible command label.
    @param callback Function invoked when the command is selected.
    @param icon Optional icon name or file path.
    @param enabled_when Optional predicate evaluated during UI refresh.
    """

    title: str
    callback: Callable[[], None]
    icon: IconSource = None
    enabled_when: Callable[[], bool] | None = None


@dataclass(frozen=True)
class ToolbarContribution:
    """Action displayed in the main application toolbar.

    Supply exactly one action form: ``callback``, ``command``, or one or more
    ``menu_items``. Ordering is optional.

    @ingroup contributions
    @param id Globally unique, stable toolbar item identifier.
    @param title User-visible item label.
    @param icon Optional icon name or file path.
    @param callback Function invoked directly by the item.
    @param command Existing application command identifier to invoke.
    @param menu_items Commands displayed in a popup menu.
    @param enabled_when Optional predicate evaluated during UI refresh.
    @param group Toolbar group name.
    @param order Sort priority within the group.
    @exception ValueError If conflicting or missing action forms are supplied.
    """

    id: str
    title: str
    icon: IconSource = None
    callback: Callable[[], None] | None = None
    command: str | None = None
    menu_items: tuple[ToolbarMenuItemContribution, ...] = ()
    enabled_when: Callable[[], bool] | None = None
    group: str = "default"
    order: int = 0
    checkable: bool = False
    checked_when: Callable[[], bool] | None = None

    def __post_init__(self) -> None:
        action_forms = sum(
            (
                self.callback is not None,
                self.command is not None,
                bool(self.menu_items),
            )
        )
        if action_forms != 1:
            raise ValueError(
                "Toolbar contributions require exactly one of callback, command, or menu_items"
            )


@dataclass(frozen=True)
class ToolContribution:
    """Command added to the Tools menu.

    @ingroup contributions
    @param title User-visible command label.
    @param callback Function invoked when the command is selected.
    @param group Optional Tools submenu name.
    @param icon Optional icon name or file path.
    @param shortcut Optional Qt key-sequence string.
    """

    title: str
    callback: Callable[[], None]
    group: str | None = None
    icon: IconSource = None
    shortcut: str | None = None


@dataclass(frozen=True)
class ActionContribution:
    """Command inserted into an application menu path.

    @ingroup contributions
    @param menu Slash-separated menu path such as ``Tools/Analysis``.
    @param title User-visible command label.
    @param callback Function invoked when the command is selected.
    @param icon Optional icon name or file path.
    @param shortcut Optional Qt key-sequence string.
    """

    menu: str
    title: str
    callback: Callable[[], None]
    icon: IconSource = None
    shortcut: str | None = None


@dataclass(frozen=True)
class SceneContribution:
    """A layer of the 3D Viewer that Studio fills from the project.

    ``objects(project)`` returns the scene objects of the layer; Studio calls it
    whenever the project changes, puts the objects on the layer named ``id``,
    removes those that went, and removes the layer when the plugin that
    registered it is deactivated. Objects are plain data of
    ``setuav_studio.scene`` and need no Qt. A ``ValueError`` from ``objects``
    empties the layer and is reported in the status bar.

    @ingroup contributions
    @param id Layer id, unique among the layers.
    @param name Layer name shown to the user.
    @param objects The layer's scene objects for a project.
    """

    id: str
    name: str
    objects: Callable[["ProjectDocument"], Iterable["SceneObject"]]


@dataclass(frozen=True)
class RecordTypeContribution:
    """A type of record: data a plugin keeps about a component, or about the project.

    A record is no component: it has no place, mass or attachments, only its
    parameters and the component it is about, its ``target``; a project-wide
    record has none. Studio keeps records in the project's ``records`` list,
    reads and writes their parameters through their fields as for components,
    names them in formulas by their id, deletes a record with its target, and
    reports one whose other component references are broken. The plugin that
    registers the type shows and draws its records.

    @ingroup contributions
    @param id ``<plugin id>:<name>``, e.g. ``com.acme.tools:hinge``: a project's
        records tell which plugin they need by it, and are named by its end, as
        ``main-wing-hinge``.
    @param name Human-readable name.
    @param fields The parameter fields of its records, or a function giving those
        of one record as it is now.
    @param targets Component types a record of this type can be about; empty for
        any type.
    @param project_wide Whether a record of this type is about the project, with
        no target.
    @param single Whether there is at most one record of this type on a component,
        or in the project for a project-wide type.
    @param new_parameters The parameters a new record starts with, where its fields'
        defaults do not do: ``new_parameters(project, target)``, ``target`` the id of
        the component it is about.
    @param cannot_add Why a record cannot be about a component now, for a reason
        ``targets`` and ``single`` do not cover: ``cannot_add(project, target)`` gives a
        sentence, empty when it can.
    @param icon Optional icon name or file path.
    """

    id: str
    name: str
    fields: "tuple[ParameterField, ...] | Callable[[Mapping[str, Any]], tuple[ParameterField, ...]]" = ()
    targets: tuple[str, ...] = ()
    project_wide: bool = False
    single: bool = False
    new_parameters: "Callable[[ProjectDocument, str], Mapping[str, Any]] | None" = None
    cannot_add: "Callable[[ProjectDocument, str], str] | None" = None
    icon: IconSource = None


@dataclass(frozen=True)
class CatalogContribution:
    """Things a script picks for a component or record, such as the screws of a joint:
    ``from setuav_studio.catalog import screws``.

    @ingroup contributions
    @param name What scripts call it, e.g. ``screws``.
    @param entries Gives what there is now: the title of each by its id.
    @param pick The id of the operation that puts one in: its inputs are the ``record``,
        a component or record, the ``path`` within it, such as ``lugs[0].fastener``, and
        the ``entry``'s id. None when a field has the id as its value, such as an airfoil.
    @param named Whether scripts pick one by its id, a name such as ``iso7046_m3``. Those
        of a large catalog are only searched for.
    @param fields What is read of an entry, such as a motor's ``kv``.
    @param values Gives the values of ``fields``, by key, of the entry with an id.
    @param sets The component or record type, and what a script sets of one to an entry,
        where that is no field of it: ``motor`` of a propulsor.
    """

    name: str
    entries: Callable[[], Mapping[str, str]]
    pick: str | None
    named: bool = True
    fields: tuple[ParameterField, ...] = ()
    values: Callable[[str], Mapping[str, Any]] | None = None
    sets: tuple[str, str] | None = None

    def search(self, text: str) -> dict[str, str]:
        """The titles, by id, of the entries whose id and title hold every word of
        ``text``, case ignored."""
        words = text.lower().split()
        return {
            entry: title
            for entry, title in self.entries().items()
            if all(word in f"{title} {entry}".lower() for word in words)
        }


@dataclass(frozen=True)
class OperationContribution:
    """Something Studio can do, written once for scripts, the command line and MCP.

    ``run(session, inputs)`` does it on the session's project with the inputs,
    checked by ``inputs``' fields, and returns JSON-ready data. A mutating
    operation is one undoable step, rolled back as a whole when it raises; it
    raises :class:`setuav_studio.operations.OperationError` with a code when it
    cannot do what it was asked.

    @ingroup contributions
    @param id ``<group>.<verb>``, lowercase with underscores, e.g. ``field.set``.
        Studio's groups (``project``, ``types``, ``component``, ``field``,
        ``row``, ``record``, ``analysis``, ``output``, ``constant``, ``catalog``)
        are its own.
    @param title Short name, also the undo step's text, e.g. ``Set Field``.
    @param description What it does and returns, for help texts and tools.
    @param run The function that does it.
    @param inputs Its inputs; an input that is not ``optional`` is required.
    @param mutates Whether it changes the project, or what is saved of it.
    @param undoable Whether a mutating operation is one undo step; those that are
        not, such as saving, undoing and redoing, run outside a step.
    @param makes_output Whether it makes an output with
        :meth:`setuav_studio.operations.Session.run_output` and returns what
        ``output.get`` gives of it, with a list of ``warnings`` if it has any; a
        script gets the output itself.
    """

    id: str
    title: str
    description: str
    run: Callable[["Session", dict[str, Any]], Any]
    inputs: tuple[ParameterField, ...] = ()
    mutates: bool = False
    undoable: bool = True
    makes_output: bool = False
