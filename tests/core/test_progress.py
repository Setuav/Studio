"""Carbon's progress bar and the places that show progress."""

from __future__ import annotations

import threading
import unittest

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout

from setuav_studio.ui.dialog.task_manager import TaskManagerDialog
from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.theme import apply_theme
from setuav_studio.ui.widget.progress import TRACK_HEIGHTS, ProgressBar
from tests._common import get_qapp, studio_api_with_ui


class ProgressBarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        apply_theme(self.app, carbon.DEFAULT_THEME)

    def _show(self, bar: ProgressBar) -> ProgressBar:
        bar.resize(200, bar.sizeHint().height())
        bar.show()
        self.addCleanup(bar.close)
        self.app.processEvents()
        return bar

    def test_the_track_fills_in_interactive_by_the_value(self) -> None:
        bar = self._show(ProgressBar("Meshing", "2 of 8 parts"))
        bar.setRange(0, 8)
        bar.setValue(2)
        self.assertAlmostEqual(bar.fraction(), 0.25)
        self.assertEqual((bar.label(), bar.helperText()), ("Meshing", "2 of 8 parts"))
        track = bar._track
        self.assertEqual(track.height(), TRACK_HEIGHTS["big"])
        image = track.grab().toImage()
        y = image.height() // 2
        done = carbon.color("interactive").name()
        self.assertEqual(image.pixelColor(1, y).name(), done)
        self.assertEqual(image.pixelColor(int(image.width() * 0.2), y).name(), done)
        self.assertNotEqual(image.pixelColor(int(image.width() * 0.3), y).name(), done)
        # A value outside the range is held to it.
        bar.setValue(20)
        self.assertEqual(bar.fraction(), 1.0)

    def test_an_empty_range_slides_only_while_shown(self) -> None:
        bar = self._show(ProgressBar("Running"))
        bar.setRange(0, 0)
        self.assertTrue(bar.is_indeterminate())
        self.assertTrue(bar.is_animating())
        bar.hide()
        self.assertFalse(bar.is_animating())
        bar.show()
        self.assertTrue(bar.is_animating())
        bar.setRange(0, 10)
        self.assertFalse(bar.is_animating())

    def test_inline_puts_the_label_beside_a_small_track_without_helper(self) -> None:
        bar = self._show(ProgressBar("Saving", "helper", inline=True, size="small"))
        self.assertEqual(bar._track.height(), TRACK_HEIGHTS["small"])
        self.assertFalse(bar._helper.isVisible())
        self.assertLess(bar._label.geometry().right(), bar._track.geometry().left())
        self.assertEqual(bar._label.font().pointSizeF(), QApplication.font().pointSizeF())

    def test_inline_writes_the_percentage_in_a_fixed_space_after_the_track(self) -> None:
        bar = self._show(ProgressBar(inline=True, size="small"))
        bar.setFixedWidth(200)
        bar.setRange(0, 3)
        bar.setValue(1)
        self.app.processEvents()
        self.assertEqual(bar._percent.text(), "33%")
        self.assertLess(bar._track.geometry().right(), bar._percent.geometry().left())
        track = bar._track.width()
        bar.setValue(3)
        self.app.processEvents()
        self.assertEqual((bar._percent.text(), bar._track.width()), ("100%", track))
        bar.setRange(0, 0)
        self.assertFalse(bar._percent.isVisible())
        # The stacked type shows no percentage.
        self.assertFalse(self._show(ProgressBar("Saving"))._percent.isVisible())

    def test_the_track_takes_the_layer_above_its_surface(self) -> None:
        bar = self._show(ProgressBar())
        self.assertEqual(
            bar._track.grab().toImage().pixelColor(5, 2).name(), carbon.color("layer-01").name()
        )
        dialog = QDialog()
        self.addCleanup(dialog.close)
        QVBoxLayout(dialog).addWidget(on_layer := ProgressBar())
        dialog.show()
        self.app.processEvents()
        self.assertEqual(
            on_layer._track.grab().toImage().pixelColor(5, 2).name(),
            carbon.color("layer-02").name(),
        )


class TaskProgressTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def test_task_manager_shows_carbon_bars_and_body_text(self) -> None:
        api = studio_api_with_ui()
        gate = threading.Event()
        handle = api.tasks.submit(name="Mesh Wing", target=lambda _t: gate.wait(5.0))
        self.addCleanup(gate.set)
        for _ in range(200):
            QCoreApplication.processEvents()
            if handle.status == "running":
                break
            threading.Event().wait(0.01)
        dialog = TaskManagerDialog(api)
        self.addCleanup(dialog.deleteLater)
        dialog._refresh_all()
        table = dialog._active_table
        bar = table.cellWidget(0, 3)
        self.assertIsInstance(bar, ProgressBar)
        assert isinstance(bar, ProgressBar)
        self.assertEqual(bar.contentsMargins().left(), carbon.PADDING)
        # The step has its own column; the bar column keeps one width.
        step = table.item(0, 2)
        assert step is not None
        self.assertEqual(step.text(), "Running…")
        self.assertEqual(bar.label(), "")
        header = table.horizontalHeader()
        self.assertEqual(header.sectionResizeMode(3), header.ResizeMode.Fixed)
        body = QApplication.font()
        for column in (0, 1, 2, 4):
            item = table.item(0, column)
            assert item is not None
            # Carbon table cells are body text: no small bold label font.
            self.assertEqual(item.font().pointSizeF(), body.pointSizeF())
            self.assertFalse(item.font().bold())
        gate.set()
        for _ in range(200):
            QCoreApplication.processEvents()
            if handle.status == "success":
                break
            threading.Event().wait(0.01)
        dialog._refresh_all()
        status = dialog._history_table.item(0, 2)
        assert status is not None
        self.assertEqual(status.text(), "Succeeded")
        self.assertFalse(status.icon().isNull())
        self.assertEqual(status.font().pointSizeF(), body.pointSizeF())


if __name__ == "__main__":
    unittest.main()
