import unittest
from importlib.util import find_spec
from ice44 import relief


@unittest.skipUnless(find_spec("shapely"), "optional geometry")
class ImpliedOpenings(unittest.TestCase):
    def setUp(self):
        import shapely as sh

        self.shape = sh.box(0, 0, 8, 8).difference(sh.box(3, 3, 5, 5))

    def test_same_net_and_existing_windows_unchanged(self):
        model = relief.Index([(2, 2, 3, "V2", 2, 1.0, 1.0), (4, 4, 7, "V7", 2, 4.0, 4.0)])
        parts, hits = model.refine(3, self.shape)
        self.assertEqual(hits, [])
        self.assertEqual(parts, [self.shape])

    def test_retain_islands_and_never_invent_connection(self):
        import shapely as sh

        model = relief.Index([(1, 1, 3, "V1", 2, 1.0, 1.0)])
        area = sh.box(0, 0.65, 2, 1.35)
        parts, hits = model.refine(11, area)
        self.assertEqual(hits, ["V1"])
        self.assertEqual(len(parts), 2)
        self.assertTrue(all(not part.contains(sh.Point(1, 1)) for part in parts))

    def test_require_positive_opening_and_never_repair_unknowns(self):
        for kind, w, h in [(2, 0, 0), (2, 1, 2), (12, 2, 1), (22, 3, 3)]:
            with self.subTest(kind=kind):
                with self.assertRaises(ValueError):
                    relief.Index([(1, 1, 3, "P1", kind, w, h)])

    def test_coupled_signal_must_not_cross_derived_cutout(self):
        import shapely as sh

        probes = relief.Field([(1, 1, 3, "V1", 2, 0.6, 0.6), (5, 5, 0, "P1", 12, 0.55, 1.0)])
        self.assertEqual(probes.intersects(sh.LineString([(0, 1.33), (2, 1.33)]), 0.075), ["V1"])
        self.assertEqual(probes.intersects(sh.LineString([(0, 1.39), (2, 1.39)]), 0.075), [])
        self.assertEqual(probes.intersects(sh.LineString([(4, 5.51), (6, 5.51)]), 0.075), ["P1"])
