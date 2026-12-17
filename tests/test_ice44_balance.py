import unittest
from ice44 import balance


class Balanced(unittest.TestCase):
    def test_shift_keeps_directions_lengths_and_both_endpoints(self):
        p = [(0, 0), (10, 10), (20, 10), (23, 7), (40, 7), (42, 9)]
        q = balance.translate(p, 3)
        self.assertEqual(q, [(0, 0), (7, 7), (17, 7), (20, 4), (37, 4), (42, 9)])
        for d in (0, 10, -1, 12):
            with self.assertRaises(ValueError):
                balance.translate(p, d)
        for bad in (p[1:], p[:-1] + [(41, 9)], p[:3] + p[2:]):
            with self.assertRaises(ValueError):
                balance.translate(bad, 1)

    def test_discrete_minimax_respects_tie_and_competing_vias(self):
        self.assertEqual(balance.steps(125476, 170942, 254), 89)
        self.assertEqual(balance.steps(10, 52, 5), 4)
        self.assertEqual(balance.steps(10, 58, 5), 5)
        for values in [(122, 120, 2), (0, 2, 0), (121, 122, 50)]:
            with self.assertRaises(ValueError):
                balance.steps(*values)

    def test_reject_renamed_or_reattributed_line(self):
        text = "ha:line.132695 { x1=102.090728mm; y1=203.941172mm; x2=102.090728mm; y2=204.566266mm; thickness=0.1143mm; ha:attributes { s44_net=TH6_IPROC_G_MDC_7; s44_source=WIDTH9; } }"
        pair = [(203941172, 102090728), (204566266, 102090728)]
        q = [(x - 22606, y - 22606) for x, y in pair]
        self.assertIn("x2=102.068122mm", balance.move(text, pair, q, 28))
        for wrong in [
            text.replace("WIDTH9", "BRD"),
            text.replace("0.1143", "0.0762"),
            text.replace("MDC_7", "MDC_8"),
            text.replace("203.94", "203.95"),
        ]:
            with self.assertRaises(ValueError):
                balance.move(wrong, pair, q, 28)

    def test_layer_installation_needs_ordered_source(self):
        sample = [([(1.0, 2.0), (2.0, 3.0)], 0.1143), ([(2.0, 3.0), (3.0, 4.0)], 0.1143)]
        old = [[1000000, 2000000], [2000000, 3000000], [3000000, 4000000]]
        patch = dict(old_nm=old, new_nm=[old[0], [1990000, 2990000], old[2]])
        self.assertEqual(balance.sections(sample, patch)[1][0][0], (1.99, 2.99))
        with self.assertRaises(ValueError):
            balance.sections(sample[::-1], patch)
        with self.assertRaises(ValueError):
            balance.sections([sample[0]], patch)
