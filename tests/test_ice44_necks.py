import importlib.util
import unittest
from ice44 import necks, continuity


@unittest.skipUnless(importlib.util.find_spec("shapely"), "study extra")
class Shrink(unittest.TestCase):
    def test_separating_neck_can_split_a_polygon_without_losing_either_edge(self):
        import shapely as sh

        m = continuity.Mesh({"1": "CLOCK"})
        m.add("P1", "1", 1, 1, sh.box(0.1, 0.1, 0.9, 0.9), "U1.A")
        m.add("P2", "1", 1, 1, sh.box(2.1, 0.1, 2.9, 0.9), "J1.B")
        body = sh.union_all([sh.box(0, 0, 1, 1), sh.box(1, 0.49, 2, 0.51), sh.box(2, 0, 3, 1)])
        m.add("A1", "1", 1, 1, body)
        m.solve()
        n, delta = necks.offset(m, 0.0127)
        self.assertEqual(len(m.bridges), 2)
        self.assertEqual(len(n.bridges), 2)
        self.assertEqual(n.nets()["1"]["pin_groups"], 2)
        self.assertEqual(delta["split"], {"A1": 2})
        self.assertEqual(necks.lost(m.bridges, n.bridges), [])
        self.assertEqual(m.nets()["1"]["pin_groups"], 1)

    def test_barely_touching_objects_are_distinct_from_redundant_contact(self):
        import shapely as sh

        m = continuity.Mesh({"2": "SUPPLY"})
        m.add("P1", "2", 1, 1, sh.box(0, 0, 1, 1), "J1.A")
        m.add("P2", "2", 1, 1, sh.box(0.98, 0, 2, 1), "J2.B")
        m.add("A1", "2", 1, 1, sh.box(0.7, 0.2, 1.3, 0.8))
        m.add("A2", "2", 1, 1, sh.box(0.4, 0.4, 0.41, 0.41))
        m.solve()
        n, delta = necks.offset(m, 0.0127)
        self.assertEqual(n.nets()["2"]["pin_groups"], 1)
        self.assertEqual(delta["vanished"], ["A2"])
        self.assertIn(("P1", "P2", 1), necks.lost(m.bridges, n.bridges))
        for d in [0, -1, 0.75]:
            with self.assertRaises(ValueError):
                necks.offset(m, d)
        with self.assertRaises(ValueError):
            necks.lost([], n.bridges)

    def test_via_connects_two_layers_but_missing_layer_is_never_inferred(self):
        import shapely as sh

        m = continuity.Mesh({"1": "SG"})
        for z in range(1, 4):
            m.add("P" + str(z), "1", z, z, sh.box(0, 0, 1, 1), "P" + str(z) + ".1")
        m.add("V1", "1", 1, 2, sh.Point(0.5, 0.5).buffer(0.2))
        n, _ = necks.offset(m, 0.0127)
        self.assertEqual(n.nets()["1"]["pin_groups"], 2)
        self.assertEqual(len(n.bridges), 2)

    def test_collapsed_terminal_still_requires_matching_copper_under_its_centre(self):
        import shapely as sh

        m = continuity.Mesh({"1": "SG"})
        m.add("P1", "1", 1, 1, sh.box(-0.0127, -0.0127, 0.0127, 0.0127), "U1.A")
        m.add("P2", "1", 1, 1, sh.box(0.99, 0, 1.01, 0.02), "U1.B")
        m.add("A1", "1", 1, 1, sh.box(-0.1, -0.1, 0.1, 0.1))
        with self.assertRaises(ValueError):
            necks.offset(m, 0.0127)
        n, delta = necks.offset(m, 0.0127, anchors={"P1", "P2"})
        self.assertEqual(n.nets()["1"]["pin_groups"], 2)
        self.assertEqual(delta["uncovered"], ["P2"])
        self.assertEqual(delta["covered"], {"P1": ["A1"]})
        with self.assertRaises(ValueError):
            necks.offset(m, 0.0127, anchors={"P1", "V404"})
