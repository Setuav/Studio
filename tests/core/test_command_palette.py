"""Unit tests for Command Palette dialog."""

from __future__ import annotations

import unittest

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QKeyEvent, QKeySequence

from setuav_studio.api.api import StudioAPI
from setuav_studio.ui.shell.command_palette import CommandItem, CommandPaletteDialog
from setuav_studio.ui.shell.window import MainWindow
from setuav_studio.ui.style.theme import apply_theme
from tests._common import get_qapp


class TestCommandPalette(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()
        # The rows are measured in the fonts of the application's theme.
        apply_theme(cls.app)

    def setUp(self) -> None:
        self.api = StudioAPI()
        self.window = MainWindow(self.api)
        self.am = self.window.action_manager

    def tearDown(self) -> None:
        self.window.close()
        QCoreApplication.processEvents()

    def test_rows_are_carbon_menu_items_in_body_text(self) -> None:
        from PySide6.QtWidgets import QApplication

        from setuav_studio.ui.shell.command_palette import _CommandItemWidget
        from setuav_studio.ui.style import carbon

        row = _CommandItemWidget(
            CommandItem(id="file.save", title="Save", category="File", shortcut="Ctrl+S")
        )
        self.addCleanup(row.deleteLater)
        self.assertEqual(row.height(), carbon.CONTROL_HEIGHT)
        layout = row.layout()
        assert layout is not None
        margins = layout.contentsMargins()
        self.assertEqual((margins.left(), margins.right()), (carbon.PADDING, carbon.PADDING))
        self.assertEqual(row.category_label.text(), "File:")
        body = QApplication.font().pointSizeF()
        for label in (row.category_label, row.title_label, row.shortcut_label):
            self.assertEqual(label.font().pointSizeF(), body)
            self.assertFalse(label.font().bold())

    def test_each_list_row_is_as_tall_as_its_command_widget(self) -> None:
        from PySide6.QtWidgets import QApplication

        from setuav_studio.ui.style import carbon

        dlg = CommandPaletteDialog(self.window, self.api)
        self.addCleanup(dlg.deleteLater)
        dlg.populate_and_show(self.am)
        QApplication.processEvents()
        rows = dlg.list_widget
        self.assertGreater(rows.count(), 1)
        for index in range(rows.count()):
            item = rows.item(index)
            widget = rows.itemWidget(item)
            assert widget is not None
            # The selection fills the row, so the row must be where the text is.
            self.assertEqual(rows.visualItemRect(item), widget.geometry())
            self.assertEqual(widget.height(), carbon.CONTROL_HEIGHT)

    def test_command_palette_action_registered(self) -> None:
        self.assertIn("core.command_palette.open", self.am.command_actions)
        act = self.am.command_actions["core.command_palette.open"]
        self.assertEqual(act.shortcut(), QKeySequence("Ctrl+Shift+P"))

    def test_command_palette_dialog_collects_commands(self) -> None:
        dlg = CommandPaletteDialog(self.window, self.api)
        commands = dlg._collect_commands(self.am)
        self.assertGreater(len(commands), 0)

        # Should include core commands
        titles = [c.title for c in commands]
        self.assertTrue(any("Open" in t or "New" in t for t in titles))
        self.assertTrue(any("Task Manager" in t for t in titles))
        self.assertTrue(any("Command Palette" in t for t in titles))
        self.assertTrue(any("Settings" in t for t in titles))

    def test_command_palette_filter(self) -> None:
        dlg = CommandPaletteDialog(self.window, self.api)
        dlg.populate_and_show(self.am)
        QCoreApplication.processEvents()

        # Filter for 'task'
        dlg.search_edit.setText("task")
        QCoreApplication.processEvents()
        self.assertGreater(len(dlg._filtered_commands), 0)
        top = dlg._filtered_commands[0]
        self.assertIn("Task", top.title)

        # Filter for non-existent text
        dlg.search_edit.setText("xyznonexistent123")
        QCoreApplication.processEvents()
        self.assertEqual(len(dlg._filtered_commands), 0)

        dlg.close()

    def test_command_palette_execution(self) -> None:
        executed = []
        custom_cmd = CommandItem(
            id="test.custom",
            title="Custom Test Command",
            category="Test",
            callback=lambda: executed.append(True),
        )
        dlg = CommandPaletteDialog(self.window, self.api)
        dlg._commands = [custom_cmd]
        dlg._filter_commands("")
        QCoreApplication.processEvents()

        # Execute
        dlg._execute_command(custom_cmd)
        self.assertEqual(executed, [True])

    def test_command_palette_keyboard_navigation(self) -> None:
        executed = []
        cmd1 = CommandItem(
            id="1", title="Cmd 1", category="Test", callback=lambda: executed.append(1)
        )
        cmd2 = CommandItem(
            id="2", title="Cmd 2", category="Test", callback=lambda: executed.append(2)
        )

        dlg = CommandPaletteDialog(self.window, self.api)
        dlg._commands = [cmd1, cmd2]
        dlg._filter_commands("")
        QCoreApplication.processEvents()

        self.assertEqual(dlg.list_widget.currentRow(), 0)

        # Press Down arrow
        down_event = QKeyEvent(
            QKeyEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier
        )
        dlg.eventFilter(dlg, down_event)
        self.assertEqual(dlg.list_widget.currentRow(), 1)

        # Press Enter key
        enter_event = QKeyEvent(
            QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier
        )
        dlg.eventFilter(dlg, enter_event)
        self.assertEqual(executed, [2])


if __name__ == "__main__":
    unittest.main()
