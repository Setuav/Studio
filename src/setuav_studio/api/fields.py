"""Reading and setting the fields of components, records and analyses."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from copy import deepcopy
from typing import TYPE_CHECKING, Any, cast

from .common_fields import CommonFieldsAPI
from .contributions import ParameterField, TableParameterField
from .placement import PlacementAPI

if TYPE_CHECKING:
    from setuav_studio.solver.base import SolverConfig
    from setuav_studio.solver.results import SolverResult


class FieldsAPI(PlacementAPI, CommonFieldsAPI):
    """The fields of an item, their values and formulas.

    A cell of a table is a field too, named by its row, counted from 0, and its
    column: ``stations[0].chord``, and ``segments[2].sections[0].width`` in a table
    that is a column of another. Formulas name it the same.
    """

    def fields(self, item: Mapping[str, Any] | SolverConfig) -> tuple[ParameterField, ...]:
        """Every field of a component (its type's, then where it sits), of a record or
        of an analysis, as it is now. A part that only shapes the one it is on, such as
        a tip cap, sits and weighs with that one."""
        from setuav_studio.solver.base import SolverConfig

        if isinstance(item, SolverConfig):
            return self.analysis_fields(item)
        if self._is_record(item):
            return self.record_fields(item)
        contribution = self.get_component_type(str(item.get("type") or ""))
        if contribution is not None and contribution.parameters_only:
            return (*self.component_fields(item), *self.mirror_fields(item))
        return (
            *self.component_fields(item),
            *self.transform_fields(item),
            *self.mirror_fields(item),
            *self.mass_fields(item),
            *self.envelope_fields(item),
        )

    def _plugin_of(self, item: Mapping[str, Any] | SolverConfig | SolverResult) -> str | None:
        """The plugin that registered the type of a component or record, or the solver of
        an analysis or result; None for Studio's own."""
        if not isinstance(item, Mapping):
            return self._owner("solver", item.solver_id)
        kind = "record_type" if self._is_record(item) else "component_type"
        return self._owner(kind, str(item.get("type")))

    def field(self, item: Mapping[str, Any] | SolverConfig, key: str) -> ParameterField:
        """The field ``key`` of a component, a record or an analysis as it is now.

        @throws KeyError It has no such field, or the table no such column.
        @throws ValueError The table has no such row.
        """
        data = self._item_data(item)
        name, bracket, rest = key.partition("[")
        found = next((field for field in self.fields(item) if field.key == name), None)
        if found is None:
            raise KeyError(f"{data.get('name') or data.get('id')} has no field {name!r}")
        while bracket:
            row, dot, rest = rest.partition("].")
            if not isinstance(found, TableParameterField) or not row.isdigit() or not dot:
                raise KeyError(f"{key!r} names no cell of a table")
            column, bracket, rest = rest.partition("[")
            table, place = found, f"{found.key}[{row}].{column}"
            found = next((cell for cell in table.cells(data, int(row)) if cell.key == place), None)
            if found is None:
                raise KeyError(f"{table.label} row {int(row) + 1} has no column {column!r}")
        return found

    def row_fields(
        self, item: Mapping[str, Any] | SolverConfig, key: str, index: int
    ) -> tuple[ParameterField, ...]:
        """The cells of row ``index`` of the table field ``key``, as they are now.

        @throws KeyError The item has no such field, or it is no table.
        @throws ValueError The table has no such row.
        """
        table = self.field(item, key)
        if not isinstance(table, TableParameterField):
            raise KeyError(f"{table.label} is no table")
        return table.cells(self._item_data(item), index)

    def get_field(self, component: Mapping[str, Any] | SolverConfig, key: str) -> Any:
        """The value of the parameter field ``key`` of ``component``, or of a record or
        an analysis: measured when the field measures it, else as it is kept.

        @throws KeyError The component has no such field.
        @throws ValueError The value cannot be read, or the table has no such row.
        """
        field = self.field(component, key)
        value = field.value(self._shown(component, field, key), self._components_by_id())
        if field.names_components and isinstance(value, str) and self._project is not None:
            from setuav_studio.model.symbol import build_component_symbol_map

            return build_component_symbol_map(self._project.data).to_display(value)
        return value

    def set_field(
        self,
        component: dict[str, Any] | SolverConfig,
        key: str,
        value: Any = None,
        *,
        formula: str | None = None,
    ) -> None:
        """Set the parameter field ``key`` of ``component``, or of a record or an
        analysis, to ``value``, or to the ``formula`` it is evaluated from, as one
        undoable edit.

        A formula names components by their formula symbols, as the editors show
        them; it is stored with their ids, as the editors store it, so it holds
        when a component is renamed. Its value is evaluated and stored with it, and
        Studio evaluates it again with the others; a value clears the expression.

        The project's own component or record is set, the one ``component``, it
        or a copy of it, names by its id.

        @throws KeyError The project has no such component or record, or it no such
            field.
        @throws ValueError The field is read-only now, what it is kept in cannot be
            read, the table has no such row, the value is not one it takes, or the
            formula does not evaluate to a number.
        """
        if isinstance(component, dict):
            component = self._live_item(component)
        field = self.field(component, key)
        field.read(self._field_base(component, field))
        measured_only = field.measure is not None and field.apply is None
        if field.readonly or (formula is None and measured_only):
            raise ValueError(f"{field.label} is not set directly: it is computed or read-only")
        if formula is None:
            value = field.check(value)
            if field.names_components and isinstance(value, str) and self._project is not None:
                from setuav_studio.model.symbol import build_component_symbol_map

                value = build_component_symbol_map(self._project.data).to_storage(value)
            if field.unique:
                self._check_name(component, key, value)
        else:
            # A formula result outside the limits is kept; the expression diagnostics
            # report it, as they do when its inputs change.
            formula, value = self._field_formula_value(field, formula)

        def apply_to(target: dict[str, Any]) -> None:
            self._keep_rows(target, key)
            base = self._field_base(target, field, create=True)
            field.put(target, base, value, formula, self._components_by_id())

        self._edit_item(component, f"Set {field.label}", apply_to)

    def field_formula(self, component: Mapping[str, Any] | SolverConfig, key: str) -> str | None:
        """The formula of the field ``key`` of ``component``, or of a record or an
        analysis, as the editors show it, with formula symbols; None when it holds a
        value.

        @throws KeyError The component has no such field.
        """
        from setuav_studio.model.expression import get_expression
        from setuav_studio.model.symbol import build_component_symbol_map

        field = self.field(component, key)
        node = field.container(self._field_base(component, field))
        formula = get_expression(node, field.location[-1]) if isinstance(node, dict) else None
        if formula is None or self._project is None:
            return formula
        return build_component_symbol_map(self._project.data).to_display(formula)

    def unreadable(self, item: Mapping[str, Any]) -> str | None:
        """Why the values of a component or record cannot be read, such as text kept
        where its fields expect a mapping; None when they can be. Its fields cannot
        set such an item right, so it gets no editor and gives no formula values."""
        for field in self.fields(item):
            try:
                field.read(self._field_base(item, field))
            except ValueError as error:
                return str(error)
        return None

    def _shown(
        self, item: Mapping[str, Any] | SolverConfig, field: ParameterField, key: str
    ) -> Mapping[str, Any]:
        """The data to read ``field``, named ``key``, from: the item's, or a copy with
        the default rows a table shows while it keeps none."""
        data = self._item_data(item)
        if "[" not in key or field.container(self._field_base(item, field)) is not None:
            return data
        shown = deepcopy(data)
        self._keep_rows(shown, key)
        return shown

    def _keep_rows(self, item: dict[str, Any], key: str) -> None:
        """Keep in ``item`` the default rows of each table the cell ``key`` is in, which
        shows them while it keeps none."""
        end = key.find("[")
        while end >= 0:
            table = self.field(item, key[:end])
            base = self._field_base(item, table, create=True)
            node = table.container(base)
            if node is None or table.location[-1] not in node:
                table.write(base, deepcopy(list(table.default or ())))
            end = key.find("[", end + 1)

    def _check_name(self, item: Mapping[str, Any] | SolverConfig, key: str, value: Any) -> None:
        """Refuse ``value`` as the name of its row, the cell ``key``, when it is empty or
        another row has it. Only that row must differ: rows named the same before are
        set right one at a time."""
        place, _, column = key.rpartition("].")
        name, _, index = place.rpartition("[")
        table = self.field(item, name)
        label = self.field(item, key).label
        if value in (None, ""):
            raise ValueError(f"{table.label} row {int(index) + 1}: {label} cannot be empty")
        others = set(range(len(self.get_field(item, name)))) - {int(index)}
        if any(self.get_field(item, f"{name}[{row}].{column}") == value for row in others):
            raise ValueError(f"{table.label} has another row with the {label} {value!r}")

    def _field_base(
        self, item: Mapping[str, Any] | SolverConfig, field: ParameterField, *, create: bool = False
    ) -> Any:
        """Where ``field``'s path starts in ``item``: its parameters, created when
        ``create`` asks for them, or the item itself."""
        data = self._item_data(item)
        if not field.in_parameters:
            return data
        if create:
            return cast(dict[str, Any], data).setdefault("parameters", {})
        return data.get("parameters") or {}

    def _field_formula_value(self, field: ParameterField, formula: str) -> tuple[str, Any]:
        """``formula`` of ``field`` as it is stored, with component ids, and its value."""
        from setuav_studio.model.expression import (
            ExpressionEvaluationError,
            evaluate_numeric_input,
        )
        from setuav_studio.model.symbol import build_component_symbol_map

        if not field.takes_formula:
            raise ValueError(f"{field.label} does not take a formula")
        formula = formula.strip()
        if not formula.removeprefix("=").strip():
            raise ValueError(f"{field.label} formula cannot be empty")
        if not formula.startswith("="):
            formula = f"={formula}"
        scope: dict[str, Any] = {}
        if self._project is not None:
            formula = build_component_symbol_map(self._project.data).to_storage(formula)
            scope = self._project.get_scope(api=self)
        try:
            number, _ = evaluate_numeric_input(formula, scope)
        except (ExpressionEvaluationError, ValueError) as error:
            raise ValueError(f"{field.label} formula {formula!r}: {error}") from error
        value = field.check(round(number) if field.field_type is int else number, limits=False)
        return formula, value

    def _item_data(self, item: Mapping[str, Any] | SolverConfig) -> dict[str, Any]:
        """The data of a component or record; of an analysis, what the project keeps
        for it now, whichever copy of its ``SolverConfig`` names it.

        @throws KeyError The project has no such analysis.
        """
        from setuav_studio.solver.base import SolverConfig

        if not isinstance(item, SolverConfig):
            return cast(dict[str, Any], item)
        configs = self._project.data.get("solver_configs") if self._project else None
        stored = configs.get(item.config_id) if isinstance(configs, dict) else None
        if not isinstance(stored, dict):
            raise KeyError(f"No analysis {item.config_id!r} in the project")
        return stored

    def _live_item(self, item: dict[str, Any]) -> dict[str, Any]:
        """The project's own component or record that ``item``, it or a copy of it,
        names by its id.

        @throws KeyError The project has no such component or record.
        """
        item_id = str(item.get("id") or "")
        record = self._is_record(item)
        live = None
        if self._project is not None:
            live = (
                self._project.get_record(item_id)
                if record
                else self._project.get_component(item_id)
            )
        if live is None:
            raise KeyError(f"No {'record' if record else 'component'} {item_id!r} in the project")
        return live

    def _edit_item(
        self,
        item: dict[str, Any] | SolverConfig,
        description: str,
        apply_to: Callable[[dict[str, Any]], None],
    ) -> None:
        """Apply ``apply_to`` to the project's component, record or analysis ``item``
        names as one undoable edit; a component its type would refuse after it, as
        ``ComponentTypeContribution.refusal`` says, is left as it was."""
        from setuav_studio.solver.base import SolverConfig

        if isinstance(item, SolverConfig):
            stored = self._item_data(item)
            self.edit_project(description, lambda: apply_to(stored))
            return
        live = self._live_item(item)
        contribution = self._component_types.get(str(live.get("type") or ""))
        if contribution is not None and contribution.check is not None:
            trial = deepcopy(live)
            apply_to(trial)
            error = contribution.refusal(trial, live, self._components_by_id())
            if error is not None:
                raise ValueError(error)
        self.edit_project(description, lambda: apply_to(live))
