import unittest
from ice44 import sweep, drillcheck

try:
    import shapely as sh
except ImportError:
    sh = None


class SweptProfile(unittest.TestCase):
    def test_larger_recess_is_only_a_projection(self):
        via = drillcheck.Hole("V1", "11", 0, 0, 600, 1, 26)
        rear = drillcheck.Hole("V2", "12", 760, 0, 600, 27, 44)
        old = drillcheck.screen([via, rear])[1]
        rows, stats = sweep.envelope([via, rear], {"V1": {"direction": [26, 6, 5], "tsc": True}}, old)
        self.assertEqual(stats["additional"], 1)
        self.assertEqual(stats["new_tsc"], 1)
        self.assertFalse(rows[0]["shared_layer"])
        self.assertEqual(via.diameter, 600)
        with self.assertRaises(ValueError):
            sweep.envelope(
                [via, drillcheck.Hole("V2", "12", 760, 0, 600, 26, 44)],
                {"V1": {"direction": [26, 6, 5], "tsc": True}},
                [],
            )

    def test_chart_direction_limits_the_layers_even_at_an_endpoint(self):
        marks = {
            "V1": dict(direction=[26, 6, 5], span=[1, 26]),
            "V2": dict(direction=[1, 4, 5], span=[1, 44]),
        }
        holes = [
            drillcheck.Hole("V1", "11", 500, 0, 600, 1, 26),
            drillcheck.Hole("V2", "12", 0, 0, 700, 1, 44),
        ]
        plan = sweep.recesses(holes, marks)
        self.assertEqual(set(plan), set(range(1, 27)) - {5})
        self.assertEqual(sum(map(len, plan.values())), 25)
        self.assertEqual(plan[6][0][0], "V1")
        self.assertAlmostEqual(plan[6][0][-1], 0.1524)
        self.assertAlmostEqual(plan[4][0][-1], 0.1651)
        with self.assertRaises(ValueError):
            sweep.recesses(holes[:1], marks)

    @unittest.skipUnless(sh, "requires study GEOS")
    def test_nearest_copper_on_the_correct_layer_excludes_own_land(self):
        rows = [
            ("V1", sh.Point(0, 0).buffer(0.2)),
            ("A2", sh.Point(0, 0).buffer(4, 64).difference(sh.Point(0, 0).buffer(0.21, 128))),
            ("W3", sh.box(0.215, -0.25, 0.26, 0.25)),
        ]
        x = sweep.clearance(rows, [("V1", 0, 0, 0.15)])
        gap, other = x["V1"]
        self.assertEqual(other, "A2")
        self.assertAlmostEqual(gap, 0.06, 4)
        near = sweep.clearance(rows, [("V1", 0, 0, 0.22)])["V1"]
        self.assertLess(near[0], 0)
        with self.assertRaises(ValueError):
            sweep.clearance(rows, [("V9", 0, 0, 0.22)])

    @unittest.skipUnless(sh, "requires study GEOS")
    def test_ray_starts_at_tool_edge_and_ends_on_neighbour(self):
        marks = {}
        rows = [("V1", sh.Point(0, 0).buffer(0.2)), ("W3", sh.box(0.215, -0.25, 0.26, 0.25))]
        gap, part = sweep.clearance(rows, [("V1", 0, 0, 0.15)], marks)["V1"]
        self.assertEqual(part, "W3")
        self.assertEqual(marks["V1"], [[0.15, 0], [0.215, 0]])
        self.assertAlmostEqual(gap, 0.065)
