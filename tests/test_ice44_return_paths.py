import unittest
from ice44 import return_paths as rp


class ReturnPaths(unittest.TestCase):
    def test_same_layer_is_not_a_witness_for_same_region(self):
        a = {2: "A9", 4: "A17", 6: "A21"}
        self.assertEqual(rp.shared(5, a, a), ("A9", "A17", "A21"))
        for b in ({2: "A9", 4: "A17", 6: "A22"}, {2: "A9", 4: "A17"}, {4: "A17", 6: "A21"}):
            with self.assertRaises(ValueError):
                rp.shared(5, a, b)
        for bad in [2, 4, 13, 27]:
            with self.assertRaises(ValueError):
                rp.shared(bad, a, a)
        wrong = {2: "A9", 4: "A17", 6: "V1"}
        with self.assertRaises(ValueError):
            rp.shared(5, wrong, wrong)

    def test_coordinate_and_span_mixup_do_not_pass(self):
        a = (0, 0, 1, 26)
        b = (2300, 0, 1, 26)
        rp.registration(a, b, 0.5842)
        for z in [(2200, 0, 1, 26), (2300, 0, 1, 2), (2300, 0, 27, 44)]:
            with self.assertRaises(ValueError):
                rp.registration(a, z, 0.5842)

    def test_sidecar_needs_an_independent_digest(self):
        from pathlib import Path

        with self.assertRaises(ValueError):
            rp.masked(Path("absent"))
