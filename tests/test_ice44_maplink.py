import unittest
from ice44 import maplink, pinmap


class Overlay(unittest.TestCase):
    def test_bind_pin_numbers_to_position_and_sheet(self):
        parts = pinmap.from_rows([(1, "U1", "BGA", "U1.A1", 1, "VCC"), (2, "", "FID", "?.1", 2, "")])
        manifest = pinmap.paginate(parts)
        coords = [(10, 1, "U1.A1", 131.1, 134.7, 0), (11, 2, "?.1", 10, 10, 1)]
        got = maplink.pins(parts, manifest, coords)
        self.assertEqual(got["U1.A1"], ["VCC", 131.1, 134.7, 1, 2, 1])
        self.assertEqual(got["ANONPART2.1"], ["ANON_2", 10, 10, 44, 2, 1])
        for bad in (coords[:-1], coords * 2, [coords[0], (11, 2, "?.2", 10, 10, 0)]):
            with self.assertRaises(ValueError):
                maplink.pins(parts, manifest, bad)

    def test_copper_paths_distinguish_power_and_recomputed_signals(self):
        text = """ha:Cu05_L05_SIG2 { lid=4; group=8;
ha:line.90 { x1=12mm; y1=13mm; x2=16mm; y2=14mm; thickness=0.0762mm; ha:attributes { s44_net=VCC; s44_source=BRD; } }
ha:line.92 { x1=4mm; y1=3mm; x2=6mm; y2=4mm; thickness=0.12mm; ha:attributes { s44_net=TSC00_TD0P; s44_source=GUIDED; } }
ha:polygon.91 { clearance=0; li:geometry { ta:contour { { 11mm; 11mm } } } ha:flags { } ha:attributes { s44_net=SG; s44_region=R123; } }
"""
        areas, lines, stats = maplink.copper(text.splitlines())
        self.assertEqual(areas[5], ["SG"])
        self.assertEqual(set(lines), {"VCC"})
        self.assertEqual(lines["VCC"], [[5, 0.0762, "M13 12 14 16"]])
        self.assertEqual(stats, {"BRD": 1, "GUIDED": 1, "areas": 1})
        for bad in [text.replace("VCC", "TSC00_TD0P"), text.replace("Cu05", "Cu50")]:
            with self.assertRaises(ValueError):
                maplink.copper(bad.splitlines())

    def test_identify_plated_contacts_instead_of_hiding_other_face(self):
        records = {"U1.P1": ["Y", 11.0, 12.0, 1, 2, 1], "ME1.1": ["SG", 10.0, 30.0, 44, 3, 1]}
        self.assertEqual(maplink.plated(records, [[[10.0, 30.0, 0.1, 0.1], []]]), 1)
        self.assertEqual(records["ME1.1"][-1], True)
        self.assertEqual(records["U1.P1"][-1], False)
        with self.assertRaises(ValueError):
            maplink.plated(records, [[[3, 4, 0.1, 0.1], []]])
