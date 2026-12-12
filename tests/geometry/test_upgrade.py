import unittest
from pathlib import Path

from plugins.geometry.upgrade import upgrade_tip_caps
from setuav_studio.api import StudioAPI
from setuav_studio.project import ProjectDocument

_TIP_CAP = "org.setuav.core:tip-cap"


def _wing(wing_id: str, tip_treatment: dict | None) -> dict:
    from plugins.geometry.creation import AirframeCreationController

    geometry = AirframeCreationController._wing_geometry(True, 500.0, 200.0, 120.0, "2412")
    if tip_treatment is not None:
        geometry["tip_treatment"] = tip_treatment
    return {
        "id": wing_id,
        "name": wing_id,
        "type": "org.setuav.core:lifting-surface",
        "parameters": {"geometry": geometry},
    }


class TipCapUpgradeTests(unittest.TestCase):
    def test_winglets_and_tip_treatments_become_tip_caps(self) -> None:
        winglet = {
            "id": "wing-winglet",
            "name": "Winglet",
            "type": "org.setuav.core:winglet",
            "attach_to": "wing",
            "parameters": {"geometry": {"anchor": "wing_tip", "winglet_height": 90.0}},
        }
        data = {
            "components": [
                _wing("wing", {"type": "round", "length": 20.0, "offset_x": 0.0}),
                winglet,
                _wing("tail", {"type": "raked", "length": 30.0}),
                _wing("fin", {"type": "flat"}),
                _wing("canard", None),
            ]
        }
        self.assertTrue(upgrade_tip_caps(data))
        caps = {c["attach_to"]: c for c in data["components"] if c["type"] == _TIP_CAP}
        # The winglet keeps the wing's tip; its round tip treatment is dropped.
        self.assertEqual(set(caps), {"wing", "tail"})
        self.assertEqual(caps["wing"]["id"], "wing-winglet")
        self.assertEqual(caps["wing"]["parameters"]["geometry"]["type"], "winglet")
        self.assertEqual(
            caps["tail"]["parameters"]["geometry"],
            {"anchor": "wing_tip", "type": "raked", "length": 30.0},
        )
        for component in data["components"]:
            self.assertNotIn("tip_treatment", component["parameters"]["geometry"])
        self.assertFalse(upgrade_tip_caps(data), "upgraded data stays as it is")

    def test_opening_an_old_project_upgrades_it_and_marks_it_modified(self) -> None:
        from plugins.geometry import AirframeDesignPlugin

        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        plugin.activate(api)
        self.addCleanup(lambda: plugin.deactivate(api))
        project = ProjectDocument(
            Path("old.json"),
            "json",
            {"components": [_wing("wing", {"type": "sharp", "length": 15.0, "offset_x": 0.0})]},
        )
        api._host.set_project(project)
        self.assertEqual([c["type"] for c in project.data["components"]][-1], _TIP_CAP)
        self.assertTrue(project.modified)


if __name__ == "__main__":
    unittest.main()
