import logging
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.settings import load_settings, save_settings
from setuav_studio.ui.api import SettingsPageContribution
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.language import SYSTEM, languages, shown
from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.theme import set_text_style
from setuav_studio.ui.widget.button import set_button_role
from setuav_studio.ui.widget.section import add_section
from setuav_studio.ui.widget.table import PropertyTableMixin
from setuav_studio.ui.widget.window_frame import (
    apply_window_frame,
    set_dialog_body,
    size_tool_dialog,
)

logger = logging.getLogger(__name__)


VALIDATION_STRICTNESS_LEVELS: tuple[str, ...] = ("strict", "warn", "off")


def page_heading(title: str, parent: QWidget | None = None) -> QLabel:
    """The title of a settings page: Carbon heading-03, indented as far as the
    section titles and table labels below it."""
    heading = QLabel(title, parent)
    heading.setObjectName("settingsPageTitle")
    set_text_style(heading, role=carbon.TextRole.PAGE_TITLE)
    heading.setContentsMargins(carbon.PADDING, 0, carbon.PADDING, 0)
    return heading


def fit_property_columns(*tables: QTableWidget) -> None:
    """Size the label column of a page's property tables to its labels and
    let the value column take the rest of the width. The label columns take
    the width of the longest label of all ``tables`` so the values line up."""
    width = max((table.sizeHintForColumn(0) for table in tables), default=0)
    for table in tables:
        header = table.horizontalHeader()
        header.setMinimumSectionSize(width)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)


@dataclass(frozen=True)
class StudioSettings:
    reopen_last_project: bool = False
    recent_project_limit: int = 10
    validation_strictness: str = "strict"
    theme: str = carbon.DEFAULT_THEME
    font_size: str = carbon.DEFAULT_FONT_SIZE
    check_for_updates: bool = True
    language: str = SYSTEM

    @classmethod
    def load(cls) -> "StudioSettings":
        settings = load_settings()
        strictness = str(settings.get("general/validation_strictness", "strict"))
        if strictness not in VALIDATION_STRICTNESS_LEVELS:
            strictness = "strict"
        theme = str(settings.get("appearance/theme", carbon.DEFAULT_THEME))
        if theme not in carbon.theme_names():
            theme = carbon.DEFAULT_THEME
        font_size = str(settings.get("appearance/font_size", carbon.DEFAULT_FONT_SIZE))
        if font_size not in carbon.FONT_SIZES:
            font_size = carbon.DEFAULT_FONT_SIZE
        chosen_language = str(settings.get("general/language", SYSTEM))
        if chosen_language not in languages():
            chosen_language = SYSTEM
        raw_limit = settings.get("general/recent_project_limit", 10)
        if isinstance(raw_limit, bool):
            limit = 10
        else:
            try:
                limit = int(str(raw_limit))
            except (TypeError, ValueError):
                limit = 10
        limit = max(1, min(20, limit))
        return cls(
            reopen_last_project=_as_bool(settings.get("general/reopen_last_project", False)),
            recent_project_limit=limit,
            validation_strictness=strictness,
            theme=theme,
            font_size=font_size,
            check_for_updates=_as_bool(settings.get("general/check_for_updates", True)),
            language=chosen_language,
        )

    def save(self) -> None:
        save_settings(
            {
                "general/reopen_last_project": self.reopen_last_project,
                "general/recent_project_limit": self.recent_project_limit,
                "general/validation_strictness": self.validation_strictness,
                "appearance/theme": self.theme,
                "appearance/font_size": self.font_size,
                "general/check_for_updates": self.check_for_updates,
                "general/language": self.language,
            }
        )


class SettingsDialog(PropertyTableMixin, QDialog):
    """Categorized application settings dialog with compact property tables and plugin pages."""

    # A page scrolls as a whole: its tables show every row, none scrolls on its own.
    table_max_visible_rows = None

    def __init__(
        self,
        values: StudioSettings,
        parent: QWidget | None = None,
        pages: Iterable[SettingsPageContribution] = (),
    ) -> None:
        super().__init__(parent)
        self._values = values
        self.setWindowTitle(self.tr("Settings"))
        apply_window_frame(self)
        size_tool_dialog(self)
        self.setMinimumSize(860, 560)

        # Plugin pages with their widgets; a page whose factory failed shows the
        # error and has nothing to apply.
        self._plugin_pages: list[tuple[SettingsPageContribution, QWidget | None]] = []
        self._units_updating = False
        self._unit_combos: dict[str, QComboBox] = {}
        self._group_items: dict[str, QTreeWidgetItem] = {}
        self._first_page_item: QTreeWidgetItem | None = None

        outer = QVBoxLayout(self)
        set_dialog_body(outer)

        content = QHBoxLayout()
        content.setSpacing(10)
        outer.addLayout(content, 1)

        self.category_tree = QTreeWidget(self)
        self.category_tree.setObjectName("settingsCategories")
        self.category_tree.setHeaderHidden(True)
        self.category_tree.setRootIsDecorated(True)
        self.category_tree.setIndentation(16)
        self.category_tree.setFixedWidth(210)
        self.category_tree.setAnimated(False)
        self.category_tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content.addWidget(self.category_tree)

        self.page_stack = QStackedWidget(self)
        self.page_stack.setObjectName("settingsPages")
        content.addWidget(self.page_stack, 1)
        self.category_tree.currentItemChanged.connect(self._on_category_changed)

        self._build_general_page(values)
        self._build_appearance_page(values)
        self._build_units_page()
        for contribution in sorted(
            pages,
            key=lambda page: (page.order, page.title.casefold(), page.id),
        ):
            self._add_plugin_page(contribution)

        self.category_tree.expandAll()
        if self._first_page_item is not None:
            self.category_tree.setCurrentItem(self._first_page_item)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_button is not None:
            set_button_role(ok_button, "primary")
        cancel_button = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if cancel_button is not None:
            set_button_role(cancel_button, "secondary")
        outer.addWidget(buttons)

    def _create_settings_table(self, definitions: list[tuple[str, str]]) -> QTableWidget:
        table = self._property_table(definitions)
        fit_property_columns(table)
        return table

    def _add_page(
        self,
        page_id: str,
        title: str,
        page: QWidget,
        icon: str | Path | QIcon | None = None,
        group: str | None = None,
        group_icon: str | Path | QIcon | None = None,
    ) -> None:
        # The categories read as a Carbon side nav: text only. Page icons are
        # accepted for plugin pages but not shown.
        del icon, group_icon
        scroll = QScrollArea(self.page_stack)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setWidget(page)
        page_index = self.page_stack.addWidget(scroll)

        group_name = group.strip() if isinstance(group, str) else ""
        if group_name:
            group_item = self._group_items.get(group_name)
            if group_item is None:
                group_item = QTreeWidgetItem([group_name])
                group_item.setFirstColumnSpanned(True)
                group_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                group_item.setFont(0, carbon.text_font(carbon.TextRole.HEADING))
                self.category_tree.addTopLevelItem(group_item)
                self._group_items[group_name] = group_item
            item = QTreeWidgetItem(group_item, [title])
        else:
            item = QTreeWidgetItem(self.category_tree, [title])

        item.setData(0, Qt.ItemDataRole.UserRole, page_id)
        item.setData(0, Qt.ItemDataRole.UserRole + 1, page_index)
        if self._first_page_item is None:
            self._first_page_item = item

    def _on_category_changed(
        self,
        current: QTreeWidgetItem | None,
        _previous: QTreeWidgetItem | None,
    ) -> None:
        if current is None:
            return
        index = current.data(0, Qt.ItemDataRole.UserRole + 1)
        if isinstance(index, int) and index >= 0:
            self.page_stack.setCurrentIndex(index)
        elif current.childCount() > 0:
            first_child = current.child(0)
            if first_child is not None:
                self.category_tree.setCurrentItem(first_child)

    @staticmethod
    def _page_container(title: str) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 8, 12, 8)
        layout.setSpacing(12)
        layout.addWidget(page_heading(title))
        return page, layout

    @staticmethod
    def _add_check(table: QTableWidget, row: int, text: str, checked: bool) -> QCheckBox:
        """A check box, ``text`` beside it, as the value of ``row``."""
        check = QCheckBox(text)
        check.setChecked(checked)
        cell = QWidget()
        layout = QHBoxLayout(cell)
        layout.setContentsMargins(6, 0, 0, 0)
        layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(check)
        table.setCellWidget(row, 1, cell)
        return check

    def _build_general_page(self, values: StudioSettings) -> None:
        page, layout = self._page_container(self.tr("General Settings"))

        language_layout = add_section(layout, self.tr("Language"), spacing=4)
        language_table = self._create_settings_table([("language", self.tr("Language"))])
        self.language_combo = QComboBox()
        self.language_combo.addItem(self.tr("System"), SYSTEM)
        for code, name in languages().items():
            self.language_combo.addItem(name, code)
        self.language_combo.setCurrentIndex(max(0, self.language_combo.findData(values.language)))
        language_table.setCellWidget(0, 1, self.language_combo)
        self._fit_table_height(language_table, 1)
        language_layout.addWidget(language_table)
        self.language_note = QLabel(self.tr("The language takes effect when Studio restarts."))
        set_text_style(self.language_note, role=carbon.TextRole.LABEL, color="text-secondary")
        language_layout.addWidget(self.language_note)

        # 1. Startup
        s1_layout = add_section(layout, self.tr("Startup"), spacing=4)
        t1 = self._create_settings_table(
            [
                ("reopen_last_project", self.tr("Reopen Last Project")),
                ("recent_project_limit", self.tr("Recent Projects Limit")),
                ("check_for_updates", self.tr("Updates")),
            ]
        )
        self.reopen_check = self._add_check(
            t1, 0, self.tr("Reopen the last project at startup"), values.reopen_last_project
        )

        self.recent_limit_spin = QSpinBox()
        self.recent_limit_spin.setRange(1, 20)
        self.recent_limit_spin.setValue(values.recent_project_limit)
        self.recent_limit_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        t1.setCellWidget(1, 1, self.recent_limit_spin)
        self.updates_check = self._add_check(
            t1, 2, self.tr("Look for new versions once a day"), values.check_for_updates
        )

        self._fit_table_height(t1, 3)
        s1_layout.addWidget(t1)

        # 2. Validation
        s2_layout = add_section(layout, self.tr("Validation"), spacing=4)
        t2 = self._create_settings_table([("validation_strictness", self.tr("Schema Validation"))])
        self.validation_strictness_combo = QComboBox()
        self.validation_strictness_combo.addItem(
            self.tr("Strict: block on validation errors (read-only or cancel)"),
            "strict",
        )
        self.validation_strictness_combo.addItem(
            self.tr("Warn: open read-only and show a status-bar warning"),
            "warn",
        )
        self.validation_strictness_combo.addItem(
            self.tr("Off: skip runtime validation"),
            "off",
        )
        idx = self.validation_strictness_combo.findData(values.validation_strictness)
        self.validation_strictness_combo.setCurrentIndex(idx if idx >= 0 else 0)
        t2.setCellWidget(0, 1, self.validation_strictness_combo)
        self._fit_table_height(t2, 1)
        s2_layout.addWidget(t2)
        fit_property_columns(language_table, t1, t2)

        layout.addStretch(1)
        self._add_page(
            "general", self.tr("General"), page, "settings_general", group=self.tr("Application")
        )

    def _build_appearance_page(self, values: StudioSettings) -> None:
        page, layout = self._page_container(self.tr("Appearance Settings"))
        section_layout = add_section(layout, self.tr("Theme"), spacing=4)
        table = self._create_settings_table(
            [("theme", self.tr("Color Theme")), ("font_size", self.tr("Font Size"))]
        )
        self.theme_combo = QComboBox()
        for theme, name in carbon.theme_names().items():
            self.theme_combo.addItem(name, theme)
        index = self.theme_combo.findData(values.theme)
        self.theme_combo.setCurrentIndex(index if index >= 0 else 0)
        table.setCellWidget(0, 1, self.theme_combo)
        self.font_size_combo = QComboBox()
        for size, (name, _pixels) in carbon.FONT_SIZES.items():
            self.font_size_combo.addItem(shown(name), size)
        font_index = self.font_size_combo.findData(values.font_size)
        self.font_size_combo.setCurrentIndex(font_index if font_index >= 0 else 0)
        table.setCellWidget(1, 1, self.font_size_combo)
        self._fit_table_height(table, 2)
        section_layout.addWidget(table)
        # Fonts copied into open widgets keep their size, so a new size waits
        # for a restart rather than showing two sizes at once.
        self.font_size_note = QLabel(self.tr("The font size takes effect when Studio restarts."))
        set_text_style(self.font_size_note, role=carbon.TextRole.LABEL, color="text-secondary")
        section_layout.addWidget(self.font_size_note)
        layout.addStretch(1)
        self._add_page(
            "appearance",
            self.tr("Appearance"),
            page,
            "settings_appearance",
            group=self.tr("Application"),
        )

    def _build_units_page(self) -> None:
        from setuav_studio.units import QUANTITIES, RESULT_DIGITS, get_unit_manager

        um = get_unit_manager()
        page, layout = self._page_container(self.tr("Units"))

        self._units_updating = True
        self._unit_combos = {}

        # 1. Preset System
        s1_layout = add_section(layout, self.tr("Unit Preset"), spacing=4)
        t1 = self._create_settings_table([("preset", self.tr("System Preset"))])
        self.units_preset_combo = QComboBox()
        self.units_preset_combo.addItem(self.tr("Metric (SI Standard)"), "si")
        self.units_preset_combo.addItem(self.tr("Aviation Standard"), "aviation")
        self.units_preset_combo.addItem(self.tr("Imperial (US Customary)"), "imperial")
        self.units_preset_combo.addItem(self.tr("Custom"), "custom")

        preset_idx = self.units_preset_combo.findData(um.get_active_preset())
        self.units_preset_combo.setCurrentIndex(preset_idx if preset_idx >= 0 else 0)
        self.units_preset_combo.currentIndexChanged.connect(self._on_units_preset_changed)
        t1.setCellWidget(0, 1, self.units_preset_combo)
        self._fit_table_height(t1, 1)
        s1_layout.addWidget(t1)

        # 2. Physical Quantities
        s2_layout = add_section(layout, self.tr("Physical Quantities"), spacing=4)
        quantity_defs = [(q_id, shown(q_def.name)) for q_id, q_def in QUANTITIES.items()]
        t2 = self._create_settings_table(quantity_defs)

        for row, (q_id, q_def) in enumerate(QUANTITIES.items()):
            combo = QComboBox()
            for u_id, u_def in q_def.units.items():
                combo.addItem(f"{shown(u_def.name)} ({u_def.symbol})", u_id)
            cur_unit = um.get_display_unit(q_id)
            idx = combo.findData(cur_unit)
            if idx >= 0:
                combo.setCurrentIndex(idx)
            combo.currentIndexChanged.connect(lambda _idx, q=q_id: self._on_single_unit_changed(q))
            self._unit_combos[q_id] = combo
            t2.setCellWidget(row, 1, combo)

        self._fit_table_height(t2, len(QUANTITIES))
        s2_layout.addWidget(t2)

        # 3. The digits of computed values
        s3_layout = add_section(layout, self.tr("Precision"), spacing=4)
        t3 = self._create_settings_table([("result_digits", self.tr("Results"))])
        self.result_digits_combo = QComboBox()
        for digits in RESULT_DIGITS:
            text = (
                self.tr("Full")
                if digits == RESULT_DIGITS[-1]
                else self.tr("%n significant digit(s)", "", digits)
            )
            self.result_digits_combo.addItem(text, digits)
        self.result_digits_combo.setCurrentIndex(
            self.result_digits_combo.findData(um.result_digits)
        )
        t3.setCellWidget(0, 1, self.result_digits_combo)
        self._fit_table_height(t3, 1)
        s3_layout.addWidget(t3)
        fit_property_columns(t1, t2, t3)

        self._units_updating = False
        layout.addStretch(1)
        self._add_page(
            "units", self.tr("Units"), page, "settings_units", group=self.tr("Application")
        )

    def _on_units_preset_changed(self) -> None:
        if self._units_updating:
            return
        from setuav_studio.units import PRESETS

        preset_id = str(self.units_preset_combo.currentData())
        if preset_id not in PRESETS:
            return
        preset_map = PRESETS[preset_id]
        self._units_updating = True
        try:
            for q_id, combo in self._unit_combos.items():
                target_unit = preset_map.get(q_id)
                if target_unit:
                    idx = combo.findData(target_unit)
                    if idx >= 0:
                        combo.setCurrentIndex(idx)
        finally:
            self._units_updating = False

    def _on_single_unit_changed(self, quantity_id: str) -> None:
        if self._units_updating:
            return
        from setuav_studio.units import PRESETS

        current_map = {q_id: str(c.currentData()) for q_id, c in self._unit_combos.items()}
        matched_preset = "custom"
        for p_id, p_map in PRESETS.items():
            if all(current_map.get(k) == v for k, v in p_map.items() if k != "name"):
                matched_preset = p_id
                break

        self._units_updating = True
        try:
            idx = self.units_preset_combo.findData(matched_preset)
            if idx >= 0:
                self.units_preset_combo.setCurrentIndex(idx)
        finally:
            self._units_updating = False

    def apply_units(self) -> None:
        from setuav_studio.units import get_unit_manager

        um = get_unit_manager()
        preset_id = str(self.units_preset_combo.currentData())
        um.set_active_preset(preset_id)
        for q_id, combo in self._unit_combos.items():
            um.set_display_unit(q_id, str(combo.currentData()))
        um.result_digits = self.result_digits_combo.currentData()
        um.save_to_settings()

    def _add_plugin_page(self, contribution: SettingsPageContribution) -> None:
        page: QWidget | None
        try:
            page = contribution.factory()
            if not isinstance(page, QWidget):
                raise TypeError("settings page factory must return a QWidget")
            shown: QWidget = page
        except Exception as exc:
            logger.exception("Could not create settings page %s", contribution.id)
            page = None
            shown = QLabel(self.tr("Could not load this settings page.\n{error}").format(error=exc))
            shown.setWordWrap(True)

        self._plugin_pages.append((contribution, page))
        self._add_page(
            contribution.id,
            contribution.title,
            shown,
            contribution.icon,
            contribution.group,
            contribution.group_icon,
        )

    def values(self) -> StudioSettings:
        return StudioSettings(
            reopen_last_project=self.reopen_check.isChecked(),
            recent_project_limit=self.recent_limit_spin.value(),
            validation_strictness=str(self.validation_strictness_combo.currentData()),
            theme=str(self.theme_combo.currentData()),
            font_size=str(self.font_size_combo.currentData()),
            check_for_updates=self.updates_check.isChecked(),
            language=str(self.language_combo.currentData()),
        )

    def apply_plugin_pages(self) -> None:
        """Persist plugin pages after the dialog has been accepted.

        A plugin page that fails to apply does not stop the others; the
        failures are shown to the user.
        """
        failures: list[str] = []
        for contribution, page in self._plugin_pages:
            if contribution.apply is None or page is None:
                continue
            try:
                contribution.apply(page)
            except Exception as exc:
                logger.exception("Could not apply settings page %s", contribution.id)
                failures.append(f"{contribution.title}: {exc}")
        if failures:
            MessageDialog.warning(
                self,
                self.tr("Settings"),
                self.tr("Some settings could not be applied:\n") + "\n".join(failures),
            )


def _as_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).lower() in {"1", "true", "yes"}
