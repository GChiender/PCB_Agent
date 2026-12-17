import importlib.util
import math
import unittest
from ice44 import trunk as t


class Spine(unittest.TestCase):
    def test_common_cut_only_on_parallel_equal_width_overlapping_runs(self):
        p = [([(0.0, 0.0), (10.0, 0.0)], 0.14986)]
        sec = [([(2.0, 0.404), (14.0, 0.404)], 0.14986)]
        cuts = t.candidates(p, sec)
        self.assertGreaterEqual(len(cuts), 2)
        for m in cuts:
            self.assertTrue(2 < m.p[0] < 10)
            self.assertAlmostEqual(m.p[0], m.n[0])
            self.assertEqual((m.i, m.j), (0, 0))
        for a, b, w in [
            ((2, 0.404), (14, 0.404), 0.11938),
            ((11, 0.404), (21, 0.404), 0.14986),
            ((10, 0.404), (0, 0.404), 0.14986),
            ((2, 0.404), (9, 0.60), 0.14986),
            ((2, 0.1), (10, 0.1), 0.14986),
        ]:
            self.assertFalse(t.candidates(p, [([a, b], w)]))

    def test_offset_spine_preserves_pitch_tangents_and_turn_skew(self):
        a = t.Cut(0, 1, (0, 0), (0, 0.404), (1, 0))
        b = t.Cut(2, 3, (8, 8), (7.596, 8), (0, 1))
        pos, neg = t.interpolate(a, b, (0.4, 0.4))
        self.assertEqual((pos[0], pos[-1], neg[0], neg[-1]), (a.p, b.p, a.n, b.n))
        self.assertGreater(len(pos), 12)
        for p, n in zip(pos, neg, strict=True):
            self.assertAlmostEqual(math.dist(p, n), 0.404, places=5)
        self.assertLess(abs(pos[1][1] / pos[1][0]), 0.04)
        self.assertAlmostEqual(t.stretch(pos) - t.stretch(neg), 0.404 * math.pi / 2, places=3)
        with self.assertRaises(ValueError):
            t.interpolate(a, t.Cut(2, 3, b.n, b.p, b.direction), (0.4, 0.4))


class Corridor(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("shapely"), "install the optional route solver")
    def test_candidate_sees_neighbours_vias_and_mechanics(self):
        from ice44.reroute import Field

        field = Field([((3.0, 3.0), 0.2)], [[(0.0, 1.0), (5.0, 1.0)]], {"x": [(0.0, 4.0), (5.0, 4.0)]})

        def line(y):
            return [(0.1, y), (4.9, y)]

        self.assertTrue(field.free("x", line(2.1), line(2.5)))
        self.assertFalse(field.free("x", line(2.6), line(3.0)))
        self.assertFalse(field.free("x", line(1.1), line(1.5)))
        self.assertFalse(field.free("y", line(3.6), line(4.0)))
        self.assertFalse(field.free("x", line(2.1), line(2.15)))

    def test_path_error_and_intra_pair_error_are_separate(self):
        from ice44.reroute import route_ok

        self.assertTrue(route_ok(0.11, 0.112))
        self.assertFalse(route_ok(0.3, 0.28))
        self.assertFalse(route_ok(1.1, 1.1))


class ArcRegression(unittest.TestCase):
    def test_short_backstep_before_arc_keeps_topology(self):
        from ice44.geometry import distance

        # A one-grid-unit jog. The straight line ends before the exact circle.
        net = {
            "lines": [
                [0, 1, 6, 4, 2, 470, 16000, -6750, 15487, -6415, 0, 0, 0, 0],
                [0, 1, 6, 4, 3, 590, 15487, -6415, 0, 0, 0, 0, 0, 0],
                [0, 1, 6, 4, 4, 590, 0, 0, 1, 0, 0, 0, 0, 0],
                [
                    0,
                    1,
                    6,
                    4,
                    5,
                    590,
                    1,
                    0,
                    -622,
                    -389,
                    -1,
                    -42.8751976897,
                    -623.112472595,
                    624.655254100458,
                ],
            ]
        }
        paths = t.ordered(net)
        p = paths[1][0]
        arc = paths[-1][0]
        self.assertGreater(min(distance(*p, a, b) for a, b in zip(arc, arc[1:])), 0)
        self.assertEqual(arc[0], paths[2][0][-1])
