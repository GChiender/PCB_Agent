from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ice44 import continuity


@unittest.skipUnless(find_spec("shapely"), "study geometry")
class PhysicalGraph(unittest.TestCase):
    def setUp(self):
        import shapely as sh

        self.disk = sh.Point(2, 1).buffer(0.15)
        self.plane = sh.box(0, 0, 4, 4)
        self.window = self.plane.difference(sh.box(1.2, 0.5, 2.8, 2))
        self.graph = continuity.Mesh({"10": "SG", "11": "TSC"})

    def test_equal_labels_cannot_bridge_split_layer_spans(self):
        g = self.graph
        g.add("P1", "10", 1, 1, self.disk, "U1.1")
        g.add("V1", "10", 1, 26, self.disk)
        g.add("V2", "10", 27, 44, self.disk)
        g.add("P2", "10", 44, 44, self.disk, "U2.1")
        g.solve()
        self.assertEqual(g.nets()["10"]["pin_groups"], 2)
        self.assertEqual(len(g.bridges), 2)

    def test_same_coordinate_on_two_sides_requires_a_barrel(self):
        g = self.graph
        g.add("P5", "10", 1, 1, self.disk, "U1.1")
        g.add("V9", "10", 1, 44, self.disk)
        g.add("P8", "10", 44, 44, self.disk, "U2.1")
        g.solve()
        self.assertEqual(g.nets()["10"]["pin_groups"], 1)
        self.assertEqual({z for a, b, z in g.bridges}, {1, 44})

    def test_windows_prevent_false_contact_and_cross_net_is_not_a_bridge(self):
        g = self.graph
        g.add("P1", "10", 1, 1, self.disk, "U1.1")
        g.add("V1", "10", 1, 26, self.disk)
        g.add("A1", "10", 2, 2, self.window)
        g.add("A2", "11", 2, 2, self.plane)
        g.solve()
        self.assertEqual(len(g.conflicts), 2)
        self.assertEqual(len(g.bridges), 1)
        self.assertEqual(g.nets()["10"]["islands_without_pins"], 1)
        self.assertEqual(g.nets()["11"]["pin_groups"], 0)

    def test_wrong_span_empty_polygon_and_repeated_objects_refused(self):
        g = self.graph
        g.add("V1", "10", 1, 26, self.disk)
        for name, n, a, b, geom in [
            ("V1", "10", 1, 26, self.disk),
            ("V2", "10", 26, 1, self.disk),
            ("A3", "11", 1, 2, self.plane),
            ("W4", "10", 1, 1, self.disk.difference(self.disk)),
        ]:
            with self.assertRaises(ValueError):
                g.add(name, n, a, b, geom)

    def test_split_trace_cannot_gain_continuity_from_chain_id(self):
        with self.assertRaises(ValueError):
            continuity.paths([([[0.0, 0.0], [1.0, 1.0]], 0.2), ([[1.0, 1.1], [2.0, 3.0]], 0.2)])

    def test_disallow_unverified_rebuild(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            with self.assertRaises(ValueError):
                continuity.build(root, root, root / "graph")
            self.assertFalse((root / "graph").exists())
