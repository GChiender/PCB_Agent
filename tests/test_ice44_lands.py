import unittest
from importlib.util import find_spec
from pathlib import Path
from ice44 import lands


class Profiles(unittest.TestCase):
    def test_do_not_accept_incomplete_footprint_table(self):
        with self.assertRaises(ValueError):
            lands.confirm(Path("absent"))

    def test_mirror_locally_before_rotating(self):
        a = lands.local([(0.0, 0.0), (1.0, 2.0), (-1.0, 2.0)], (0.0, 0.0), 1, 90000)
        self.assertEqual(a, [(0.0, 0.0), (-2.0, -1.0), (-2.0, 1.0)])
        b = lands.local([(0.0, 0.0), (1.0, 2.0), (-1.0, 2.0)], (0.0, 0.0), 0, 90000)
        self.assertEqual(b, [(0.0, 0.0), (-2.0, 1.0), (-2.0, -1.0)])

    def test_round_obround_and_mechanical_slot_are_distinct(self):
        s = lands.slot(1, (3900, 7900), (5500, 9500), 0)
        self.assertEqual(s.count("ha:ps_line"), 4)
        self.assertIn("mech=1", s)
        self.assertIn("hdia=0mm", s)
        self.assertIn("thickness=0.9906mm", s)
        self.assertIn("x1=-0.508mm", s)
        with self.assertRaises(ValueError):
            lands.slot(1, (4000, 7600), (3000, 8000), 0)

    @unittest.skipUnless(find_spec("shapely"), "geometry")
    def test_contour_must_match_template_and_cannot_turn_into_a_box(self):
        p = [(-1, -1), (1, -1), (1, 1), (-0.25, 1), (-0.25, 0), (-1, 0), (-1, -1)]
        self.assertAlmostEqual(lands.checked(p, 2, 2).area, 3.25)
        with self.assertRaises(ValueError):
            lands.checked(p, 2, 3)
        with self.assertRaises(ValueError):
            lands.checked(p[:-1], 2, 2)
