import unittest
from importlib.util import find_spec

from ice44 import pcicheck


class Derived(unittest.TestCase):
    @unittest.skipUnless(find_spec("shapely"), "geometry extras")
    def test_missing_region_is_reported_even_if_it_was_avoided_before(self):
        import shapely as sh

        old = sh.box(0, 0, 3, 1)
        new = sh.box(0, 0, 3, 1.1)
        sheet = sh.box(-1, -1, 4, 3) - sh.box(2, 1, 2.2, 2)
        self.assertAlmostEqual(pcicheck.project(old, new, [sheet])["newly_outside_mm2"], 0.02)
        self.assertEqual(pcicheck.project(old, old, [sheet])["newly_outside_mm2"], 0)
        with self.assertRaises(ValueError):
            pcicheck.project(old, new, [])

    def test_unchanged_bridge_totals_are_insufficient(self):
        old = [("A1", "V2", 2), ("P1", "W3", 1)]
        self.assertEqual(pcicheck.preserved(old, old), 2)
        for bad in [old[:-1], old + [old[1]], [old[0], ("P1", "W4", 1)]]:
            with self.assertRaises(ValueError):
                pcicheck.preserved(old, bad)

    def test_census_checks_all_gaps_and_separately_tracks_touched_wires(self):
        unrelated = ["W10", "W11", 0.081]
        selected = ["W1", "W2", 0.0804]
        pairs = {("W1", "W2"): 5}
        self.assertEqual(pcicheck.screen({5: [selected, unrelated]}, pairs), [0.0804])
        for bad in [
            {5: [unrelated]},
            {9: [selected]},
            {5: [selected, ["W1", "A3", 0.0804]]},
            {5: [selected, ["W3", "V1", 0.075]]},
        ]:
            with self.assertRaises(ValueError):
                pcicheck.screen(bad, pairs)
