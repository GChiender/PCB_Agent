"""External KiCad readback contract. PORT_SNAPSHOT and PORT_REFERENCE are native exports."""
import json
import os
from pathlib import Path
import unittest


@unittest.skipUnless(os.environ.get("PORT_SNAPSHOT") and os.environ.get("PORT_REFERENCE"),
                     "Requires both native KiCad captures")
class Readback(unittest.TestCase):
    def test_lower_side_land_is_represented(self):
        data = json.loads(Path(os.environ["PORT_SNAPSHOT"]).read_bytes())
        pad = [p for p in data["pads"] if p["ref"] == "J1" and p["pin"] == "3" and p["layers"] == [6]]
        self.assertEqual(len(pad), 1)
        self.assertIn("6", pad[0].get("copper", {}))
        self.assertGreater(len(pad[0]["copper"]["6"][0]), 3)

    def test_counts_for_frozen_copies(self):
        for key, n, sha in [("PORT_SNAPSHOT", 3281, "7691a02dc8089234"),
                            ("PORT_REFERENCE", 7280, "f29c6a8f0b10f793")]:
            data = json.loads(Path(os.environ[key]).read_bytes())
            self.assertTrue(data["sha256"].startswith(sha))
            self.assertEqual([len(data[k]) for k in ("tracks", "pads", "vias", "filled")],
                             [n, 1097, 441, 35])
            self.assertEqual(data["ratsnest"], 0)
            self.assertEqual(data.get("layer_count"), 6)
            for p in data["pads"]:
                if p["net"]:
                    self.assertEqual(set(p["layers"]), {int(k) for k,v in p["copper"].items() if v})
            self.assertEqual(len(data["netnames"]), 170)

    def test_usb_shield_slots_are_included(self):
        data = json.loads(Path(os.environ["PORT_SNAPSHOT"]).read_bytes())
        shield = [p for p in data["pads"] if p["ref"] == "J3" and p["pin"] == "S1"]
        self.assertEqual(len(shield), 4)
        self.assertEqual(sum(bool(p["hole"]) for p in shield), 4)
