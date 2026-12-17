from importlib.util import find_spec
import unittest

from ice44 import correct


@unittest.skipUnless(find_spec("shapely"), "optional study extra")
class Terminals(unittest.TestCase):
    def test_transition_ends_need_the_same_pad_keepout(self):
        path = [([(0, 0), (1, 0)], 0.12), ([(1, 0), (2, 0)], 0.15)]
        self.assertAlmostEqual(correct.gap(path, (1.5, 0.5), 0.30), 0.125)
        self.assertAlmostEqual(correct.gap(path, (0.25, 0.42), 0.30), 0.060)
        self.assertLess(correct.gap(path, (1.25, 0.32), 0.30), 0)

    def test_plated_and_obround_pins_are_real_obstacles(self):
        group = [(4, 10, 10, 20, 0, 0, 0, 12, 22, 36)] * 44
        records = [("P3", 30, 1, group, 2, 2), ("V7", 99, 1, group, 3, 3)]
        ids = correct.drilled_pins(records, 5)
        self.assertEqual(ids, {"P3": ((2, 2), 0.000254 * 18)})

    def test_identical_total_cannot_hide_an_unrequested_change(self):
        before = {"Aa": [1], "Ab": [2], "Ba": [3]}
        with self.assertRaises(ValueError):
            correct.only(before, dict(before, Aa=[2], Ba=[1]), {"Aa", "Ab"})
        correct.only(before, dict(before, Aa=[2], Ab=[1]), {"Aa", "Ab"})

    def test_wrong_chord_and_circular_obstacles(self):
        a = [[[[0.0, 0.0], [1.0, 0.0]], 0.14986]]
        self.assertAlmostEqual(correct.worst({"n": a}, {"P": ((0.4, 0.3), 0.1)})["mm"], 0.12507)
