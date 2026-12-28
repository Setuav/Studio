"""Component Catalog Picker and Database Browser Dialog.

High-performance virtualized catalog browser using QAbstractTableModel; the
search is the catalog's own.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    Qt,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from plugins.electrical_propulsion.catalog import (
    MOTOR_SEARCH_LIMIT,
    motor_count,
    motor_manufacturers,
    search_motors,
    search_propellers,
)
from setuav_studio.ui.language import QT_TRANSLATE_NOOP
from setuav_studio.ui.style.carbon import TextRole, text_font
from setuav_studio.ui.style.theme import table_header_height, table_row_height
from setuav_studio.ui.widget.button import set_button_role
from setuav_studio.ui.widget.window_frame import (
    apply_window_frame,
    set_dialog_body,
    size_tool_dialog,
)

if TYPE_CHECKING:
    from pythrust.motors.database import MotorEntry
    from pythrust.propellers.database import PropellerEntry

_INVALID_MODEL_INDEX = QModelIndex()


def _column_value(values: tuple[Any, ...], column: int) -> Any:
    return values[column] if 0 <= column < len(values) else None


def _motor_display_values(motor: MotorEntry) -> tuple[Any, ...]:
    return (
        motor.manufacturer or "",
        motor.name or "",
        f"{motor.kv:.0f}" if motor.kv is not None else "-",
        f"{motor.max_current:.1f}" if motor.max_current is not None else "-",
        f"{motor.max_power:.0f}" if motor.max_power is not None else "-",
        f"{motor.weight_g:.1f}" if motor.weight_g is not None else "-",
        f"{motor.resistance:.4f}" if motor.resistance is not None else "-",
    )


def _propeller_display_values(propeller: PropellerEntry) -> tuple[Any, ...]:
    return (
        propeller.metadata.manufacturer or "",
        propeller.metadata.model or "",
        f"{propeller.metadata.diameter_in:.1f}",
        f"{propeller.diameter_m * 1000.0:.1f}",
        f"{propeller.metadata.pitch_in:.1f}",
        str(propeller.metadata.blade_count),
    )


def _sort_rows(model: MotorCatalogModel | PropellerCatalogModel) -> None:
    """Sort the rows of ``model``; the selected row stays selected."""
    model.layoutAboutToBeChanged.emit()
    kept = model.persistentIndexList()
    entries = [model.get_entry(index.row()) for index in kept]
    model._apply_sort()
    rows = {id(entry): row for row, entry in enumerate(model._entries)}
    model.changePersistentIndexList(
        kept,
        [
            model.index(rows[id(entry)], index.column())
            for index, entry in zip(kept, entries, strict=True)
        ],
    )
    model.layoutChanged.emit()


class MotorCatalogModel(QAbstractTableModel):
    """Virtualized table model for motor database entries."""

    HEADERS = (
        QT_TRANSLATE_NOOP("MotorCatalogModel", "Manufacturer"),
        QT_TRANSLATE_NOOP("MotorCatalogModel", "Model / Name"),
        QT_TRANSLATE_NOOP("MotorCatalogModel", "KV (RPM/V)"),
        QT_TRANSLATE_NOOP("MotorCatalogModel", "Max Current (A)"),
        QT_TRANSLATE_NOOP("MotorCatalogModel", "Max Power (W)"),
        QT_TRANSLATE_NOOP("MotorCatalogModel", "Mass (g)"),
        QT_TRANSLATE_NOOP("MotorCatalogModel", "Rm (Ω)"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entries: list[MotorEntry] = []
        self._sort_col: int = -1
        self._sort_order: Qt.SortOrder = Qt.SortOrder.AscendingOrder

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = _INVALID_MODEL_INDEX) -> int:
        return len(self._entries)

    def columnCount(
        self, parent: QModelIndex | QPersistentModelIndex = _INVALID_MODEL_INDEX
    ) -> int:
        return len(self.HEADERS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.DisplayRole
            and 0 <= section < len(self.HEADERS)
        ):
            return self.tr(self.HEADERS[section])
        return None

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid() or not (0 <= index.row() < len(self._entries)):
            return None

        m = self._entries[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            return _column_value(_motor_display_values(m), col)

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col in (0, 1):
                return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)

        return None

    def get_entry(self, row: int) -> MotorEntry | None:
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def set_entries(self, entries: list[MotorEntry]) -> None:
        self.beginResetModel()
        self._entries = list(entries)
        if self._sort_col >= 0:
            self._apply_sort()
        self.endResetModel()

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self._sort_col = column
        self._sort_order = order
        _sort_rows(self)

    def _apply_sort(self) -> None:
        col = self._sort_col
        rev = self._sort_order == Qt.SortOrder.DescendingOrder

        def key_func(m: MotorEntry) -> Any:
            if col == 0:
                return (m.manufacturer or "").lower()
            if col == 1:
                return (m.name or "").lower()
            if col == 2:
                return m.kv or 0.0
            if col == 3:
                return m.max_current or 0.0
            if col == 4:
                return m.max_power or 0.0
            if col == 5:
                return m.weight_g or 0.0
            if col == 6:
                return m.resistance or 0.0
            return 0

        self._entries.sort(key=key_func, reverse=rev)


class PropellerCatalogModel(QAbstractTableModel):
    """Virtualized table model for propeller database entries."""

    HEADERS = (
        QT_TRANSLATE_NOOP("PropellerCatalogModel", "Manufacturer"),
        QT_TRANSLATE_NOOP("PropellerCatalogModel", "Model"),
        QT_TRANSLATE_NOOP("PropellerCatalogModel", "Diameter (in)"),
        QT_TRANSLATE_NOOP("PropellerCatalogModel", "Diameter (mm)"),
        QT_TRANSLATE_NOOP("PropellerCatalogModel", "Pitch (in)"),
        QT_TRANSLATE_NOOP("PropellerCatalogModel", "Blades"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entries: list[PropellerEntry] = []
        self._sort_col: int = -1
        self._sort_order: Qt.SortOrder = Qt.SortOrder.AscendingOrder

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = _INVALID_MODEL_INDEX) -> int:
        return len(self._entries)

    def columnCount(
        self, parent: QModelIndex | QPersistentModelIndex = _INVALID_MODEL_INDEX
    ) -> int:
        return len(self.HEADERS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.DisplayRole
            and 0 <= section < len(self.HEADERS)
        ):
            return self.tr(self.HEADERS[section])
        return None

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid() or not (0 <= index.row() < len(self._entries)):
            return None

        p = self._entries[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            return _column_value(_propeller_display_values(p), col)

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col in (0, 1):
                return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)

        return None

    def get_entry(self, row: int) -> PropellerEntry | None:
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def set_entries(self, entries: list[PropellerEntry]) -> None:
        self.beginResetModel()
        self._entries = list(entries)
        if self._sort_col >= 0:
            self._apply_sort()
        self.endResetModel()

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self._sort_col = column
        self._sort_order = order
        _sort_rows(self)

    def _apply_sort(self) -> None:
        col = self._sort_col
        rev = self._sort_order == Qt.SortOrder.DescendingOrder

        def key_func(p: PropellerEntry) -> Any:
            if col == 0:
                return (p.metadata.manufacturer or "").lower()
            if col == 1:
                return (p.metadata.model or "").lower()
            if col == 2:
                return p.metadata.diameter_in or 0.0
            if col == 3:
                return p.diameter_m or 0.0
            if col == 4:
                return p.metadata.pitch_in or 0.0
            if col == 5:
                return p.metadata.blade_count or 0
            return 0

        self._entries.sort(key=key_func, reverse=rev)


class _CatalogTableView(QTableView):
    """Table view that exposes rowCount() directly for inspection."""

    def rowCount(self) -> int:
        model = self.model()
        return model.rowCount() if model is not None else 0


def _fit_columns(view: QTableView) -> None:
    """Fit every column to its contents and its label, and give the last one
    the rest of the width; a narrow dialog scrolls instead of cutting labels."""
    header = view.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    header.setStretchLastSection(True)
    # The stretched column shrinks to the minimum when the columns overflow.
    header.setMinimumSectionSize(header.sectionSizeFromContents(header.count() - 1).width())


class ComponentCatalogDialog(QDialog):
    """High-performance catalog dialog for selecting motors or propellers."""

    def __init__(
        self,
        component_type: str = "motor",  # "motor", "propeller", or "all"
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.component_type = component_type
        self.selected_motor: MotorEntry | None = None
        self.selected_propeller: PropellerEntry | None = None

        title = self.tr("Component Database Catalog")
        if component_type == "motor":
            title = self.tr("Select Motor from Catalog")
        elif component_type == "propeller":
            title = self.tr("Select Propeller from Catalog")

        self.setWindowTitle(title)
        apply_window_frame(self)
        size_tool_dialog(self)
        self.setFont(text_font(TextRole.BODY))

        main_layout = QVBoxLayout(self)
        set_dialog_body(main_layout)

        if component_type == "all":
            self.tabs = QTabWidget(self)
            self.motor_widget = self._create_motor_page()
            self.prop_widget = self._create_propeller_page()
            self.tabs.addTab(self.motor_widget, self.tr("Motors"))
            self.tabs.addTab(self.prop_widget, self.tr("Propellers"))
            main_layout.addWidget(self.tabs)
        elif component_type == "motor":
            self.motor_widget = self._create_motor_page()
            main_layout.addWidget(self.motor_widget)
        else:
            self.prop_widget = self._create_propeller_page()
            main_layout.addWidget(self.prop_widget)

        # Bottom status and action buttons
        btn_layout = QHBoxLayout()
        self.status_label = QLabel(self)
        btn_layout.addWidget(self.status_label)
        btn_layout.addStretch()

        # Opened to choose a motor or propeller, the catalog applies the choice;
        # opened from Tools (all components) it is for browsing only.
        # Carbon ends a footer with its primary button.
        choosing = component_type != "all"
        cancel_btn = QPushButton(self.tr("Cancel") if choosing else self.tr("Close"), self)
        cancel_btn.clicked.connect(self.reject)
        cancel_btn.setAutoDefault(False)
        btn_layout.addWidget(cancel_btn)

        self.apply_btn = QPushButton(self.tr("Apply"), self)
        set_button_role(self.apply_btn, "primary", "checkmark")
        self.apply_btn.setEnabled(False)
        self.apply_btn.setVisible(choosing)
        self.apply_btn.setDefault(True)
        self.apply_btn.clicked.connect(self.accept)
        btn_layout.addWidget(self.apply_btn)

        main_layout.addLayout(btn_layout)

        # Initial load
        if component_type in {"motor", "all"}:
            self._load_motors()
        if component_type in {"propeller", "all"}:
            self._load_propellers()

    def _create_motor_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # Filter bar
        filter_bar = QHBoxLayout()
        filter_bar.setSpacing(8)

        self.motor_search = QLineEdit(page)
        self.motor_search.setPlaceholderText(self.tr("Search motor name, model or manufacturer…"))
        self.motor_search.setClearButtonEnabled(True)
        self.motor_search.textChanged.connect(self._on_motor_search_changed)
        filter_bar.addWidget(self.motor_search, 3)

        self.motor_mfg_combo = QComboBox(page)
        self.motor_mfg_combo.addItem(self.tr("All Manufacturers"), "")
        self.motor_mfg_combo.currentIndexChanged.connect(self._do_filter_motors)
        filter_bar.addWidget(self.motor_mfg_combo, 2)

        layout.addLayout(filter_bar)

        # Virtualized Table
        self.motor_model = MotorCatalogModel(self)
        self.motor_view = _CatalogTableView(page)
        self.motor_view.setModel(self.motor_model)
        self._style_table_view(self.motor_view)

        _fit_columns(self.motor_view)

        self.motor_view.selectionModel().selectionChanged.connect(self._on_motor_selection_changed)
        self.motor_view.doubleClicked.connect(self._on_motor_double_clicked)
        self.motor_table = self.motor_view
        layout.addWidget(self.motor_view)

        return page

    def _create_propeller_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # Filter bar
        filter_bar = QHBoxLayout()
        filter_bar.setSpacing(8)

        self.prop_search = QLineEdit(page)
        self.prop_search.setPlaceholderText(self.tr("Search propeller model…"))
        self.prop_search.setClearButtonEnabled(True)
        self.prop_search.textChanged.connect(self._on_prop_search_changed)
        filter_bar.addWidget(self.prop_search, 3)

        layout.addLayout(filter_bar)

        # Virtualized Table
        self.prop_model = PropellerCatalogModel(self)
        self.prop_view = _CatalogTableView(page)
        self.prop_view.setModel(self.prop_model)
        self._style_table_view(self.prop_view)

        _fit_columns(self.prop_view)

        self.prop_view.selectionModel().selectionChanged.connect(self._on_prop_selection_changed)
        self.prop_view.doubleClicked.connect(self._on_prop_double_clicked)
        self.prop_table = self.prop_view
        layout.addWidget(self.prop_view)

        return page

    def _style_table_view(self, view: QTableView) -> None:
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        view.verticalHeader().setVisible(False)
        view.verticalHeader().setDefaultSectionSize(table_row_height())
        view.horizontalHeader().setFixedHeight(table_header_height())
        # Fit columns to the visible rows only: measuring hundreds of rows on every
        # search keystroke makes filtering lag.
        view.horizontalHeader().setResizeContentsPrecision(0)
        view.setAlternatingRowColors(True)
        view.setSortingEnabled(True)
        view.setShowGrid(True)

    def _load_motors(self) -> None:
        self.motor_mfg_combo.blockSignals(True)
        self.motor_mfg_combo.clear()
        self.motor_mfg_combo.addItem(self.tr("All Manufacturers"), "")
        for mfg in motor_manufacturers():
            self.motor_mfg_combo.addItem(mfg, mfg)
        self.motor_mfg_combo.blockSignals(False)

        self.motor_model.set_entries(search_motors())
        self.status_label.setText(
            self.tr("Loaded {count:,} motors from PyThrust catalog").format(count=motor_count())
        )

    def _on_motor_search_changed(self) -> None:
        self._do_filter_motors()

    def _do_filter_motors(self) -> None:
        filtered = search_motors(
            self.motor_search.text(), str(self.motor_mfg_combo.currentData() or "")
        )
        self.motor_model.set_entries(filtered)
        if filtered:
            self.motor_view.selectRow(0)
        else:
            self.selected_motor = None
            self.apply_btn.setEnabled(False)

        total = motor_count()
        if len(filtered) >= MOTOR_SEARCH_LIMIT:
            self.status_label.setText(
                self.tr("Showing top {count} matches (out of {total:,} motors)").format(
                    count=MOTOR_SEARCH_LIMIT, total=total
                )
            )
        else:
            self.status_label.setText(
                self.tr("Showing {count} matching motors (out of {total:,})").format(
                    count=len(filtered), total=total
                )
            )

    def _on_motor_selection_changed(self) -> None:
        indexes = self.motor_view.selectionModel().selectedRows()
        if not indexes:
            self.selected_motor = None
            self.apply_btn.setEnabled(False)
            return
        row = indexes[0].row()
        self.selected_motor = self.motor_model.get_entry(row)
        self.apply_btn.setEnabled(self.selected_motor is not None)

    def _on_motor_double_clicked(self, index: QModelIndex) -> None:
        if index.isValid() and self.component_type != "all":
            self.selected_motor = self.motor_model.get_entry(index.row())
            if self.selected_motor:
                self.accept()

    def _load_propellers(self) -> None:
        propellers = search_propellers()
        self.prop_model.set_entries(propellers)
        if self.component_type == "propeller":
            self.status_label.setText(
                self.tr("Loaded {count:,} propellers from PyThrust catalog").format(
                    count=len(propellers)
                )
            )

    def _on_prop_search_changed(self) -> None:
        self._do_filter_propellers()

    def _do_filter_propellers(self) -> None:
        filtered = search_propellers(self.prop_search.text())
        self.prop_model.set_entries(filtered)
        if filtered:
            self.prop_view.selectRow(0)
        else:
            self.selected_propeller = None
            self.apply_btn.setEnabled(False)

        self.status_label.setText(
            self.tr("Showing {count} matching propellers").format(count=len(filtered))
        )

    def _on_prop_selection_changed(self) -> None:
        indexes = self.prop_view.selectionModel().selectedRows()
        if not indexes:
            self.selected_propeller = None
            self.apply_btn.setEnabled(False)
            return
        row = indexes[0].row()
        self.selected_propeller = self.prop_model.get_entry(row)
        self.apply_btn.setEnabled(self.selected_propeller is not None)

    def _on_prop_double_clicked(self, index: QModelIndex) -> None:
        if index.isValid() and self.component_type != "all":
            self.selected_propeller = self.prop_model.get_entry(index.row())
            if self.selected_propeller:
                self.accept()
