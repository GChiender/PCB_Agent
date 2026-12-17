from importlib.util import find_spec
import unittest
from ice44 import wcheck


@unittest.skipUnless(find_spec("shapely"), "GEOS required")
class Controls(unittest.TestCase):
    def test_coverage_identifies_newly_touched_window(self):
        import shapely as sh

        area = sh.Polygon(
            sh.box(0, 0, 12, 12).exterior, [sh.box(2, 2, 3, 3).exterior, sh.box(4, 2, 5, 3).exterior]
        )
        change = wcheck.openings(area, {"W1": (sh.box(2.5, 2, 3.8, 3), sh.box(2.4, 1.9, 4.1, 3.1))})
        self.assertEqual(change["W1"]["new"], [1])
        self.assertAlmostEqual(change["W1"]["extra_mm2"], 0.2)
        self.assertEqual(change["W1"]["prior"], [0])
        self.assertEqual(change["W1"]["lost"], [])
        with self.assertRaises(ValueError):
            wcheck.openings(area, {"W2": (sh.box(0, 0, 1, 1), sh.box(-0.1, 0, 1, 1))})

    def test_local_clearance_counts_only_other_nets(self):
        import shapely as sh

        rows = [("W1", sh.box(0, 0, 3, 3)), ("V2", sh.box(0, 0, 1, 1)), ("V3", sh.box(4, 0, 5, 1))]
        owners = {"W1": "1", "V2": "1", "V3": "2"}
        self.assertEqual(wcheck.gap(rows, owners, {"W1"}, 1.2), {"W1": (1.0, "V3")})
        with self.assertRaises(ValueError):
            wcheck.gap(rows, dict(owners, V2="2"), {"W1"}, 1.2)
        with self.assertRaises(ValueError):
            wcheck.gap(rows, owners, {"W4"}, 1.2)
