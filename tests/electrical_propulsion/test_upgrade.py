"""Tests for the rewrites of propulsion project data saved in older layouts."""

from __future__ import annotations

import unittest

from plugins.electrical_propulsion.upgrade import upgrade_propulsor_mirror_planes

_PROPULSOR = "org.setuav.core:propulsor"


class PropulsorMirrorPlaneUpgradeTests(unittest.TestCase):
    def test_a_mirror_of_its_own_becomes_the_xz_plane_and_a_followed_one_none(self) -> None:
        def propulsor(component_id: str, **parameters: object) -> dict:
            return {"id": component_id, "type": _PROPULSOR, "parameters": dict(parameters)}

        data = {
            "components": [
                propulsor("pair", symmetry="bilateral", mirror=True, motor_kv=900.0),
                propulsor("follows", symmetry="auto", mirror=True),
                propulsor("single", symmetry="single", mirror=False),
                propulsor("old", mirror=True),
                propulsor("plain", motor_kv=900.0),
            ]
        }

        self.assertTrue(upgrade_propulsor_mirror_planes(data))

        self.assertEqual(
            [c.get("mirror") for c in data["components"]], ["XZ", None, None, "XZ", None]
        )
        self.assertEqual(data["components"][0]["parameters"], {"motor_kv": 900.0})
        self.assertFalse(upgrade_propulsor_mirror_planes(data))


if __name__ == "__main__":
    unittest.main()
