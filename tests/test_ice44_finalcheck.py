import unittest
from ice44 import finalcheck


class Review(unittest.TestCase):
    def test_differences_must_be_exact_and_named(self):
        before = [("A1", "A2", 2), ("A1", "V1", 2), ("P4", "V1", 1)]
        after = [*before[1:], ("V1", "W1", 2)]
        dots = {"A1 A2": {"layer": 2}}
        added = [after[-1]]
        self.assertEqual(finalcheck.retained(before, after, dots, added), 2)
        for bad in (
            before,
            after[:-1],
            after[1:],
            after + [("V2", "W1", 2)],
            after + [after[-1]],
            after + [before[0]],
        ):
            with self.assertRaises(ValueError):
                finalcheck.retained(before, bad, dots, added)

    def test_no_new_close_pair_including_tighter_existing_pair(self):
        prior = {"1": [["X", "Y", 0.081], ["V", "W", 0.082]]}
        self.assertEqual(finalcheck.compare(prior, {1: [["X", "Y", 0.081]]}, {"W"}), 1)
        for invalid in ({1: [["X", "Y", 0.08]]}, {1: []}, {1: [["T", "Y", 0.09]]}):
            with self.assertRaises(ValueError):
                finalcheck.compare(prior, invalid, {"W"})
