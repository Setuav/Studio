"""Lifting surface selector table and selected-section editor."""

from __future__ import annotations

import weakref
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCompleter,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.model.expression import get_expression, set_expression
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.style.carbon import TextRole
from setuav_studio.ui.style.theme import set_text_style
from setuav_studio.ui.widget.button import set_native_button
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input

from ....engine.airfoil import (
    database_airfoil_names,
    parse_airfoil_dat,
    resolve_airfoil_input,
)
from ....engine.lifting_surface_layout import (
    SECTION_DEPENDENT_GROUPS,
    SECTION_PARAM_KEYS,
    SECTION_PARAM_LABELS,
    SECTION_PARAM_UNITS,
    append_section,
    delete_section,
    layout_planform,
    section_drivers,
    section_parameters,
    section_root,
    set_section_drivers,
    set_section_value,
    split_section,
)
from .airfoil_popup import pick_airfoil
from .host import LiftingSurfaceEditorHost
from .planform_driver_table import DriverPlanformTable

# Row 0 of sections_table selects the whole surface; rows 1..N select sections 0..N-1.
WHOLE_SURFACE_ROW = 0
WHOLE_SURFACE_LABEL = "Whole Surface"

# The selected section's angle rows: key and label.
_SECTION_ANGLES = {"sweep": "Sweep", "dihedral": "Dihedral", "twist": "Twist"}

_AIRFOIL_TOOLTIP = (
    "Type a NACA 4- or 5-digit code (e.g. 2412), a database airfoil name "
    "(e.g. sd7037, clarky, mh32), or load a .dat file"
)


# Value range of each airfoil shaping field, as its cell shows it.
_SHAPING_RANGES = {
    "te_thickness": (0.0, 0.05),
    "thickness_scale": (0.1, 3.0),
    "camber_scale": (0.0, 3.0),
}


class _AirfoilCell(QWidget):
    """An airfoil value cell with inline entry, a searchable database picker,
    and a button that loads an external .dat coordinates file."""

    focused = Signal()
    code_entered = Signal(str)
    browse_requested = Signal()
    load_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.line_edit = QLineEdit(self)
        self.line_edit.setToolTip(_AIRFOIL_TOOLTIP)
        completer = QCompleter(list(database_airfoil_names()), self.line_edit)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.activated.connect(lambda text: self.code_entered.emit(text))
        self.line_edit.setCompleter(completer)
        self.line_edit.installEventFilter(self)
        self.line_edit.editingFinished.connect(
            lambda: self.code_entered.emit(self.line_edit.text())
        )
        layout.addWidget(self.line_edit, 1)

        self.select_button = QToolButton(self)
        set_native_button(self.select_button, "catalog")
        self.select_button.setText("Select")
        self.select_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.select_button.setToolTip("Browse and search the airfoil database")
        self.select_button.clicked.connect(self.browse_requested)
        layout.addWidget(self.select_button)

        self.load_button = QToolButton(self)
        set_native_button(self.load_button, "folder--open")
        self.load_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.load_button.setToolTip("Load airfoil from a .dat coordinates file")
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
        set_text_style(self.line_edit, role=TextRole.HEADING, color="support-error")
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
    """Master selector (Whole Surface + Sections) and the selected section's editor."""

    # -------------------------------------------------------------------------
    # UI Sections Creation
    # -------------------------------------------------------------------------

    def _create_sections_selector(self) -> None:
        """Master selector table listing Whole Surface and every section, plus actions."""
        layout = self._create_section("Sections", "draw")

        self.sections_table = self._table(["Item", "Span", "Root", "Tip"])
        self.sections_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.sections_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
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
            "add", "Insert new connected section at tip", self._insert_section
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

    def _create_section_detail(self, parent_layout: QVBoxLayout) -> None:
        """Selected section detail: 3-driver planform, angles with references, and airfoils."""
        selected_layout = self._create_section(
            "Section 1", "settings--adjust", parent_layout=parent_layout
        )
        title_item = selected_layout.itemAt(0)
        title = title_item.widget() if title_item is not None else None
        assert isinstance(title, SectionTitle)
        self.section_title = title

        # Three independent values drive the section (including Root Chord).
        self.section_planform_table = DriverPlanformTable(
            active_drivers=[],
            on_driver_changed=self._on_section_driver_changed,
            on_drivers_changed=self._on_section_drivers_changed,
            api=self._api,
            keys=SECTION_PARAM_KEYS,
            labels=SECTION_PARAM_LABELS,
            units=SECTION_PARAM_UNITS,
            max_drivers=3,
            dependent_groups=SECTION_DEPENDENT_GROUPS,
        )
        selected_layout.addWidget(self.section_planform_table)
        self.section_angles_table = self._property_table(list(_SECTION_ANGLES.items()))
        selected_layout.addWidget(self.section_angles_table)

        # Both root and tip airfoils stay visible for every section.
        self.section_airfoil_table = self._property_table(
            [
                ("root_airfoil", "Root Airfoil"),
                ("tip_airfoil", "Tip Airfoil"),
            ]
        )
        self.section_airfoil_table.cellClicked.connect(self._on_section_property_cell_clicked)
        self._airfoil_cells: list[_AirfoilCell] = []
        for row in range(self.section_airfoil_table.rowCount()):
            cell = _AirfoilCell()
            cell.focused.connect(lambda row=row: self._on_airfoil_cell_focused(row))
            cell.code_entered.connect(
                lambda text, row=row: self._on_airfoil_code_entered(row, text)
            )
            cell.browse_requested.connect(lambda row=row: self._browse_airfoil_database(row))
            cell.load_requested.connect(lambda row=row: self._load_airfoil_dat(row))
            self.section_airfoil_table.setCellWidget(row, 1, cell)
            self._airfoil_cells.append(cell)
        selected_layout.addWidget(self.section_airfoil_table)

    def _create_airfoil_shaping_section(self, parent_layout: QVBoxLayout | None = None) -> None:
        """Airfoil Shaping: TE blunting, thickness/camber scalers, and dihedral section alignment."""
        layout = self._create_section("Airfoil Shaping", "ruler", parent_layout=parent_layout)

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

    def select_whole_surface(self) -> None:
        """Select the Whole Surface master row and display whole-surface parameters."""
        self.sections_table.selectRow(WHOLE_SURFACE_ROW)
        self._show_detail_for_row(WHOLE_SURFACE_ROW)

    def select_section(self, idx: int) -> None:
        """Select Section ``idx + 1`` in the master table and display its parameters."""
        row = idx + 1
        if 1 <= row < self.sections_table.rowCount():
            self.sections_table.selectRow(row)
            self._show_detail_for_row(row)

    def _section_angle_changed(self, index: int, key: str) -> Callable[[str], None]:
        editor_ref = weakref.ref(self)

        def on_changed(text: str) -> None:
            editor = editor_ref()
            if editor is not None:
                editor._on_section_angle_changed(index, key, text)

        return on_changed

    def _populate_sections(self) -> None:
        was_loading = self._loading
        self._loading = True
        try:
            from setuav_studio.units import get_unit_manager

            um = get_unit_manager()
            geometry = self._geometry()
            sections = self._get_sections()
            self.sections_table.setHorizontalHeaderLabels(["Item", "Span", "Root", "Tip"])
            whole = layout_planform(
                geometry, symmetric=self._is_symmetric(), y_offset=self._y_offset()
            )
            rows: list[tuple[str, str, str, str]] = [
                (
                    WHOLE_SURFACE_LABEL,
                    um.format_value(whole["span"], "mm", 1),
                    um.format_value(whole["root_chord"], "mm", 1),
                    um.format_value(whole["tip_chord"], "mm", 1),
                )
            ]
            for idx, section in enumerate(sections):
                root_chord = float(section_root(geometry["root"], sections, idx)["chord"])
                rows.append(
                    (
                        f"Section {idx + 1}",
                        um.format_value(float(section["span"]), "mm", 1),
                        um.format_value(root_chord, "mm", 1),
                        um.format_value(float(section["tip"]["chord"]), "mm", 1),
                    )
                )

            self.sections_table.setRowCount(len(rows))
            for row, cells in enumerate(rows):
                for column, text in enumerate(cells):
                    item = QTableWidgetItem(text)
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                        if column == 0
                        else Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                    self.sections_table.setItem(row, column, item)

            self._fit_table_height(self.sections_table, len(rows))
            target_row = (
                WHOLE_SURFACE_ROW
                if self._section_index < 0
                else min(self._section_index, len(sections) - 1) + 1
            )
            if 0 <= target_row < len(rows):
                self.sections_table.selectRow(target_row)
            self._update_section_actions()
        finally:
            self._loading = was_loading

    def _update_section_actions(self) -> None:
        section_selected = 0 <= self._section_index < len(self._get_sections())
        self.split_section_button.setEnabled(section_selected)
        self.delete_section_button.setEnabled(section_selected and len(self._get_sections()) > 1)

    def _on_sections_selection_changed(self) -> None:
        if self._loading:
            return
        row = self.sections_table.currentRow()
        if row >= 0:
            self._show_detail_for_row(row)

    def _on_section_selected(
        self, row: int, col: int, prev_row: int = -1, prev_col: int = -1
    ) -> None:
        if self._loading or row < 0:
            return
        self._show_detail_for_row(row)

    def _show_detail_for_row(self, row: int) -> None:
        """Display the detail panel for master table ``row`` (0 = Whole Surface, 1..N = Section)."""
        sections = self._get_sections()
        if row <= WHOLE_SURFACE_ROW or not sections:
            self._section_index = -1
            self._whole_surface_container.setVisible(True)
            self._section_container.setVisible(False)
            self._update_section_actions()
            self._api.set_section_selection(None)
            return

        idx = min(row - 1, len(sections) - 1)
        self._section_index = idx
        self._whole_surface_container.setVisible(False)
        self._section_container.setVisible(True)
        self._load_section(idx)
        self._update_section_actions()
        comp_id = str(self._component["id"])
        self._api.set_section_selection((comp_id, 0, idx))

    def _on_section_property_cell_clicked(self, row: int, _col: int) -> None:
        if not self._loading and row >= 0:
            self._handle_section_property_selection(row)

    def _on_airfoil_cell_focused(self, row: int) -> None:
        if not self._loading:
            self._handle_section_property_selection(row)

    def _handle_section_property_selection(self, row: int) -> None:
        if self._section_index < 0:
            return
        comp_id = str(self._component["id"])
        key = self._property_key(self.section_airfoil_table, row)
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
            geometry = self._geometry()
            section = sections[idx]
            self.section_title.label.setText(f"Section {idx + 1}")
            root_profile = section_root(geometry["root"], sections, idx)
            root_chord = float(root_profile["chord"])

            expressions = {
                "span": get_expression(section, "span"),
                "root_chord": get_expression(root_profile, "chord"),
                "tip_chord": get_expression(section["tip"], "chord"),
                **{key: get_expression(section, key) for key in SECTION_PARAM_KEYS[3:]},
            }
            self.section_planform_table.set_parameters(
                section_parameters(root_chord, section),
                active_drivers=section_drivers(section),
                expressions={key: expr for key, expr in expressions.items() if expr},
            )

            for key, label in _SECTION_ANGLES.items():
                self._set_property_expression(
                    self.section_angles_table,
                    key,
                    get_expression(section, key) or float(section[key]),
                    raw_callback=True,
                    on_changed=self._section_angle_changed(idx, key),
                    label=f"Section {idx + 1} {label}",
                    unit="deg",
                )

            root_airfoil_item = self.section_airfoil_table.item(0, 0)
            if root_airfoil_item is not None:
                root_airfoil_item.setToolTip(
                    f"Shared with Section {idx} tip airfoil" if idx > 0 else ""
                )
            for row, cell in enumerate(self._airfoil_cells):
                key = self._property_key(self.section_airfoil_table, row)
                airfoil = self._section_profile(idx, key)["airfoil"]
                cell.set_airfoil(self._format_airfoil_label(airfoil))
            self.section_airfoil_table.setRowHidden(0, False)
            self._fit_table_height(self.section_airfoil_table, 2)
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

    def _on_section_angle_changed(self, index: int, key: str, text: str) -> None:
        """Store a number or formula typed into the selected section's angles."""
        if self._loading:
            return
        label = f"Section {index + 1} {_SECTION_ANGLES[key]}"
        parsed = evaluate_table_cell_input(
            text, self._api, cell=self._property_cell(self.section_angles_table, key), label=label
        )
        if parsed is None:
            return
        value, expression = parsed

        def change(geometry: dict[str, Any]) -> None:
            section = geometry["sections"][index]
            set_expression(section, key, expression)
            section[key] = value

        self._edit_layout(f"Change {label.lower()}", change)
        self._refresh_sections(index)

    def _on_section_driver_changed(self, key: str, value: float, expression: str | None) -> None:
        """Store a number or formula typed into one of the selected section's drivers."""
        index = self._section_index
        if self._loading or not (0 <= index < len(self._get_sections())):
            return
        self._edit_layout(
            f"Change section {index + 1} {SECTION_PARAM_LABELS[key].lower()}",
            lambda geometry: set_section_value(geometry, index, key, value, expression),
        )
        self._refresh_sections(index)

    def _on_section_drivers_changed(self, drivers: list[str]) -> None:
        """Make the checked values the selected section's drivers once there are three."""
        index = self._section_index
        if self._loading or not (0 <= index < len(self._get_sections())):
            return
        if len(drivers) != 3:
            # Fewer than three drivers do not set the section yet; stored drivers wait.
            return
        self._edit_layout(
            f"Change section {index + 1} drivers",
            lambda geometry: set_section_drivers(geometry, index, drivers),
        )
        self._refresh_sections(index)

    def _refresh_sections(self, index: int) -> None:
        """Show the master table, the selected detail panel and the whole planform after an edit."""
        sections = self._get_sections()
        if index < 0 or not sections:
            self._section_index = -1
        else:
            self._section_index = min(index, len(sections) - 1)
        self._populate_sections()
        self._refresh_planform_table()
        target_row = WHOLE_SURFACE_ROW if self._section_index < 0 else self._section_index + 1
        self._show_detail_for_row(target_row)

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
        """Store a NACA code or bundled database airfoil typed into an airfoil cell."""
        idx = self._section_index
        if self._loading or not (0 <= idx < len(self._get_sections())):
            return
        key = self._property_key(self.section_airfoil_table, row)
        cell = self._airfoil_cells[row]
        current = self._section_profile(idx, key)["airfoil"]
        typed = text.strip()
        if typed == self._format_airfoil_label(current):
            cell.clear_error()
            return
        try:
            spec = resolve_airfoil_input(typed)
        except ValueError as exc:
            station = "root" if key.startswith("root_") else "tip"
            msg = f"Invalid section {idx + 1} {station} airfoil: {exc}"
            cell.set_error(msg)
            self._api.show_status(msg, "error")
            return
        if spec == current:
            cell.set_airfoil(self._format_airfoil_label(current))
            return
        self._set_section_airfoil(row, spec)

    def _browse_airfoil_database(self, row: int) -> None:
        """Open the searchable airfoil database popover for a root/tip airfoil cell."""
        idx = self._section_index
        if not (0 <= idx < len(self._get_sections())):
            return
        self._handle_section_property_selection(row)
        key = self._property_key(self.section_airfoil_table, row)
        station = "Root" if key.startswith("root_") else "Tip"
        cell = self._airfoil_cells[row]
        current = self._section_profile(idx, key)["airfoil"]
        chosen = pick_airfoil(
            self._format_airfoil_label(current),
            cell.select_button,
            f"Select {station} Airfoil",
            self,
        )
        if chosen is None or chosen == current:
            return
        self._set_section_airfoil(row, chosen)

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
            MessageDialog.critical(self, "Airfoil Import", str(error))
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
        is_root = self._property_key(self.section_airfoil_table, row).startswith("root_")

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
