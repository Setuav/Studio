"""Properties panel editor for a selected Project Parameter / Constant styled as a property table."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import (
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api.events import StudioEvents
from setuav_studio.model.expression import (
    ExpressionEvaluator,
    normalize_equation_input,
)
from setuav_studio.model.parameter import ParameterResolution, ParameterResolver
from setuav_studio.model.scope import build_project_base_scope
from setuav_studio.ui.language import shown
from setuav_studio.ui.widget.section import add_section
from setuav_studio.ui.widget.table import PropertyTableMixin
from setuav_studio.units import get_unit_manager

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI


def _decimals(value: Any) -> int:
    """The decimals that show ``value`` with the digits results have; two at least."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 2
    if value == 0 or not math.isfinite(value):
        return 2
    return max(2, get_unit_manager().result_digits - 1 - math.floor(math.log10(abs(value))))


class ParameterPropertyEditor(PropertyTableMixin, QWidget):
    """Reusable property editor for project constants and parameters matching the application style."""

    def __init__(
        self,
        api: StudioAPI,
        param_item: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._api = api
        self._param_key = str(param_item["key"])
        self._key_history: list[str] = [self._param_key]
        self._resolver = ParameterResolver()
        self._loading = False
        self._current_quantity: str = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(6, 6, 6, 8)
        self._content_layout.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(content)
        layout.addWidget(scroll)

        self._create_general_section()
        self._content_layout.addStretch()
        self._load_data()
        if self._api is not None:
            self._api.on_project_content_changed(self._on_project_content_changed)
            self._api.subscribe(StudioEvents.UNITS_CHANGED, self._on_project_content_changed)

    def _selection_payload(self, value: Any) -> dict[str, Any]:
        return {
            "kind": "parameter",
            "id": f"param_{self._param_key}",
            "key": self._param_key,
            "value": value,
        }

    def _on_project_content_changed(self, _payload: Any = None) -> None:
        if self._loading:
            return
        data = self._get_project_data()
        if not data:
            return
        params = data.get("parameters", {})
        if self._param_key in params:
            self._load_data()
            sel = self._api.current_selection
            if (
                self._api is not None
                and isinstance(sel, dict)
                and sel.get("kind") == "parameter"
                and sel.get("key") in self._key_history
                and sel.get("key") != self._param_key
            ):
                self._api.set_selection(self._selection_payload(params.get(self._param_key)))
            return
        for candidate in reversed(self._key_history):
            if candidate in params:
                self._param_key = candidate
                self._load_data()
                sel = self._api.current_selection
                if (
                    self._api is not None
                    and isinstance(sel, dict)
                    and sel.get("kind") == "parameter"
                    and sel.get("key") in self._key_history
                ):
                    self._api.set_selection(self._selection_payload(params.get(candidate)))
                return

    def _create_general_section(self) -> None:
        # General: the constant's name and its quantity, which decides its unit.
        layout = add_section(self._content_layout, self.tr("General"))
        self.general_table = self._property_table(
            [("name", self.tr("Name")), ("quantity", self.tr("Quantity"))]
        )
        self.general_table.cellChanged.connect(self._on_cell_changed)
        layout.addWidget(self.general_table)
        value_layout = add_section(self._content_layout, self.tr("Value"))
        self.value_table = self._property_table(
            [
                ("value", self.tr("Value / Formula")),
                ("unit", self.tr("Active Unit")),
                ("resolved", self.tr("Resolved Value")),
            ]
        )
        value_layout.addWidget(self.value_table)

    def _get_project_data(self) -> dict[str, Any] | None:
        if self._api.project is None:
            return None
        return self._api.project.data

    def _load_data(self) -> None:
        data = self._get_project_data()
        if not data:
            return
        self._loading = True
        try:
            raw_params: dict[str, Any] = data.get("parameters", {})
            curr_val = raw_params.get(self._param_key, "")
            if isinstance(curr_val, dict):
                val_raw = curr_val.get("value", "")
                self._current_quantity = str(curr_val.get("quantity") or "")
                if not self._current_quantity and curr_val.get("unit"):
                    from setuav_studio.units import get_quantity_for_unit

                    self._current_quantity = get_quantity_for_unit(str(curr_val["unit"])) or ""
            else:
                val_raw = curr_val
                self._current_quantity = ""

            from setuav_studio.units import get_quantity_choices

            um = get_unit_manager()
            self._set_property_value(self.general_table, "name", self._param_key)
            formula = next(
                (p["formula"] for p in self._api.parameters() if p["name"] == self._param_key),
                None,
            )
            text = formula if formula is not None else val_raw
            resolution = self._resolve_parameters(raw_params)
            res_val = resolution.values.get(self._param_key, "—")
            decimals = _decimals(res_val)
            self._set_property_expression(
                self.value_table,
                "value",
                str(text) if text is not None else "",
                decimals=decimals,
                quantity=self._current_quantity or None,
                on_changed=self._on_value_expression_changed,
                on_open_assistant=self._open_assistant,
                raw_callback=True,
            )

            self._set_property_combo(
                self.general_table,
                "quantity",
                self._current_quantity,
                [
                    (key, f"{shown(name)} ({key})" if key else self.tr("Dimensionless (None)"))
                    for key, name in get_quantity_choices()
                ],
                self._on_quantity_changed,
            )

            active_sym = (
                um.get_unit_symbol(self._current_quantity) if self._current_quantity else "—"
            )
            self._set_property_value(self.value_table, "unit", active_sym, editable=False)

            error = self._parameter_error(resolution)
            if error is not None:
                res_str = f"#ERR! {error}"
            elif isinstance(res_val, (int, float)) and not isinstance(res_val, bool):
                res_str = um.format_value(float(res_val), self._current_quantity or None, decimals)
            else:
                res_str = str(res_val)

            self._set_property_value(self.value_table, "resolved", res_str, editable=False)
        finally:
            self._loading = False

    def _resolve_parameters(self, params: dict[str, Any]) -> ParameterResolution:
        data = self._get_project_data()
        base_scope = build_project_base_scope(data, api=self._api) if data is not None else None
        return self._resolver.resolve_all(params, base_scope=base_scope)

    def _parameter_error(self, resolution: ParameterResolution) -> str | None:
        """Return the resolution error message for this editor's parameter, if any."""
        path = f"parameters.{self._param_key}"
        return next((d["message"] for d in resolution.diagnostics if d["path"] == path), None)

    def _open_assistant(self, current_val: str) -> None:
        from PySide6.QtWidgets import QDialog

        from setuav_studio.ui.dialog.expression_dialog import AdvancedExpressionDialog

        dlg = AdvancedExpressionDialog(
            self._api,
            initial_expression=current_val,
            title=self.tr("Formula Assistant — {name}").format(name=self._param_key),
            is_boolean_constraint=False,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_expr = normalize_equation_input(dlg.get_expression())
            self._on_value_expression_changed(new_expr)
            self._load_data()

    def _on_value_expression_changed(self, new_val: Any) -> None:
        if self._loading or not self._get_project_data():
            return
        cell = self._property_cell(self.value_table, "value")
        try:
            if isinstance(new_val, (int, float)) and not isinstance(new_val, bool):
                self._api.set_parameter(self._param_key, new_val)
            elif ExpressionEvaluator.is_expression(str(new_val).strip()):
                self._api.set_parameter(self._param_key, formula=str(new_val).strip())
            else:
                self._api.set_parameter(self._param_key, float(str(new_val).strip()))
        except ValueError as exc:
            msg = self.tr("Invalid parameter value: {error}").format(error=exc)
            if cell is not None:
                cell.set_error(msg)
            self._api.show_status(msg, "error")
            return
        if cell is not None:
            cell.clear_error()
        self._load_data()

    def _on_quantity_changed(self, new_quantity: str) -> None:
        if self._loading or not self._get_project_data():
            return
        new_q = new_quantity.strip()
        self._current_quantity = new_q
        self._api.set_parameter_quantity(self._param_key, new_q or None)
        self._load_data()

    def _on_cell_changed(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        key = self._property_key(self.general_table, row)
        val_text = self._property_text(self.general_table, row)
        data = self._get_project_data()
        if not data:
            return

        raw_params: dict[str, Any] = data.get("parameters", {})

        if key == "name":
            clean_name = val_text.strip()
            if not clean_name:
                if self._api is not None:
                    self._api.show_status(
                        self.tr("Parameter name cannot be empty."), "warning", 3000
                    )
                self._load_data()
                return
            taken = {other for other in raw_params if other != self._param_key}
            if clean_name in taken:
                self._api.show_status(
                    self.tr("There is a parameter {name} already.").format(name=clean_name),
                    "warning",
                    3000,
                )
                self._load_data()
                return
            if clean_name != self._param_key:
                old_key = self._param_key
                # Renamed first: the edit's notification reloads this editor by it.
                self._param_key = clean_name
                try:
                    self._api.rename_parameter(old_key, clean_name)
                except ValueError as exc:
                    self._param_key = old_key
                    self._api.show_status(str(exc), "warning", 3000)
                    self._load_data()
                    return
                if clean_name not in self._key_history:
                    self._key_history.append(clean_name)
                sel = self._api.current_selection
                if (
                    self._api is not None
                    and isinstance(sel, dict)
                    and sel.get("kind") == "parameter"
                    and sel.get("key") == old_key
                ):
                    self._api.set_selection(self._selection_payload(raw_params.get(clean_name)))
