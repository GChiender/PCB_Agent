"""Do not trade copper integrity for a lower count."""

import unittest
from importlib.util import find_spec
from ice44 import pcie


@unittest.skipUnless(find_spec("shapely") and find_spec("numpy"), "offline geometry extras")
class PairedStudy(unittest.TestCase):
    def test_preserve_endpoints_width_boundaries_and_order(self):
        import numpy as np

        original = np.array([[1.0, 1.0], [1.5, 1.1], [2, 1.2], [3, 1.4], [4, 1.2], [5, 1.0]])
        width = np.array([0.08, 0.07, 0.07, 0.07, 0.08])
        moved = original.copy()
        record = pcie.delta(original, moved, width)
        self.assertEqual(record["movement_mm"], 0)
        for k in (0, 1, 4, 5):
            moved = original.copy()
            moved[k, 1] += 0.000001
            with self.assertRaises(ValueError):
                pcie.delta(original, moved, width)
        with self.assertRaises(ValueError):
            pcie.delta(original, original[::-1], width)
        with self.assertRaises(ValueError):
            pcie.delta(original, np.array([[1.0, 1.0]] * 6), width)

    def test_distance_is_segment_to_segment_not_vertex_to_vertex(self):
        import numpy as np

        a = np.array([[0.0, 0.0], [10.0, 0.0]])
        b = np.array([[5.0, 0.22], [6.0, 1.0]])
        self.assertAlmostEqual(pcie.gap((a, np.array([0.07])), (b, np.array([0.08]))), 0.07)
        b[0, 1] = -0.22
        self.assertLess(pcie.gap((a, np.array([0.07])), (b, np.array([0.08]))), 0)


class PinnedEdit(unittest.TestCase):
    def test_can_only_change_positions_of_designated_brd_chords(self):
        line = "ha:line.8 { x1=2mm; y1=1mm; x2=2mm; y2=2mm; thickness=0.14mm; ha:attributes { s44_net=AB; s44_source=BRD; } }"
        rec = dict(wire="AB", before=[[1, 2], [2, 2]], after=[[1, 2], [2, 2.001]], width=0.14, layer=5)
        updated = pcie.alter(line, rec, 5)
        self.assertIn("x2=2.001mm", updated)
        self.assertIn("s44_source=PCIE8", updated)
        for invalid in [
            dict(rec, wire="X"),
            dict(rec, width=0.141),
            dict(rec, layer=11),
            dict(rec, before=[[1, 2], [2, 3]]),
        ]:
            with self.assertRaises(ValueError):
                pcie.alter(line, invalid, 5)
        with self.assertRaises(ValueError):
            pcie.alter(line.replace("BRD", "GUIDED"), rec, 5)
