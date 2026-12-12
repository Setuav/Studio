"""Wing sections and their root and tip profiles in the Lifting Surface Editor."""

from __future__ import annotations

import re
import weakref
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QTableWidgetItem,
    QToolButton,
    QWidget,
)

from setuav_studio.model.expression import get_expression, set_expression
from setuav_studio.ui.style.theme import set_text_style
from setuav_studio.ui.widget.button import set_native_button
from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input, set_table_spinbox
from setuav_studio.ui.widget.table import ExpressionPropertyCell

from ...engine.airfoil import parse_airfoil_dat, sample_airfoil_points
from ...engine.lifting_surface_layout import (
    append_section,
    delete_section,
    section_root,
    split_section,
)
from .host import LiftingSurfaceEditorHost

# The sections table columns after the section number: key, header and quantity.
# A section's chord is its tip chord; section 1's root chord is the planform's.
_SECTION_COLUMNS = (
    ("span", "Span", "length"),
    ("chord", "Chord", "length"),
    ("sweep", "Sweep", "angle"),
    ("dihedral", "Dihedral", "angle"),
    ("twist", "Twist", "angle"),
)

# A typed NACA code: "2412", "NACA 2412" or "naca23012".
_NACA_INPUT = re.compile(r"(?:naca\s*)?([0-9]{4,5})", re.IGNORECASE)
_AIRFOIL_TOOLTIP = "Type a NACA 4- or 5-digit code (e.g. 2412) or load a .dat file"


# Value range of each airfoil shaping field, as its cell shows it.
_SHAPING_RANGES = {
    "te_thickness": (0.0, 0.05),
    "thickness_scale": (0.1, 3.0),
    "camber_scale": (0.0, 3.0),
}


def _column_target(section: dict[str, Any], key: str) -> dict[str, Any]:
    """The dict a sections table column edits: the tip profile holds the chord."""
    return section["tip"] if key == "chord" else section


class _AirfoilCell(QWidget):
    """An airfoil value cell: the airfoil's name, which takes a typed NACA code,
    and a button that loads a .dat coordinates file."""

    focused = Signal()
    code_entered = Signal(str)
    load_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.line_edit = QLineEdit(self)
        self.line_edit.setToolTip(_AIRFOIL_TOOLTIP)
        self.line_edit.installEventFilter(self)
        self.line_edit.editingFinished.connect(
            lambda: self.code_entered.emit(self.line_edit.text())
        )
        layout.addWidget(self.line_edit, 1)

        self.load_button = QToolButton(self)
        set_native_button(self.load_button, "fa6s.folder-open")
        self.load_button.setText("Load .dat…")
        self.load_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.load_button.setToolTip("Load the airfoil from a .dat coordinates file")
        self.load_button.clicked.connect(self.load_requested)
        layout.addWidget(self.load_button)

    def set_airfoil(self, label: str) -> None:
        """Show the airfoil ``label`` and clear any error."""
        self.clear_error()
        self.line_edit.setText(label)
        self.line_edit.setCursorPosition(0)

    def set_error(self, message: str) -> None:
        """Mark the typed text erroneous, as a number cell marks a bad value."""
        self.setProperty("expressionError", True)
        self.line_edit.setProperty("expressionError", True)
        set_text_style(self.line_edit, color="support-error", bold=True)
        self.line_edit.setToolTip(message)

    def clear_error(self) -> None:
        self.setProperty("expressionError", False)
        self.line_edit.setProperty("expressionError", False)
        set_text_style(self.line_edit)
        self.line_edit.setToolTip(_AIRFOIL_TOOLTIP)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.line_edit and event.type() == QEvent.Type.FocusIn:
            self.focused.emit()
        return super().eventFilter(watched, event)


class SectionsSectionMixin(LiftingSurfaceEditorHost):
    """The wing's sections and the root and tip profile of the selected section."""

    # -------------------------------------------------------------------------
    # UI Sections Creation
    # -------------------------------------------------------------------------

    def _create_sections_section(self) -> None:
        """Section list table and section action buttons."""
        layout = self._create_section("Sections", "mdi6.vector-polygon")

        self.sections_table = self._table(["#", *(label for _key, label, _q in _SECTION_COLUMNS)])
        self.sections_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.sections_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.sections_table.currentCellChanged.connect(self._on_section_selected)
        self.sections_table.itemSelectionChanged.connect(self._on_sections_selection_changed)
        layout.addWidget(self.sections_table)

        section_actions = QHBoxLayout()
        section_actions.setContentsMargins(0, 2, 0, 2)
        section_actions.setSpacing(4)

        self.split_section_button = self._action_button(
            "split", "Split selected section into two panels", self._split_section
        )
        self.insert_section_button = self._action_button(
            "add", "Insert new connected section at wing tip", self._insert_section
        )
        self.delete_section_button = self._action_button(
            "remove", "Delete selected section", self._delete_section
        )

        for btn in (
            self.split_section_button,
            self.insert_section_button,
            self.delete_section_button,
        ):
            section_actions.addWidget(btn)
        section_actions.addStretch()
        layout.addLayout(section_actions)

    def _create_section_properties_section(self) -> None:
        """Root and tip airfoil of the selected section."""
        props_layout = self._create_section("Section Profiles", "fa6s.sliders")
        self.section_properties_table = self._property_table(
            [
                ("root_airfoil", "Root Airfoil"),
                ("tip_airfoil", "Tip Airfoil"),
            ]
        )
        self.section_properties_table.cellClicked.connect(self._on_section_property_cell_clicked)
        self._airfoil_cells: list[_AirfoilCell] = []
        for row in range(self.section_properties_table.rowCount()):
            cell = _AirfoilCell()
            cell.focused.connect(lambda row=row: self._on_airfoil_cell_focused(row))
            cell.code_entered.connect(
                lambda text, row=row: self._on_airfoil_code_entered(row, text)
            )
            cell.load_requested.connect(lambda row=row: self._load_airfoil_dat(row))
            self.section_properties_table.setCellWidget(row, 1, cell)
            self._airfoil_cells.append(cell)
        props_layout.addWidget(self.section_properties_table)

    def _create_airfoil_shaping_section(self) -> None:
        """Airfoil Shaping: TE blunting, thickness/camber scalers, and dihedral section alignment."""
        layout = self._create_section("Airfoil Shaping", "fa6s.pen-ruler")

        self.airfoil_shaping_table = self._property_table(
            [
                ("section_align", "Section Alignment"),
                ("te_thickness", "TE Thickness"),
                ("thickness_scale", "Thickness Scale"),
                ("camber_scale", "Camber Scale"),
            ]
        )
        layout.addWidget(self.airfoil_shaping_table)

    # -------------------------------------------------------------------------
    # Sections Populating & Loading
    # -------------------------------------------------------------------------

    def _get_sections(self) -> list[dict[str, Any]]:
        return self._geometry()["sections"]

    def _section_cell_changed(self, index: int, key: str) -> Callable[[str], None]:
        editor_ref = weakref.ref(self)

        def on_changed(text: str) -> None:
            editor = editor_ref()
            if editor is not None:
                editor._on_section_value_changed(index, key, text)

        return on_changed

    def _populate_sections(self) -> None:
        was_loading = self._loading
        self._loading = True
        try:
            from setuav_studio.units import get_unit_manager

            um = get_unit_manager()
            sections = self._get_sections()
            self.sections_table.setHorizontalHeaderLabels(
                [
                    "#",
                    *(
                        f"{label} [{um.get_unit_symbol(quantity)}]"
                        for _key, label, quantity in _SECTION_COLUMNS
                    ),
                ]
            )
            self.sections_table.setRowCount(len(sections))

            for row, section in enumerate(sections):
                num_item = QTableWidgetItem(str(row + 1))
                num_item.setFlags(num_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.sections_table.setItem(row, 0, num_item)
                for column, (key, label, quantity) in enumerate(_SECTION_COLUMNS, start=1):
                    target = _column_target(section, key)
                    self.sections_table.setItem(row, column, QTableWidgetItem(""))
                    set_table_spinbox(
                        self.sections_table,
                        row,
                        column,
                        float(target[key]),
                        decimals=1 if quantity == "length" else 2,
                        quantity=quantity,
                        unit=um.get_unit_symbol(quantity),
                        expression=get_expression(target, key),
                        property_key=key,
                        raw_callback=True,
                        on_changed=self._section_cell_changed(row, key),
                        api=self._api,
                        label=f"Section {row + 1} {label}",
                    )

            self._fit_table_height(self.sections_table, len(sections))
            self._update_section_actions()
        finally:
            self._loading = was_loading

    def _update_section_actions(self) -> None:
        self.delete_section_button.setEnabled(len(self._get_sections()) > 1)

    def _on_sections_selection_changed(self) -> None:
        row = self.sections_table.currentRow()
        if row >= 0:
            self._on_section_selected(row, 0)

    def _on_section_selected(
        self, row: int, col: int, prev_row: int = -1, prev_col: int = -1
    ) -> None:
        if row < 0:
            return
        self._section_index = row
        self._load_section(row)
        # Notify 3D renderer about section selection
        comp_id = str(self._component["id"])
        self._api.set_section_selection((comp_id, 0, row))

    def _on_section_property_cell_clicked(self, row: int, _col: int) -> None:
        if not self._loading and row >= 0:
            self._handle_section_property_selection(row)

    def _on_airfoil_cell_focused(self, row: int) -> None:
        if not self._loading:
            self._handle_section_property_selection(row)

    def _handle_section_property_selection(self, row: int) -> None:
        comp_id = str(self._component["id"])
        key = self._property_key(self.section_properties_table, row)
        # The root profile is station i, the tip profile station i + 1.
        station = self._section_index + (1 if key.startswith("tip_") else 0)
        self._api.set_section_selection((comp_id, 0, station))

    def _section_profile(self, index: int, key: str) -> dict[str, Any]:
        """The root or tip profile (chord and airfoil) of section ``index``."""
        geometry = self._geometry()
        if key.startswith("root_"):
            return section_root(geometry["root"], geometry["sections"], index)
        return geometry["sections"][index]["tip"]

    def _load_section(self, idx: int) -> None:
        sections = self._get_sections()
        if not (0 <= idx < len(sections)):
            return

        was_loading = self._loading
        self._loading = True
        try:
            for row, cell in enumerate(self._airfoil_cells):
                key = self._property_key(self.section_properties_table, row)
                airfoil = self._section_profile(idx, key)["airfoil"]
                cell.set_airfoil(self._format_airfoil_label(airfoil))
        finally:
            self._loading = was_loading

    def _load_airfoil_shaping(self) -> None:
        geom = self._geometry()
        shaping = geom.get("airfoil_shaping")
        if not isinstance(shaping, dict):
            shaping = {}

        self._set_property_combo(
            self.airfoil_shaping_table,
            "section_align",
            str(geom.get("section_align", "xz")).lower(),
            [
                ("xz", "Planform Parallel"),
                ("normal", "Dihedral Normal"),
            ],
            self._on_section_align_changed,
        )
        self._set_property_spinbox(
            self.airfoil_shaping_table,
            "te_thickness",
            float(shaping.get("te_thickness", 0.0)),
            min_val=0.0,
            max_val=0.05,
            step=0.002,
            decimals=4,
            suffix=" t/c",
            target_data=shaping,
            raw_callback=True,
            api=self._api,
            on_changed=lambda text: self._on_airfoil_shaping_spinbox_changed("te_thickness", text),
        )
        self._set_property_spinbox(
            self.airfoil_shaping_table,
            "thickness_scale",
            float(shaping.get("thickness_scale", 1.0)),
            min_val=0.1,
            max_val=3.0,
            step=0.05,
            decimals=3,
            suffix="x",
            target_data=shaping,
            raw_callback=True,
            api=self._api,
            on_changed=lambda text: self._on_airfoil_shaping_spinbox_changed(
                "thickness_scale", text
            ),
        )
        self._set_property_spinbox(
            self.airfoil_shaping_table,
            "camber_scale",
            float(shaping.get("camber_scale", 1.0)),
            min_val=0.0,
            max_val=3.0,
            step=0.05,
            decimals=3,
            suffix="x",
            target_data=shaping,
            raw_callback=True,
            api=self._api,
            on_changed=lambda text: self._on_airfoil_shaping_spinbox_changed("camber_scale", text),
        )

    # -------------------------------------------------------------------------
    # Section Mutations
    # -------------------------------------------------------------------------

    def _on_section_value_changed(self, index: int, key: str, text: str) -> None:
        """Store a number or formula typed into a sections table cell."""
        if self._loading:
            return
        column = 1 + [k for k, _label, _q in _SECTION_COLUMNS].index(key)
        widget = self.sections_table.cellWidget(index, column)
        cell = widget if isinstance(widget, ExpressionPropertyCell) else None
        label = _SECTION_COLUMNS[column - 1][1]
        parsed = evaluate_table_cell_input(
            text, self._api, cell=cell, label=f"Section {index + 1} {label}"
        )
        if parsed is None:
            return
        value, expression = parsed

        def change(geometry: dict[str, Any]) -> None:
            target = _column_target(geometry["sections"][index], key)
            set_expression(target, key, expression)
            target[key] = value

        self._edit_layout(f"Change section {index + 1} {label.lower()}", change)
        self._refresh_sections(index)

    def _refresh_sections(self, index: int) -> None:
        """Show the sections, the selected section and the planform after an edit."""
        self._populate_sections()
        index = min(index, len(self._get_sections()) - 1)
        self._section_index = index
        self.sections_table.selectRow(index)
        self._load_section(index)
        self._refresh_planform_table()
        self._refresh_control_surfaces()

    def _split_section(self) -> None:
        idx = self._section_index
        if idx < 0:
            return
        self._edit_layout(
            "Split wing section",
            lambda geometry: split_section(geometry["root"], geometry["sections"], idx),
        )
        self._refresh_sections(idx)

    def _insert_section(self) -> None:
        self._edit_layout(
            "Insert wing section", lambda geometry: append_section(geometry["sections"])
        )
        self._refresh_sections(len(self._get_sections()) - 1)

    def _delete_section(self) -> None:
        idx = self._section_index
        if idx < 0:
            return
        self._edit_layout(
            "Delete wing section", lambda geometry: delete_section(geometry["sections"], idx)
        )
        self._refresh_sections(idx)

    def _on_airfoil_code_entered(self, row: int, text: str) -> None:
        """Store the NACA code typed into an airfoil cell."""
        idx = self._section_index
        if self._loading or not (0 <= idx < len(self._get_sections())):
            return
        key = self._property_key(self.section_properties_table, row)
        cell = self._airfoil_cells[row]
        current = self._section_profile(idx, key)["airfoil"]
        typed = text.strip()
        if typed == self._format_airfoil_label(current):
            cell.clear_error()
            return
        match = _NACA_INPUT.fullmatch(typed)
        try:
            if match is None:
                raise ValueError(f"{typed!r} is not a NACA 4- or 5-digit code such as 2412")
            code = match.group(1)
            # The code must name an airfoil the engine can build.
            sample_airfoil_points(code)
        except ValueError as exc:
            station = "root" if key.startswith("root_") else "tip"
            msg = f"Invalid section {idx + 1} {station} airfoil: {exc}"
            cell.set_error(msg)
            self._api.show_status(msg, "error")
            return
        if code == current:
            cell.set_airfoil(self._format_airfoil_label(current))
            return
        self._set_section_airfoil(row, code)

    def _load_airfoil_dat(self, row: int) -> None:
        """Load an airfoil cell's airfoil from a .dat coordinates file."""
        if not (0 <= self._section_index < len(self._get_sections())):
            return
        self._handle_section_property_selection(row)
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Airfoil Coordinates (.dat / .txt)",
            "",
            "Airfoil Files (*.dat *.txt *.cor *.af);;All Files (*)",
        )
        if not file_path:
            return
        path = Path(file_path)
        try:
            name, points = parse_airfoil_dat(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Airfoil Import", str(error))
            return
        self._set_section_airfoil(
            row,
            {
                "type": "coordinates",
                "name": name or path.stem,
                "points": [list(point) for point in points],
            },
        )

    def _set_section_airfoil(self, row: int, airfoil: str | dict[str, Any]) -> None:
        """Set the root or tip airfoil of the selected section as one edit."""
        idx = self._section_index
        is_root = self._property_key(self.section_properties_table, row).startswith("root_")

        def change(geometry: dict[str, Any]) -> None:
            profile = (
                section_root(geometry["root"], geometry["sections"], idx)
                if is_root
                else geometry["sections"][idx]["tip"]
            )
            profile["airfoil"] = deepcopy(airfoil)

        station = "root" if is_root else "tip"
        self._edit_layout(f"Change section {idx + 1} {station} airfoil", change)
        self._refresh_sections(idx)
        self._handle_section_property_selection(row)

    def _on_section_align_changed(self, value: str) -> None:
        if self._loading:
            return
        geom = self._geometry()

        def change() -> None:
            geom["section_align"] = value

        self._edit_component("Change section alignment", change)

    def _on_airfoil_shaping_spinbox_changed(self, key: str, text: str) -> None:
        if self._loading:
            return
        min_val, max_val = _SHAPING_RANGES[key]
        parsed = evaluate_table_cell_input(
            text,
            self._api,
            cell=self._property_cell(self.airfoil_shaping_table, key),
            label=key,
            min_val=min_val,
            max_val=max_val,
        )
        if parsed is None:
            return
        value, expression = parsed
        geom = self._geometry()
        shaping = geom.setdefault("airfoil_shaping", {})

        def change() -> None:
            shaping[key] = value
            set_expression(shaping, key, expression)

        self._edit_component(f"Change {key}", change)
