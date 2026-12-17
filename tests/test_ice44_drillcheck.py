import unittest
from ice44 import drillcheck as d


class DrilledPairs(unittest.TestCase):
    def test_span_split_is_reported_but_does_not_share_a_layer(self):
        a = d.Hole("a", "SG", 0, 0, 600, 1, 26)
        b = d.Hole("b", "V", 0, 0, 700, 27, 44)
        c = d.Hole("c", "V", 1, 0, 200, 26, 44)
        counts, details = d.screen([a, b, c])
        self.assertEqual(counts["through_projection"], 3)
        self.assertEqual(counts["shared_layer"], 2)
        self.assertEqual(counts["separate_span"], 1)
        self.assertEqual(counts["separate_span_same_net"], 0)
        self.assertEqual(len(details), 3)

    def test_slots_are_separate_and_round_tangency_is_not_overlap(self):
        a = d.Hole("a", "SG", 100, 100, 20, 1, 44)
        b = d.Hole("b", "SG", 120, 100, 20, 1, 44)
        c = d.Hole("c", "V", 100, 1000, 20, 1, 44, 899)
        counts, details = d.screen([a, c, b])
        self.assertEqual(counts["through_projection"], 0)
        self.assertEqual(counts["slot_projection"], 1)
        self.assertEqual(counts["shared_layer"], 1)
        self.assertEqual(len(details), 1)

    def test_duplicate_key_missing_span_rejected(self):
        a = d.Hole("a", "SG", 0, 0, 600, 1, 26)
        with self.assertRaises(ValueError):
            d.screen([a, a])
        with self.assertRaises(ValueError):
            d.screen([d.Hole("b", "V", 0, 0, 600, 26, 1)])
