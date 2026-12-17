from importlib.util import find_spec
import unittest
from ice44 import islands


@unittest.skipUnless(find_spec("shapely"), "GEOS required")
class Islands(unittest.TestCase):
    def test_only_no_area_no_other_contact(self):
        from shapely import box

        geo = {
            "A1": box(-1, -1, 0, 0),
            "A2": box(0, 0, 0.2, 0.2),
            "A3": box(0.2, 0.2, 0.5, 0.5),
            "A4": box(0.1, 0.3, 0.6, 0.6),
        }
        edges = [("A1", "A2", 8), ("A2", "A3", 8), ("A1", "V1", 8), ("A3", "A4", 8)]
        points, removed = islands.dry(geo, edges)
        self.assertEqual(len(points), 2)
        self.assertEqual(set(removed), {"A2"})
        self.assertEqual(points["A1 A2"]["touch"], [[0.0, 0.0]])
        _, pinned = islands.dry(geo, edges + [("A2", "P1", 8)])
        self.assertEqual(pinned, {})
        with self.assertRaises(ValueError):
            islands.dry(geo, [("A1", "A4", 8)])

    def test_line_boundary_contact_does_not_prove_an_isolated_dot(self):
        from shapely import box

        with self.assertRaises(ValueError):
            islands.dry({"A1": box(1, 1, 2, 2), "A2": box(2, 1, 3, 2)}, [("A1", "A2", 2)])

    def test_explicit_connection_overlays_only_existing_copper(self):
        from shapely import box

        a, b = box(0, 0, 1, 1), box(0, 0, 2, 1)
        shape, proof = islands.contained(a, b, ((0.5, 0.5), (1.5, 0.5)), 0.4)
        self.assertTrue(b.covers(shape))
        self.assertEqual(proof["new_mm2"], 0.0)
        self.assertEqual(proof["contact_mm2"], 1.0)
        for end in [(3, 0.5), (0.5, 0.5), (1.9, 0.5)]:
            with self.assertRaises(ValueError):
                islands.contained(a, b, ((0.5, 0.5), end), 0.4)

    def test_diagnostic_navigation_requires_same_layers_and_members(self):
        q = {
            "objects": {"1": {"key": "A1"}, "2": {"key": "A2"}},
            "findings": [{"kind": "broken net", "at": None, "layer": 2, "sides": [[2], [1]]}],
        }
        tips = {"A1 A2": {"layer": 2, "touch": [[32, 88], [33, 89]]}}
        with self.assertRaises(ValueError):
            islands.focus(q, {"A1 A2": dict(tips["A1 A2"], layer=4)})
        self.assertEqual(islands.focus(q, tips), 1)
        self.assertEqual(q["findings"][0]["at"], [32, 88])
        q["objects"] = {int(k): v for k, v in q["objects"].items()}
        q["findings"][0]["at"] = None
        self.assertEqual(islands.focus(q, tips), 1)
