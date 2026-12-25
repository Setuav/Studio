"""The Carbon color popup: palette, recent colors, hex entry, and its callers."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QColorDialog, QDialogButtonBox

from setuav_studio.api import StudioAPI
from setuav_studio.project import create_project
from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.carbon_tokens import COLORS
from setuav_studio.ui.style.theme import apply_theme
from setuav_studio.ui.widget.color_picker import ColorPickerWidget
from setuav_studio.ui.widget.color_popup import (
    FAMILIES,
    GRADES,
    RECENT_LIMIT,
    ColorPopup,
    recent_colors,
    remember_color,
)
from setuav_studio.ui.widget.window_frame import DialogTitleBar
from tests._common import get_qapp


class ColorPopupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        apply_theme(self.app, carbon.DEFAULT_THEME)

    def _popup(self, current: str) -> ColorPopup:
        popup = ColorPopup(QColor(current), "Component Color")
        self.addCleanup(popup.deleteLater)
        return popup

    def test_the_palette_is_carbon_and_marks_the_current_color(self) -> None:
        current = COLORS["blue-60"]
        popup = self._popup(current)
        self.assertEqual(len(popup.swatches), len(FAMILIES) * len(GRADES))
        palette = {swatch.value.name() for swatch in popup.swatches}
        self.assertEqual(palette, {COLORS[f"{f}-{g}"] for f in FAMILIES for g in GRADES})
        checked = [swatch.value.name() for swatch in popup.swatches if swatch.isChecked()]
        self.assertEqual(checked, [current])
        self.assertEqual(popup.hex_edit.text(), current.upper())
        # No recent colors yet: the row and its label stay hidden.
        self.assertFalse(popup.recent_label.isVisibleTo(popup))

    def test_a_swatch_picks_its_color_and_becomes_recent(self) -> None:
        popup = self._popup("#000000")
        red = next(s for s in popup.swatches if s.value.name() == COLORS["red-50"])
        red.click()
        self.assertEqual(popup.chosen(), QColor(COLORS["red-50"]))
        self.assertEqual(popup.result(), ColorPopup.DialogCode.Accepted)
        self.assertEqual(recent_colors(), [COLORS["red-50"].upper()])

        again = self._popup("#000000")
        self.assertTrue(again.recent_label.isVisibleTo(again))
        self.assertEqual(len(again.swatches), len(FAMILIES) * len(GRADES) + 1)

    def test_recent_colors_keep_the_newest_first_without_repeats(self) -> None:
        for index in range(RECENT_LIMIT + 2):
            remember_color(QColor(index, 0, 0))
        remember_color(QColor(3, 0, 0))
        recent = recent_colors()
        self.assertEqual(len(recent), RECENT_LIMIT)
        self.assertEqual(recent[0], QColor(3, 0, 0).name().upper())
        self.assertEqual(len(set(recent)), len(recent))

    def test_a_hex_code_picks_any_color_and_a_partial_one_waits(self) -> None:
        popup = self._popup("#000000")
        popup.hex_edit.setText("#12AB")
        popup.hex_edit.returnPressed.emit()
        self.assertIsNone(popup.chosen())
        popup.hex_edit.setText("12ab9f")
        popup.hex_edit.returnPressed.emit()
        self.assertEqual(popup.chosen(), QColor("#12AB9F"))

    def test_enter_after_a_partial_hex_code_opens_no_dialog(self) -> None:
        popup = self._popup("#000000")
        popup.show()
        popup.hex_edit.setText("#12")
        with patch.object(ColorPopup, "_open_color_dialog") as more:
            QTest.keyClick(popup.hex_edit, Qt.Key.Key_Return)
        more.assert_not_called()
        self.assertTrue(popup.isVisible())
        popup.hide()

    def test_more_opens_qts_own_dialog_not_the_desktops(self) -> None:
        popup = self._popup("#000000")
        seen = {}

        def exec_dialog(dialog: QColorDialog) -> int:
            seen["native"] = not dialog.testOption(
                QColorDialog.ColorDialogOption.DontUseNativeDialog
            )
            seen["frame"] = dialog.property("setuavWindowFrame")
            footer = dialog.findChild(QDialogButtonBox)
            assert footer is not None
            seen["roles"] = {
                footer.standardButton(b): b.property("setuavButtonRole") for b in footer.buttons()
            }
            dialog.setCurrentColor(QColor("#336699"))
            dialog.accept()
            return 1

        with patch.object(QColorDialog, "exec", exec_dialog):
            popup.more_button.click()
        self.assertFalse(seen["native"])
        # It wears Studio's dialog frame, with OK as the primary button.
        self.assertIsInstance(seen["frame"], DialogTitleBar)
        self.assertEqual(seen["roles"][QDialogButtonBox.StandardButton.Ok], "primary")
        self.assertEqual(seen["roles"][QDialogButtonBox.StandardButton.Cancel], "secondary")
        self.assertEqual(popup.chosen(), QColor("#336699"))

    def test_component_color_and_color_cells_open_the_popup(self) -> None:
        from setuav_studio.ui.editor import TransformEditor

        api = StudioAPI()
        with tempfile.TemporaryDirectory() as tmpdir:
            project = create_project(Path(tmpdir) / "plane.suav")
            project.data["components"] = [{"id": "wing", "name": "Wing"}]
            api._host.set_project(project)
            wing = project.get_component("wing")
            assert wing is not None
            editor = TransformEditor(api, wing)
            self.addCleanup(editor.deleteLater)
            with patch(
                "setuav_studio.ui.editor.transform.pick_color", return_value=QColor("#0F62FE")
            ) as pick:
                editor.color_button.click()
            self.assertIs(pick.call_args.args[1], editor.color_button)
            self.assertEqual(api.component_color("wing"), "#0F62FE")

        cell = ColorPickerWidget("#000000", label="Line")
        self.addCleanup(cell.deleteLater)
        with patch(
            "setuav_studio.ui.widget.color_picker.pick_color", return_value=QColor("#24A148")
        ):
            cell.swatch_button.click()
        self.assertEqual(cell.hex_text(), "#24A148")
        self.assertEqual(cell.swatch_button.property("setuavColorSwatch"), "#24a148")
        cell.resize(200, 28)
        cell.show()
        self.addCleanup(cell.close)
        self.app.processEvents()
        self.assertEqual(cell.swatch_button.size().width(), cell.swatch_button.size().height())
        self.assertEqual(cell.swatch_button.height(), cell.height())

    def test_appearance_color_controls_use_light_surface_in_light_themes(self) -> None:
        from setuav_studio.ui.editor import TransformEditor

        self.addCleanup(apply_theme, self.app, carbon.DEFAULT_THEME)
        api = StudioAPI()
        with tempfile.TemporaryDirectory() as tmpdir:
            project = create_project(Path(tmpdir) / "plane.suav")
            project.data["components"] = [{"id": "wing", "name": "Wing", "color": "#EE5396"}]
            api._host.set_project(project)
            wing = project.get_component("wing")
            assert wing is not None
            editor = TransformEditor(api, wing)
            self.addCleanup(editor.deleteLater)
            self.assertTrue(editor.default_color_button.isFlat())

            for theme in ("white", "g10"):
                with self.subTest(theme=theme):
                    apply_theme(self.app, theme)
                    editor.color_button.resize(140, 24)
                    image = editor.color_button.grab().toImage()
                    # Pixel to the right of the swatch square and hex text must be light, not #393939.
                    bg_pixel = image.pixelColor(image.width() - 6, image.height() // 2)
                    self.assertGreater(bg_pixel.lightness(), 200)


if __name__ == "__main__":
    unittest.main()
