import unittest

from setuav_studio.api import StudioAPI
from setuav_studio.ui.style.carbon import CarbonStyle
from tests._common import get_qapp


class PlanformHeaderTests(unittest.TestCase):
    def test_driver_column_shows_its_whole_header(self) -> None:
        from plugins.geometry.editors.lifting_surface.planform_driver_table import (
            DriverPlanformTable,
        )

        app = get_qapp()
        table = DriverPlanformTable(
            ["span", "root_chord", "tip_chord"],
            lambda *_args: None,
            lambda *_args: None,
            StudioAPI(),
        )
        self.addCleanup(table.deleteLater)
        # The Carbon style alone: re-theming the app would touch widgets other
        # tests left behind.
        style = CarbonStyle()
        table.setStyle(style)
        self.addCleanup(style.deleteLater)
        table.resize(480, 300)
        table.show()
        app.processEvents()
        header = table.horizontalHeader()
        for column in range(2):
            self.assertGreaterEqual(
                header.sectionSize(column), header.sectionSizeFromContents(column).width()
            )


if __name__ == "__main__":
    unittest.main()
