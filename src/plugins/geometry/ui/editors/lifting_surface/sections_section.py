"""Lifting surface selector table and selected-section editor."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, Signal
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

from plugins.geometry.ui.description import PLUGIN_ID
from setuav_studio.operations import OperationError, Session
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.language import QT_TRANSLATE_NOOP, shown
from setuav_studio.ui.style.carbon import TextRole
from setuav_studio.ui.style.theme import set_text_style
from setuav_studio.ui.widget.button import action_button, set_native_button
from setuav_studio.ui.widget.section import SectionTitle, add_section
from setuav_studio.ui.widget.table import ExpressionPropertyCell, set_field_from_cell

from ....components import LiftingSurface
from ....engine.airfoil import airfoil_label, database_airfoil_names
from ....engine.lifting_surface_layout import (
    SECTION_DEPENDENT_GROUPS,
    SECTION_PARAM_KEYS,
    SECTION_PARAM_LABELS,
    SECTION_PARAM_UNITS,
)
from .airfoil_popup import pick_airfoil
from .host import LiftingSurfaceEditorHost
from .planform_driver_table import DriverPlanformTable

translate = QCoreApplication.translate

# Row 0 of sections_table selects the whole surface; rows 1..N select sections 0..N-1.
WHOLE_SURFACE_ROW = 0

_SECTION_ANGLES = tuple(c for c in LiftingSurface.sections.columns if c.quantity == "angle")
_AIRFOIL_SHAPING = (
    LiftingSurface.section_align,
    LiftingSurface.te_thickness,
    LiftingSurface.thickness_scale,
    LiftingSurface.camber_scale,
)
_STATIONS = ("root", "tip")

_AIRFOIL_TOOLTIP = QT_TRANSLATE_NOOP(
    "_AirfoilCell",
    "Type a NACA 4- or 5-digit code (e.g. 2412), a database airfoil name "
    "(e.g. sd7037, clarky, mh32), or load a .dat file",
)


class _AirfoilCell(QWidget):
    """An airfoil value cell with inline entry, a searchable database picker,
    and a button that loads an external .dat coordinates file."""

    focused = Signal()
    code_entered = Signal(str)
    browse_requested = Signal()
    load_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._key = ""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.line_edit = QLineEdit(self)
        self.line_edit.setToolTip(self.tr(_AIRFOIL_TOOLTIP))
        completer = QCompleter(list(database_airfoil_names()), self.line_edit)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.activated.connect(self._enter)
        self.line_edit.setCompleter(completer)
        self.line_edit.installEventFilter(self)
        self.line_edit.editingFinished.connect(lambda: self._enter(self.line_edit.text()))
        layout.addWidget(self.line_edit, 1)

        self.select_button = QToolButton(self)
        set_native_button(self.select_button, "catalog")
        self.select_button.setText(self.tr("Select"))
        self.select_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.select_button.setToolTip(self.tr("Browse and search the airfoil database"))
        self.select_button.clicked.connect(self.browse_requested)
        layout.addWidget(self.select_button)

        self.load_button = QToolButton(self)
        set_native_button(self.load_button, "folder--open")
        self.load_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.load_button.setToolTip(self.tr("Load airfoil from a .dat coordinates file"))
        self.load_button.clicked.connect(self.load_requested)
        layout.addWidget(self.load_button)

    def _enter(self, text: str) -> None:
        self.line_edit.setModified(False)
        self.code_entered.emit(text)

    def set_airfoil(self, key: str, label: str) -> None:
        """Show ``label``, the airfoil of the field ``key``, and clear any error. Text
        that is being typed for that field stays."""
        if key == self._key and self.line_edit.hasFocus() and self.line_edit.isModified():
            return
        self._key = key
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
        self.line_edit.setToolTip(self.tr(_AIRFOIL_TOOLTIP))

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
        layout = add_section(self._content_layout, translate("SectionsSectionMixin", "Sections"))

        self.sections_table = self._table(
            [
                translate("SectionsSectionMixin", "Item"),
                translate("SectionsSectionMixin", "Span"),
                translate("SectionsSectionMixin", "Root"),
                translate("SectionsSectionMixin", "Tip"),
            ]
        )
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

        self.split_section_button = action_button(
            "split",
            translate("SectionsSectionMixin", "Split selected section into two panels"),
            self._split_section,
        )
        self.insert_section_button = action_button(
            "add",
            translate("SectionsSectionMixin", "Insert new connected section at tip"),
            self._insert_section,
        )
        self.delete_section_button = action_button(
            "remove",
            translate("SectionsSectionMixin", "Delete selected section"),
            self._delete_section,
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
        """Selected section detail: 3-driver planform, angles, and airfoils."""
        selected_layout = add_section(parent_layout, translate("SectionsSectionMixin", "Section 1"))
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
        self.section_angles_table = self._property_table(
            [(column.key, shown(column.label, PLUGIN_ID)) for column in _SECTION_ANGLES]
        )
        selected_layout.addWidget(self.section_angles_table)

        # Both root and tip airfoils stay visible for every section.
        self.section_airfoil_table = self._property_table(
            [
                ("root_airfoil", translate("SectionsSectionMixin", "Root Airfoil")),
                ("tip_airfoil", translate("SectionsSectionMixin", "Tip Airfoil")),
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

    def _create_airfoil_shaping_section(self, parent_layout: QVBoxLayout) -> None:
        """Airfoil Shaping: TE blunting, thickness/camber scalers, and dihedral section alignment."""
        layout = add_section(parent_layout, translate("SectionsSectionMixin", "Airfoil Shaping"))
        self.airfoil_shaping_table = self._property_table(
            [(f.key, f.label) for f in _AIRFOIL_SHAPING]
        )
        layout.addWidget(self.airfoil_shaping_table)

    # -------------------------------------------------------------------------
    # Sections Populating & Loading
    # -------------------------------------------------------------------------

    @staticmethod
    def _section_name(index: int) -> str:
        return translate("SectionsSectionMixin", "Section {number}").format(number=index + 1)

    @staticmethod
    def _station_name(row: int) -> str:
        return (
            translate("SectionsSectionMixin", "Root")
            if row == 0
            else translate("SectionsSectionMixin", "Tip")
        )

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

    def _populate_sections(self) -> None:
        was_loading = self._loading
        self._loading = True
        try:
            from setuav_studio.units import get_unit_manager

            um = get_unit_manager()
            sections = self._get_sections()
            self.sections_table.setHorizontalHeaderLabels(
                [
                    translate("SectionsSectionMixin", "Item"),
                    translate("SectionsSectionMixin", "Span"),
                    translate("SectionsSectionMixin", "Root"),
                    translate("SectionsSectionMixin", "Tip"),
                ]
            )

            def row(label: str, prefix: str) -> list[str]:
                return [label] + [
                    um.format_value(self._api.get_field(self._component, prefix + key), "mm", 1)
                    for key in ("span", "root_chord", "tip_chord")
                ]

            rows = [row(translate("SectionsSectionMixin", "Whole Surface"), "")]
            rows += [
                row(self._section_name(idx), f"sections[{idx}].") for idx in range(len(sections))
            ]

            self.sections_table.setRowCount(len(rows))
            for index, cells in enumerate(rows):
                for column, text in enumerate(cells):
                    item = QTableWidgetItem(text)
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                        if column == 0
                        else Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                    self.sections_table.setItem(index, column, item)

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
        # The root profile is station i, the tip profile station i + 1.
        station = self._section_index + (1 if _STATIONS[row] == "tip" else 0)
        self._api.set_section_selection((comp_id, 0, station))

    def _airfoil_key(self, row: int) -> str:
        """The field of the selected section's airfoil in airfoil table ``row``."""
        return f"sections[{self._section_index}].{_STATIONS[row]}_airfoil"

    def _load_section(self, idx: int) -> None:
        if not (0 <= idx < len(self._get_sections())):
            return

        was_loading = self._loading
        self._loading = True
        try:
            prefix = f"sections[{idx}]."
            self.section_title.label.setText(self._section_name(idx))
            self._show_driver_table(
                self.section_planform_table,
                [
                    cell
                    for cell in self._api.row_fields(self._component, "sections", idx)
                    if cell.key.removeprefix(prefix) in SECTION_PARAM_KEYS
                ],
                self._api.get_field(self._component, prefix + "drivers"),
                prefix,
            )
            self.bind_item_fields(
                self.section_angles_table,
                self._component,
                _SECTION_ANGLES,
                self._api,
                prefix=prefix,
            )

            root_airfoil_item = self.section_airfoil_table.item(0, 0)
            if root_airfoil_item is not None:
                root_airfoil_item.setToolTip(
                    translate(
                        "SectionsSectionMixin", "Shared with Section {number} tip airfoil"
                    ).format(number=idx)
                    if idx > 0
                    else ""
                )
            for row, cell in enumerate(self._airfoil_cells):
                key = self._airfoil_key(row)
                cell.set_airfoil(key, airfoil_label(self._api.get_field(self._component, key)))
            self._fit_table_height(self.section_airfoil_table, 2)
        finally:
            self._loading = was_loading

    def _load_airfoil_shaping(self) -> None:
        self.bind_item_fields(
            self.airfoil_shaping_table,
            self._component,
            _AIRFOIL_SHAPING,
            self._api,
        )

    # -------------------------------------------------------------------------
    # Section Edits
    # -------------------------------------------------------------------------

    def _on_section_driver_changed(
        self, key: str, value: float, formula: str | None, cell: ExpressionPropertyCell
    ) -> None:
        """Set a number or formula typed into one of the selected section's drivers."""
        if not self._loading and self._section_index >= 0:
            set_field_from_cell(
                self._api,
                self._component,
                f"sections[{self._section_index}].{key}",
                value,
                formula,
                cell=cell,
            )

    def _on_section_drivers_changed(self, drivers: list[str]) -> None:
        """Make the checked values the selected section's drivers once there are three."""
        # Fewer than three drivers do not set the section yet; the table waits for the third.
        if not self._loading and self._section_index >= 0 and len(drivers) == 3:
            self._set_field(f"sections[{self._section_index}].drivers", drivers)

    def _split_section(self) -> None:
        if self._section_index >= 0:
            self._run_operation("lifting_surface.split_section", index=self._section_index)

    def _insert_section(self) -> None:
        # The section added at the tip is selected once the editor reloads.
        self._section_index = len(self._get_sections())
        self._edit_rows(lambda: self._api.add_row(self._component, "sections"))

    def _delete_section(self) -> None:
        index = self._section_index
        if index >= 0:
            self._edit_rows(lambda: self._api.remove_row(self._component, "sections", index))

    def _edit_rows(self, edit: Callable[[], object]) -> None:
        try:
            edit()
        except ValueError as error:
            self._api.show_status(str(error), "error", 6000)

    def _on_airfoil_code_entered(self, row: int, text: str) -> None:
        """Set a NACA code or database airfoil typed into an airfoil cell."""
        if self._loading or self._section_index < 0:
            return
        key = self._airfoil_key(row)
        cell = self._airfoil_cells[row]
        typed = text.strip()
        if typed == airfoil_label(self._api.get_field(self._component, key)):
            cell.clear_error()
            return
        try:
            self._set_airfoil(row, typed)
        except ValueError as error:
            message = translate(
                "SectionsSectionMixin", "{section}, {station}: the airfoil is invalid: {error}"
            ).format(
                section=self._section_name(self._section_index),
                station=self._station_name(row),
                error=error,
            )
            cell.set_error(message)
            self._api.show_status(message, "error")

    def _browse_airfoil_database(self, row: int) -> None:
        """Open the searchable airfoil database popover for a root/tip airfoil cell."""
        if self._section_index < 0:
            return
        self._handle_section_property_selection(row)
        key = self._airfoil_key(row)
        cell = self._airfoil_cells[row]
        current = self._api.get_field(self._component, key)
        chosen = pick_airfoil(
            airfoil_label(current),
            cell.select_button,
            translate("SectionsSectionMixin", "Select Root Airfoil")
            if row == 0
            else translate("SectionsSectionMixin", "Select Tip Airfoil"),
            self,
        )
        if chosen is None or chosen == current:
            return
        try:
            self._set_airfoil(row, chosen)
        except ValueError as error:
            self._api.show_status(str(error), "error")

    def _load_airfoil_dat(self, row: int) -> None:
        """Load an airfoil cell's airfoil from a .dat coordinates file."""
        if self._section_index < 0:
            return
        self._handle_section_property_selection(row)
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            translate("SectionsSectionMixin", "Select Airfoil Coordinates (.dat / .txt)"),
            "",
            translate(
                "SectionsSectionMixin", "Airfoil Files (*.dat *.txt *.cor *.af);;All Files (*)"
            ),
        )
        if not file_path:
            return
        try:
            Session(self._api).run(
                "lifting_surface.load_airfoil",
                component=f"#{self._component['id']}",
                index=self._section_index,
                station=_STATIONS[row],
                path=file_path,
            )
        except OperationError as error:
            MessageDialog.critical(
                self, translate("SectionsSectionMixin", "Airfoil Import"), str(error)
            )
            return
        self._handle_section_property_selection(row)

    def _set_airfoil(self, row: int, airfoil: str | dict[str, Any]) -> None:
        """Set the airfoil in airfoil table ``row`` and show its station in the viewport.

        @throws ValueError When the airfoil is refused.
        """
        self._api.set_field(self._component, self._airfoil_key(row), airfoil)
        self._handle_section_property_selection(row)
