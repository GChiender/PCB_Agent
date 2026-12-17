from importlib.util import find_spec
import unittest
from ice44 import stitch, continuity


class Stitch(unittest.TestCase):
    def test_patch_changes_title_and_inserts_one_sg_line_at_top(self):
        source = [
            "ha:meta { title={S44-R6 | local practice changes | DO NOT FAB} }\n",
            "ha:Cu01_TOP { li:objects {\n",
            "ha:line.1 { other }\n",
            "ha:Cu02_GND {\n",
        ]
        extra = stitch.line((12.0, 34.0), (12.2, 34.1))
        data = list(stitch.apply(source, extra))
        self.assertEqual(data[2], extra)
        self.assertEqual(data[3:], source[2:])
        self.assertIn("S44-R7", data[0])
        self.assertIn("x1=34mm; y1=12mm;", extra)
        self.assertIn("s44_net=SG", extra)
        self.assertIn("thickness=0.1524mm", extra)
        for bad in (source[:1], data, source * 2, source + [extra]):
            with self.assertRaises(ValueError):
                list(stitch.apply(bad, extra))

    @unittest.skipUnless(find_spec("shapely"), "study extra")
    def test_reinforcement_must_join_exactly_the_proven_sites(self):
        import shapely as sh

        m = continuity.Mesh({"9": "SG", "4": "NEAR"})
        for k, x in [(stitch.PIN, 0), (stitch.VIA, 0.43)]:
            m.add(k, "9", 1, 1, sh.Point(x, 0).buffer(0.22), pin="U1.E99" if x == 0 else None)
        m.add("W2", "4", 1, 1, sh.box(0, 0.4, 0.4, 0.42))
        pos = stitch.attach(m, (0, 0), (0.43, 0))
        self.assertAlmostEqual(pos["added_length_mm"], 0.43)
        self.assertGreater(pos["nearest_foreign_mm"], 0.3)
        self.assertIn(stitch.KEY, m.members)
        with self.assertRaises(ValueError):
            stitch.attach(m, (0, 0), (0.43, 0))

    def test_narrow_overlap_criterion_does_not_equal_true_waist(self):
        x = stitch.circles(0.254, 0.1905, 0.428788413)
        self.assertAlmostEqual(x["overlap_mm"], 0.015711587)
        self.assertGreater(x["common_chord_mm"], 0.11)
        with self.assertRaises(ValueError):
            stitch.circles(0.254, 0.1905, 0.445)

    def test_replay_of_lost_edges_is_type_stable_but_not_silently_reordered(self):
        prior = [["P1", "V2", 1], ["P3", "P5", 44]]
        now = [("P1", "V2", 1), ("P3", "P5", 44)]
        self.assertTrue(stitch.same_edges(now, prior))
        self.assertFalse(stitch.same_edges(now, prior[::-1]))
        self.assertFalse(stitch.same_edges(now, [["P1", "V2", "1"], ["P3", "P5", 44]]))
