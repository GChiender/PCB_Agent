from importlib.util import find_spec
import unittest

from ice44 import separation as gap


@unittest.skipUnless(find_spec("shapely"), "optional study extra")
class Clearance(unittest.TestCase):
    def test_holes_in_pours_are_visible_and_coplanar_pairs_count_once(self):
        import shapely as sh

        area = sh.box(-20, -20, 20, 20).difference(sh.Point(0, 0).buffer(3, quad_segs=200))
        rows = [
            ("A1", area),
            ("V1", sh.box(-1, -1, 2.95, 0.1).intersection(sh.box(2.5, 0, 3, 0.1))),
            ("V2", sh.box(-2.98, 0, -2, 0.1)),
        ]
        got = gap.sweep(rows, {"A1": "1", "V1": "2", "V2": "1"}, 0.08)
        self.assertEqual(list(got), [("A1", "V1")])
        self.assertAlmostEqual(got["A1", "V1"], 0.04831, places=4)

    def test_crossing_copper_refuses_a_clearance_only_verdict(self):
        import shapely as sh

        with self.assertRaises(ValueError):
            gap.sweep(
                [("V1", sh.box(0, 0, 1, 1)), ("W1", sh.box(0.9, 0.9, 2, 2))],
                {"V1": "1", "W1": "2"},
                0.0762,
            )

    def test_step_over_chunks_and_exact_limit(self):
        import shapely as sh

        rows = [("W1", sh.box(0, 0, 1, 1)), ("P2", sh.box(1.0762, 0.5, 2, 1))]
        gap_mm = gap.sweep(rows, {"W1": "2", "P2": "1"}, 0.08)
        self.assertAlmostEqual(gap_mm["P2", "W1"], 0.0762)
        self.assertEqual(gap.band(0.0762), "limit")
        self.assertEqual(gap.band(0.076199), "below")
        self.assertEqual(gap.band(0.079), "margin")
