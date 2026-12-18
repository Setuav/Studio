"""Tests for application settings persistence and dialog extension pages."""

from __future__ import annotations

import unittest
from typing import Any, ClassVar, cast
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTreeWidgetItem,
    QWidget,
)

from setuav_studio.ui.api import SettingsPageContribution
from setuav_studio.ui.settings.settings_pages import SettingsDialog, StudioSettings, _as_bool
from setuav_studio.ui.widget.window_frame import DialogTitleBar
from tests._common import get_qapp


class _FakeSettings:
    values: ClassVar[dict[str, object]] = {}

    def value(self, key: str, fallback: object = None) -> object:
        return self.values.get(key, fallback)

    def setValue(self, key: str, value: object) -> None:
        self.values[key] = value


class CoreSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        _FakeSettings.values = {}

    def test_settings_load_save_and_normalize_values(self) -> None:
        _FakeSettings.values = {
            "general/reopen_last_project": "yes",
            "general/recent_project_limit": "14",
            "general/validation_strictness": "warn",
            "appearance/theme": "g10",
            "appearance/font_size": "large",
        }
        with patch("PySide6.QtCore.QSettings", _FakeSettings):
            values = StudioSettings.load()
            values.save()

        self.assertEqual(
            values,
            StudioSettings(True, 14, "warn", "g10", "large"),
        )
        self.assertEqual(_FakeSettings.values["appearance/theme"], "g10")
        self.assertEqual(_FakeSettings.values["appearance/font_size"], "large")
        self.assertTrue(_as_bool(True))
        self.assertTrue(_as_bool("1"))
        self.assertFalse(_as_bool("off"))

    def test_settings_load_rejects_unknown_modes(self) -> None:
        _FakeSettings.values = {
            "general/validation_strictness": "invalid",
            "appearance/theme": "solarized",
            "appearance/font_size": "huge",
        }
        with patch("PySide6.QtCore.QSettings", _FakeSettings):
            values = StudioSettings.load()

        self.assertEqual(values.validation_strictness, "strict")
        self.assertEqual(values.theme, "g100")
        self.assertEqual(values.font_size, "default")

    def test_dialog_round_trips_built_in_values(self) -> None:
        dialog = SettingsDialog(StudioSettings(True, 12, "off", font_size="small"))
        self.addCleanup(dialog.deleteLater)

        self.assertEqual(dialog.category_tree.topLevelItemCount(), 1)
        app_item = dialog.category_tree.topLevelItem(0)
        self.assertIsNotNone(app_item)
        assert app_item is not None
        self.assertEqual(app_item.text(0), "Application")
        self.assertEqual(app_item.childCount(), 3)
        self.assertEqual(dialog.page_stack.currentIndex(), 0)
        self.assertEqual(
            dialog.values(),
            StudioSettings(True, 12, "off", font_size="small"),
        )
        self.assertEqual(
            [dialog.font_size_combo.itemText(i) for i in range(dialog.font_size_combo.count())],
            ["Small", "Default", "Large"],
        )

        invalid_values = StudioSettings(validation_strictness="invalid")
        invalid_dialog = SettingsDialog(invalid_values)
        self.addCleanup(invalid_dialog.deleteLater)
        self.assertEqual(invalid_dialog.validation_strictness_combo.currentData(), "strict")

    def test_plugin_pages_are_grouped_sorted_and_applied_safely(self) -> None:
        applied: list[QWidget] = []

        def fail_factory() -> QWidget:
            raise RuntimeError("factory failed")

        def fail_apply(_page: QWidget) -> None:
            raise RuntimeError("apply failed")

        pages = (
            SettingsPageContribution("z", "Zulu", QWidget, order=20, group="Geometry"),
            SettingsPageContribution(
                "a",
                "Alpha",
                QWidget,
                order=10,
                apply=applied.append,
                group="Geometry",
            ),
            SettingsPageContribution("plain", "Plain", QWidget, order=30),
            SettingsPageContribution("bad", "Bad", fail_factory, order=40, apply=fail_apply),
            SettingsPageContribution("wrong", "Wrong", cast(Any, lambda: object()), order=50),
            SettingsPageContribution("late", "Late", QWidget, order=60, apply=fail_apply),
        )
        with self.assertLogs("setuav_studio.ui.settings.settings_pages", level="ERROR"):
            dialog = SettingsDialog(StudioSettings(), pages=pages)
            with patch("setuav_studio.ui.settings.settings_pages.MessageDialog.warning") as warning:
                dialog.apply_plugin_pages()
        self.addCleanup(dialog.deleteLater)
        # Only the created page's failing apply is reported; "bad" has no page to apply.
        warning.assert_called_once()
        self.assertIn("Late: apply failed", warning.call_args.args[2])

        self.assertEqual(
            [item[0].id for item in dialog._plugin_pages],
            ["a", "z", "plain", "bad", "wrong", "late"],
        )
        self.assertEqual(len(applied), 1)
        self.assertIn("Geometry", dialog._group_items)
        self.assertEqual(dialog._group_items["Geometry"].childCount(), 2)

    def test_category_change_ignores_missing_or_invalid_page_indexes(self) -> None:
        dialog = SettingsDialog(StudioSettings())
        self.addCleanup(dialog.deleteLater)

        dialog._on_category_changed(None, None)
        item = QTreeWidgetItem(["Invalid"])
        dialog._on_category_changed(item, None)
        item.setData(0, Qt.ItemDataRole.UserRole + 1, -1)
        dialog._on_category_changed(item, None)
        self.assertEqual(dialog.page_stack.currentIndex(), 0)

    def test_plugin_pages_accept_icons_but_categories_show_text_only(self) -> None:
        pixmap = QPixmap(16, 16)
        pixmap.fill(QColor("#336699"))
        icon = QIcon(pixmap)
        pages = (
            SettingsPageContribution(
                "icon_page",
                "Icon Page",
                QWidget,
                icon=icon,
                group="Custom Icons",
                group_icon=icon,
            ),
            SettingsPageContribution("named_icon", "Named Icon", QWidget, icon="settings"),
        )
        dialog = SettingsDialog(StudioSettings(), pages=pages)
        self.addCleanup(dialog.deleteLater)

        group_item = dialog._group_items["Custom Icons"]
        child_item = group_item.child(0)
        assert child_item is not None
        self.assertEqual(child_item.text(0), "Icon Page")
        # Carbon side nav: neither groups nor pages show an icon.
        items: list[QTreeWidgetItem] = []
        for index in range(dialog.category_tree.topLevelItemCount()):
            top = dialog.category_tree.topLevelItem(index)
            assert top is not None
            items.append(top)
            items.extend(cast(QTreeWidgetItem, top.child(i)) for i in range(top.childCount()))
        self.assertGreater(len(items), 5)
        for item in items:
            self.assertTrue(item.icon(0).isNull(), item.text(0))

    def test_dialog_is_framed_and_values_take_the_spare_width(self) -> None:
        dialog = SettingsDialog(StudioSettings())
        self.addCleanup(dialog.deleteLater)

        self.assertIsInstance(dialog.property("setuavWindowFrame"), DialogTitleBar)
        self.assertTrue(dialog.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertGreaterEqual(dialog.width(), 960)

        tables = dialog.findChildren(QTableWidget)
        self.assertTrue(tables)
        for table in tables:
            header = table.horizontalHeader()
            self.assertEqual(header.sectionResizeMode(0), QHeaderView.ResizeMode.ResizeToContents)
            self.assertEqual(header.sectionResizeMode(1), QHeaderView.ResizeMode.Stretch)

        # The label columns of one page line up.
        general_tables = [
            table
            for table in tables
            if table.isAncestorOf(dialog.reopen_check)
            or table.isAncestorOf(dialog.validation_strictness_combo)
        ]
        self.assertEqual(len(general_tables), 2)
        widths = {table.horizontalHeader().minimumSectionSize() for table in general_tables}
        self.assertEqual(len(widths), 1)

        # A page scrolls as a whole: no table is shorter than its rows.
        for table in tables:
            with self.subTest(rows=table.rowCount()):
                header = table.horizontalHeader()
                rows = table.verticalHeader().defaultSectionSize() * table.rowCount()
                header_height = 0 if header.isHidden() else header.height()
                self.assertGreaterEqual(table.height(), header_height + rows)

        heading = dialog.findChild(QLabel, "settingsPageTitle")
        assert heading is not None
        self.assertEqual(heading.font().pointSizeF(), 15.0)
        self.assertFalse(heading.font().bold())

        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        assert ok is not None and cancel is not None
        self.assertEqual(ok.property("setuavButtonRole"), "primary")
        self.assertEqual(cancel.property("setuavButtonRole"), "secondary")


if __name__ == "__main__":
    unittest.main()


def test_units_and_plugin_choices_move_from_qsettings_to_the_settings_file_once() -> None:
    from PySide6.QtCore import QSettings

    from setuav_studio.settings import load_settings, save_settings
    from setuav_studio.ui.settings.migration import migrate_core_settings

    qsettings = QSettings()
    qsettings.setValue("units/length", "in")
    qsettings.setValue("plugins/disabled", ["org.example.a", "org.example.b"])
    qsettings.setValue("appearance/theme", "g10")
    save_settings({"print3d/printer": "kept"})
    try:
        migrate_core_settings()
        moved = load_settings()
        assert moved == {
            "print3d/printer": "kept",
            "units/length": "in",
            "plugins/disabled": ["org.example.a", "org.example.b"],
        }, "a settings file another part wrote first does not stop the move"

        save_settings({"units/length": "mm"})
        migrate_core_settings()
        assert load_settings()["units/length"] == "mm"
    finally:
        for key in ("units/length", "plugins/disabled", "appearance/theme"):
            qsettings.remove(key)
