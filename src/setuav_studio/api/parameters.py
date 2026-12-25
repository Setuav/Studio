"""The project's parameters, the named values its formulas use."""

from __future__ import annotations

import keyword
from collections.abc import Iterable
from typing import Any

from .editing import EditingAPI


class ParametersAPI(EditingAPI):
    """Listing, setting, naming and removing parameters."""

    def parameters(self) -> list[dict[str, Any]]:
        """The project's parameters as they resolve now: ``name``, ``value`` (in the
        base unit of its ``quantity``), ``formula`` as the editors show it,
        ``quantity`` and ``error``, None when it resolves."""
        from setuav_studio.model.symbol import build_component_symbol_map

        project = self._project
        if project is None:
            return []
        raw = project.data.get("parameters")
        raw = raw if isinstance(raw, dict) else {}
        resolution = self._resolve_parameters(raw)
        errors = {d["path"]: d["message"] for d in resolution.diagnostics}
        symbols = build_component_symbol_map(project.data)
        listed: list[dict[str, Any]] = []
        for name, entry in raw.items():
            stored = entry.get("value") if isinstance(entry, dict) else entry
            quantity = str(entry.get("quantity") or "") if isinstance(entry, dict) else ""
            is_formula = isinstance(stored, str) and stored.strip().startswith("=")
            listed.append(
                {
                    "name": name,
                    "value": resolution.values.get(name),
                    "formula": symbols.to_display(str(stored)) if is_formula else None,
                    "quantity": quantity or None,
                    "error": errors.get(f"parameters.{name}"),
                }
            )
        return listed

    def add_parameter(self, base: str = "param") -> str:
        """Add a project parameter of 0, named ``<base>_<n>`` with the first number free
        in the formula scope, as one undoable edit; return its name."""
        taken = self._formula_names() | self.formula_scope().keys()
        number = 1
        while f"{base}_{number}" in taken:
            number += 1
        name = f"{base}_{number}"
        self.set_parameter(name, 0.0)
        return name

    def set_parameter(self, name: str, value: Any = None, *, formula: str | None = None) -> None:
        """Set the project parameter ``name`` to the number ``value``, in the base unit
        of its quantity, or to ``formula`` written as the editors show formulas, as
        one undoable edit; a parameter not there is added. It keeps its quantity.

        @throws ValueError The name of a new one is not one formulas can use, or is
            taken, the value is not a finite number, or the parameter would not resolve.
        """
        import math

        from setuav_studio.model.symbol import build_component_symbol_map

        project = self._project
        if project is None:
            raise RuntimeError("No project is open.")
        name = name.strip()
        raw = project.data.get("parameters")
        raw = dict(raw) if isinstance(raw, dict) else {}
        if name not in raw:
            self._check_new_name(name, raw)
        if formula is not None:
            text = formula.strip()
            if not text.removeprefix("=").strip():
                raise ValueError(f"The formula of {name} cannot be empty")
            text = text if text.startswith("=") else f"={text}"
            stored: Any = build_component_symbol_map(project.data).to_storage(text)
        elif isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} takes a number, not {value!r}")
        elif not math.isfinite(float(value)):
            raise ValueError(f"{name} takes a finite number, not {value!r}")
        else:
            stored = value
        current = raw.get(name)
        entry: Any = {**current, "value": stored} if isinstance(current, dict) else stored
        error = next(
            (
                d["message"]
                for d in self._resolve_parameters({**raw, name: entry}).diagnostics
                if d["path"] == f"parameters.{name}"
            ),
            None,
        )
        if error is not None:
            raise ValueError(error)
        self.edit_project(
            f"Set parameter '{name}'",
            lambda: project.data.setdefault("parameters", {}).__setitem__(name, entry),
        )

    def set_parameter_quantity(self, name: str, quantity: str | None) -> None:
        """Give the project parameter ``name`` the quantity ``quantity`` (length, mass,
        ...), or none, as one undoable edit; its stored value stays.

        @throws KeyError The project has no such parameter.
        @throws ValueError The quantity is unknown.
        """
        from setuav_studio.units.quantities import QUANTITIES

        project = self._project
        raw = project.data.get("parameters") if project is not None else None
        if project is None or not isinstance(raw, dict) or name not in raw:
            raise KeyError(f"No parameter {name!r} in the project")
        if quantity and quantity not in QUANTITIES:
            raise ValueError(f"Unknown quantity {quantity!r}: expected one of {sorted(QUANTITIES)}")
        current = raw[name]
        value = current.get("value", current) if isinstance(current, dict) else current
        entry: Any = {"value": value, "quantity": quantity} if quantity else value
        self.edit_project(f"Change quantity of '{name}'", lambda: raw.__setitem__(name, entry))

    def rename_parameter(self, name: str, new_name: str) -> None:
        """Rename the project parameter ``name`` to ``new_name`` and the formulas that
        use it, as one undoable edit.

        @throws KeyError The project has no such parameter.
        @throws ValueError The new name is not one formulas can use, or is taken, or
            is a built-in's that a formula reads.
        """
        from setuav_studio.model.expression import (
            STANDARD_SYMBOLS,
            rewrite_project_expression_identifiers,
            rewrite_project_formulas,
            rewrite_root_identifiers,
        )
        from setuav_studio.model.symbol import build_component_symbol_map

        project = self._project
        raw = project.data.get("parameters") if project is not None else None
        if project is None or not isinstance(raw, dict) or name not in raw:
            raise KeyError(f"No parameter {name!r} in the project")
        new_name = new_name.strip()
        if new_name == name:
            return
        self._check_new_name(new_name, [other for other in raw if other != name])
        clean = new_name.replace("-", "_")

        def check_meaning(formula: str, own_names: frozenset[str]) -> str:
            reads = rewrite_root_identifiers(formula, {clean: f"{clean}_"}) != formula
            if clean in own_names or (clean in STANDARD_SYMBOLS and reads):
                shown = build_component_symbol_map(project.data).to_display(formula)
                raise ValueError(f"{new_name!r} already means something else in {shown!r}")
            return formula

        rewrite_project_formulas(project.data, check_meaning)

        def change() -> None:
            renamed = {new_name if key == name else key: entry for key, entry in raw.items()}
            raw.clear()
            raw.update(renamed)
            rewrite_project_expression_identifiers(
                project.data,
                {name: new_name, name.replace("-", "_"): new_name.replace("-", "_")},
            )

        self.edit_project(f"Rename parameter '{name}' to '{new_name}'", change)

    def remove_parameter(self, name: str) -> None:
        """Remove the project parameter ``name`` as one undoable edit; formulas that use
        it then report it missing.

        @throws KeyError The project has no such parameter.
        """
        project = self._project
        raw = project.data.get("parameters") if project is not None else None
        if project is None or not isinstance(raw, dict) or name not in raw:
            raise KeyError(f"No parameter {name!r} in the project")
        self.edit_project(f"Delete parameter '{name}'", lambda: raw.pop(name))

    def _check_new_name(self, name: str, others: Iterable[str]) -> None:
        """Refuse ``name`` for a new parameter beside ``others`` when formulas cannot use
        it, or something else in the project has it."""
        from setuav_studio.model.scope import build_project_base_scope

        clean = name.replace("-", "_")
        if not clean.isidentifier() or keyword.iskeyword(clean):
            raise ValueError(f"{name!r} is not a name formulas can use")
        same = next((other for other in others if other.replace("-", "_") == clean), None)
        if same is not None:
            raise ValueError(f"Parameter '{same}' already exists.")
        if self._project is not None and clean in build_project_base_scope(
            self._project.data, api=self
        ):
            raise ValueError(f"{name!r} already names something else in formulas")

    def _resolve_parameters(self, raw: dict[str, Any]) -> Any:
        from setuav_studio.model.parameter import ParameterResolver
        from setuav_studio.model.scope import build_project_base_scope

        project = self._project
        base = build_project_base_scope(project.data, api=self) if project is not None else None
        return ParameterResolver().resolve_all(raw, base_scope=base)
