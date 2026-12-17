import unittest
from ice44.planes import contour
from ice44.reference import UNIT


class Surface(unittest.TestCase):
    def test_complete_round_cutout_is_not_a_zero_angle_arc(self):
        row = [1, 333, 33, 3, 0, 0, 1200, 0, 1200, 0, 1, 0.0, 0.0, 1200.0]
        points = contour([row])
        self.assertEqual(points[0], points[-1])
        self.assertGreater(len(set(points)), 24)
        self.assertAlmostEqual(min(p[0] for p in points), -1200 * UNIT, places=3)
        with self.assertRaises(ValueError):
            contour([row[:8] + [0, 1200] + row[10:]])

    def test_skip_discontinuous_loop_even_if_closed(self):
        a = [1, 333, 33, 3, 0, 0, 0, 0, 20, 10, 0, 0.0, 0.0, 0.0]
        b = a[:6] + [20, 20, 0, 0] + a[10:]
        with self.assertRaises(ValueError):
            contour([a, b])


class WindowScreen(unittest.TestCase):
    @unittest.skipUnless(__import__("importlib").util.find_spec("shapely"), "optional solver")
    def test_correct_netlist_cannot_hide_void_under_new_run(self):
        import shapely as sh
        from ice44.reroute import Field

        f = Field([], [], {})
        f.planes = [sh.STRtree([sh.box(1.0, 0.04, 1.1, 0.13)])]
        p = [(0.0, 0.0), (2.0, 0.0)]
        n = [(0.0, -0.404), (2.0, -0.404)]
        self.assertFalse(f.free("lane", p, n))
        self.assertTrue(f.free("lane", n, [(0.0, -0.808), (2.0, -0.808)]))


class Export(unittest.TestCase):
    @unittest.skipUnless(__import__("importlib").util.find_spec("shapely"), "optional solver")
    def test_distinct_hole_not_added_to_solid_rim(self):
        import shapely as sh
        from ice44.redraw import plane

        mask = {"shell": sh.box(1.0, 2.0, 100.0, 140.0), "windows": [sh.box(25.0, 26.0, 30.0, 32.0)]}
        encoded = plane(1, mask)
        self.assertIn("s44_model=SG_PROJECTION", encoded)
        self.assertIn("26mm; 25mm", encoded)
        self.assertEqual(encoded.count("ta:contour"), 2)


class Exposure(unittest.TestCase):
    def test_window_identity_not_just_total(self):
        from ice44.planes import assert_overlap

        before = {("lane_P", 6, 17), ("lane_N", 6, 18)}
        self.assertIsNone(assert_overlap(before, before, set()))
        for after, mids in [
            ({("lane_P", 6, 18), ("lane_N", 6, 17)}, set()),
            (before, {("lane_P", 6, 17)}),
            (set(), set()),
        ]:
            with self.assertRaises(ValueError):
                assert_overlap(before, after, mids)


class Copper(unittest.TestCase):
    @unittest.skipUnless(__import__("importlib").util.find_spec("shapely"), "optional solver")
    def test_same_layer_supply_is_not_an_adjacent_plane(self):
        from ice44.reroute import Field
        import shapely as sh

        f = Field([], [], {})
        f.copper = sh.STRtree([sh.box(0.5, 0.14, 1.5, 0.20)])
        p = [(0.0, 0.0), (2.0, 0.0)]
        n = [(0.0, -0.404), (2.0, -0.404)]
        self.assertFalse(f.free("lane", p, n))
        self.assertTrue(f.free("lane", n, [(0.0, -0.808), (2.0, -0.808)]))
