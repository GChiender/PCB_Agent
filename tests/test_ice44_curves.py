import unittest
from math import sqrt, dist

from ice44 import curves as c


def arc(a=(1, 0), b=(0, 1), t=-1, center=(0, 0), radius=1):
    return c.Curve(a, b, t, center, radius)


class TrueArcs(unittest.TestCase):
    def check(self, a, b, want):
        for x, y in ((a, b), (b, a)):
            with self.subTest(x=x, y=y):
                d, p, q = c.closest(x, y)
                self.assertAlmostEqual(d, want, places=8)
                self.assertAlmostEqual(d, dist(p, q), places=8)
                self.assertTrue(x.on(p) and y.on(q))

    def test_quarter_and_complement(self):
        a = arc()
        self.assertTrue(a.on((sqrt(0.5), sqrt(0.5))))
        self.assertFalse(a.on((0.5, 0.5)))
        self.assertFalse(a.on((-1, 0)))
        self.assertTrue(arc(t=1).on((-1, 0)))
        self.assertTrue(arc((0, 1), (1, 0), 1).on((1, 0)))
        self.assertTrue(arc(b=(1, 0)).on((-1, 0)))
        with self.assertRaises(ValueError):
            arc(radius=2)
        with self.assertRaises(ValueError):
            arc(t=2)

    def test_common_normal_and_intersections(self):
        self.check(arc(), c.Curve((0, 3), (3, 0)), 3 / sqrt(2) - 1)
        self.check(arc(), c.Curve((-0.5, 0.8), (1.5, 0.8)), 0)
        self.check(arc(), c.Curve((-0.5, -0.8), (-0.4, -0.8)), sqrt(1.4**2 + 0.8**2))
        self.check(arc(), c.Curve((2, 1), (2, 2)), sqrt(5) - 1)
        self.check(c.Curve((0, 0), (4, 4)), c.Curve((1, 3), (3, 1)), 0)
        self.check(c.Curve((0, 4), (2, 4)), c.Curve((0, 0), (4, 0)), 4)
        self.check(c.Curve((0, 0), (0, 0)), c.Curve((1, 0), (2, 0)), 1)

    def test_circle_circle_nontrivial_cases(self):
        self.check(arc(), arc((3, 4), (4, 3), -1, (4, 4)), sqrt(32) - 2)
        self.check(arc(), arc((1, 1), (1, 1), -1, (1, 0)), 0)
        self.check(arc(), arc((2, 0), (0, 2), -1, (0, 0), 2), 1)
        self.check(arc(), arc((2, 1), (2, 1), -1, (2, 0)), 0)
        self.check(arc(), arc((3, 4), (4, 3), 1, (4, 4)), 4)
        self.check(arc((0, 5), (0, 5), -1, (0, 0), 5), arc((1, 2), (1, 2), -1, (1, 1)), 4 - sqrt(2))
        self.check(arc((0, 1), (-1, 0)), arc((0, -1), (1, 0)), sqrt(2))

    def test_subtract_half_widths_in_raw_units(self):
        a = [0, 0, 0, 0, 31, 2, 0, 0, 10, 0, 0, 0, 0, 0]
        b = [0, 1, 0, 0, 47, 4, 3, 8, 14, 8, 0, 0, 0, 0]
        r = c.separation([a], [b])
        self.assertEqual(r[0], 5)
        self.assertEqual(r[1:3], (31, 47))
