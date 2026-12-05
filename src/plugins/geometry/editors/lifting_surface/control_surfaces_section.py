"""Control surface list management for the Lifting Surface Editor."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QTableWidgetItem,
)

from ...engine.control_surface_geometry import surface_span_info
from .host import LiftingSurfaceEditorHost


class ControlSurfacesSectionMixin(LiftingSurfaceEditorHost):
    """Control surface listing and list-action handling inside LiftingSurfaceEditor."""

    # -------------------------------------------------------------------------
    # UI Section Creation
    # -------------------------------------------------------------------------

    def _create_control_surfaces_section(self) -> None:
        layout = self._create_section("Control Surfaces", "geometry_add_control_surface")

        self.control_surfaces_table = self._table(["Name", "Type", "Defl"])
        self.control_surfaces_table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.SelectedClicked
        )
        self.control_surfaces_table.currentCellChanged.connect(self._on_control_surface_selected)
        self.control_surfaces_table.itemSelectionChanged.connect(self._on_cs_selection_changed)
        self.control_surfaces_table.cellChanged.connect(self._update_cs_table_cell)
        layout.addWidget(self.control_surfaces_table)

        cs_actions = QHBoxLayout()
        cs_actions.setContentsMargins(0, 2, 0, 2)
        cs_actions.setSpacing(2)
        self.add_cs_button = self._action_button(
            "add", "Add control surface", self._add_control_surface
        )
        self.duplicate_cs_button = self._action_button(
            "instance", "Duplicate control surface", self._duplicate_control_surface
        )
        self.move_cs_up_button = self._action_button(
            "fa6s.arrow-up", "Move control surface up", self._move_cs_up
        )
        self.move_cs_down_button = self._action_button(
            "fa6s.arrow-down", "Move control surface down", self._move_cs_down
        )
        self.delete_cs_button = self._action_button(
            "remove", "Delete control surface", self._delete_control_surface
        )
        for button in (
            self.add_cs_button,
            self.duplicate_cs_button,
            self.move_cs_up_button,
            self.move_cs_down_button,
            self.delete_cs_button,
        ):
            cs_actions.addWidget(button)
        cs_actions.addStretch()
        layout.addLayout(cs_actions)

    def _surface_span_info(self) -> tuple[float, float, float, float]:
        """Return (semi_span, root_chord, tip_chord, parent_wing_area_dm2) for this lifting surface."""
        return surface_span_info(self._profiles())

    def _refresh_control_surfaces(self) -> None:
        """Refresh the control surfaces list as derived for the current surface."""
        cs_list = self._control_surfaces()
        self._populate_control_surfaces()
        if 0 <= self._control_surface_index < len(cs_list):
            self._load_control_surface(self._control_surface_index)

    # -------------------------------------------------------------------------
    # Control Surface Listing & Selection
    # -------------------------------------------------------------------------

    def _populate_control_surfaces(self) -> None:
        was_loading = self._loading
        self._loading = True
        try:
            cs_list = self._control_surfaces()
            self.control_surfaces_table.setRowCount(len(cs_list))
            for row, cs in enumerate(cs_list):
                for column, value in enumerate(self._cs_table_row_values(row, cs)):
                    item = QTableWidgetItem(value)
                    if column in (1, 2):
                        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    else:
                        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.control_surfaces_table.setItem(row, column, item)

            self._fit_table_height(
                self.control_surfaces_table, len(cs_list), maximum_visible_rows=5
            )
            self._update_cs_actions()
        finally:
            self._loading = was_loading

    def _cs_table_row_values(self, row: int, cs: dict[str, Any]) -> tuple[str, str, str]:
        """Return the (name, type, deflection) cell texts of a control surface list row."""
        from setuav_studio.units import get_unit_manager

        geom = self._cs_geom(cs)
        um = get_unit_manager()
        deflection = um.format_number(float(geom.get("deflection", 0.0)), "angle", 1)
        sign = "+" if float(deflection) > 0.0 else ""
        defl_str = f"{sign}{deflection} {um.get_unit_symbol('angle')}"
        name_label = str(cs.get("name") or cs.get("id") or f"CS_{row + 1}")
        cs_type = str(geom.get("type") or "aileron").capitalize()
        return name_label, cs_type, defl_str

    def _load_control_surface(self, row: int) -> None:
        cs_list = self._control_surfaces()
        if not (0 <= row < len(cs_list)):
            self._control_surface_index = -1
            self._update_cs_actions()
            self._api.set_section_selection(None)
            return

        self._control_surface_index = row
        comp_id = str(self._component["id"])
        self._api.set_section_selection((comp_id, 1, row))
        self._update_cs_actions()

    def _on_cs_selection_changed(self) -> None:
        if not self._loading:
            row = self.control_surfaces_table.currentRow()
            if row >= 0:
                self._load_control_surface(row)

    def _on_control_surface_selected(
        self, row: int, _col: int, _prev_row: int = -1, _prev_col: int = -1
    ) -> None:
        if not self._loading and row >= 0:
            self._load_control_surface(row)

    def _update_cs_table_cell(self, row: int, column: int) -> None:
        cs_list = self._control_surfaces()
        if self._loading or not (0 <= row < len(cs_list)):
            return
        item = self.control_surfaces_table.item(row, column)
        if item is None:
            return
        text_val = item.text().strip()
        cs = cs_list[row]
        geom = self._cs_geom(cs)

        def change() -> None:
            if column == 0:
                cs["name"] = text_val
            elif column == 1:
                geom["type"] = text_val.lower()

        self._edit_control_surface_item(cs, "Edit control surface", change)

    # -------------------------------------------------------------------------
    # List Actions
    # -------------------------------------------------------------------------

    def _unique_component_id(self, components: list[Any], base_id: str) -> str:
        existing = {
            str(comp["id"]) for comp in components if isinstance(comp, dict) and "id" in comp
        }
        if base_id not in existing:
            return base_id
        suffix = 2
        while f"{base_id}-{suffix}" in existing:
            suffix += 1
        return f"{base_id}-{suffix}"

    def _add_control_surface(self) -> None:
        cs_list = self._control_surfaces()
        wing_id = str(self._component["id"])
        project = self._api.project

        semi_span, root_chord, *_ = self._surface_span_info()
        def_start = round(max(semi_span * 0.4, 20.0), 1)
        def_end = round(max(semi_span * 0.85, def_start + 50.0), 1)
        def_chord = round(max(root_chord * 0.25, 10.0), 1)
        span_len = round(max(def_end - def_start, 20.0), 1)
        span_mid = round((def_start + def_end) / 2.0, 1)

        if project and isinstance(project.data.get("components"), list):
            components = project.data["components"]
            existing_ids = {
                str(comp["id"]) for comp in components if isinstance(comp, dict) and "id" in comp
            }
            index = len(cs_list) + 1
            while f"{wing_id}-control_{index}" in existing_ids:
                index += 1
            new_slug = f"control_{index}"
            new_id = f"{wing_id}-{new_slug}"
            new_comp = {
                "kind": "component",
                "id": new_id,
                "name": new_slug.replace("_", " ").title(),
                "type": "org.setuav.core:control-surface",
                "attach_to": wing_id,
                "mass": 25.0,
                "transform": {
                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                    "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
                },
                "envelope": {
                    "shape": "box",
                    "size_mm": {
                        "x": def_chord,
                        "y": span_len,
                        "z": 15.0,
                    },
                    "offset_mm": {
                        "x": round(root_chord * (1.0 - 0.25 / 2.0), 1),
                        "y": span_mid,
                        "z": 0.0,
                    },
                },
                "parameters": {
                    "geometry": {
                        "type": "aileron",
                        "sizing_mode": "ratio",
                        "span_start": def_start,
                        "span_end": def_end,
                        "eta_start": round(def_start / semi_span, 3),
                        "eta_end": round(def_end / semi_span, 3),
                        "chord_fraction": 0.25,
                        "chord": def_chord,
                        "hinge_mode": "constant_ratio",
                        "hinge_sweep": 0.0,
                        "deflection": 0.0,
                        "symmetry_mode": "auto",
                    },
                },
            }

            def change() -> None:
                project.data["components"].append(new_comp)

            self._api.edit_project("Add control surface", change)

        self._populate_control_surfaces()
        insert_at = len(self._control_surfaces()) - 1
        if insert_at >= 0:
            self.control_surfaces_table.selectRow(insert_at)
            self._load_control_surface(insert_at)

    def _duplicate_control_surface(self) -> None:
        idx = self._control_surface_index
        cs_list = self._control_surfaces()
        if not (0 <= idx < len(cs_list)):
            return
        target = deepcopy(cs_list[idx])
        project = self._api.project

        if project and isinstance(project.data.get("components"), list):
            base_id = str(target["id"])
            target["id"] = self._unique_component_id(project.data["components"], f"{base_id}-copy")
            target["name"] = f"{target.get('name', base_id)} (Copy)"

            def change() -> None:
                project.data["components"].append(target)

            self._api.edit_project("Duplicate control surface", change)

        self._populate_control_surfaces()
        insert_at = len(self._control_surfaces()) - 1
        if insert_at >= 0:
            self.control_surfaces_table.selectRow(insert_at)
            self._load_control_surface(insert_at)

    def _move_cs_up(self) -> None:
        idx = self._control_surface_index
        if idx <= 0:
            return
        cs_list = self._control_surfaces()
        target = idx - 1
        project = self._api.project

        def change() -> None:
            if (
                project
                and isinstance(project.data.get("components"), list)
                and cs_list[idx] in project.data["components"]
            ):
                comps = project.data["components"]
                i1 = comps.index(cs_list[idx])
                i2 = comps.index(cs_list[target])
                comps[i1], comps[i2] = comps[i2], comps[i1]

        self._api.edit_project("Move control surface up", change)

        self._populate_control_surfaces()
        self.control_surfaces_table.selectRow(target)
        self._load_control_surface(target)

    def _move_cs_down(self) -> None:
        idx = self._control_surface_index
        cs_list = self._control_surfaces()
        if idx < 0 or idx >= len(cs_list) - 1:
            return
        target = idx + 1
        project = self._api.project

        def change() -> None:
            if (
                project
                and isinstance(project.data.get("components"), list)
                and cs_list[idx] in project.data["components"]
            ):
                comps = project.data["components"]
                i1 = comps.index(cs_list[idx])
                i2 = comps.index(cs_list[target])
                comps[i1], comps[i2] = comps[i2], comps[i1]

        self._api.edit_project("Move control surface down", change)

        self._populate_control_surfaces()
        self.control_surfaces_table.selectRow(target)
        self._load_control_surface(target)

    def _delete_control_surface(self) -> None:
        idx = self._control_surface_index
        cs_list = self._control_surfaces()
        if not (0 <= idx < len(cs_list)):
            return

        self._api.delete_components([str(cs_list[idx]["id"])], "Delete control surface")

        self._populate_control_surfaces()
        new_idx = min(idx, len(self._control_surfaces()) - 1)
        if new_idx >= 0:
            self.control_surfaces_table.selectRow(new_idx)
            self._load_control_surface(new_idx)
        else:
            self._load_control_surface(-1)

    def _update_cs_actions(self) -> None:
        cs_list = self._control_surfaces()
        count = len(cs_list)
        idx = self._control_surface_index
        has_sel = 0 <= idx < count
        self.duplicate_cs_button.setEnabled(has_sel)
        self.move_cs_up_button.setEnabled(has_sel and idx > 0)
        self.move_cs_down_button.setEnabled(has_sel and idx < count - 1)
        self.delete_cs_button.setEnabled(has_sel)
