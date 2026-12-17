import unittest
from importlib.util import find_spec
from ice44 import margins


@unittest.skipUnless(find_spec("shapely"), "optional study extra")
class Convergence(unittest.TestCase):
    def test_gap_subtracts_both_radii(self):
        lines = [([(0.0, 1.0), (1.0, 1.0)], 0.1)]
        nearby = [([(0.0, 1.4), (1.0, 1.4)], 0.3)]
        gap, pt, _, _ = margins.closest(lines, nearby)
        self.assertAlmostEqual(gap, 0.2)
        self.assertAlmostEqual(pt[1], 1.15)

    def test_cover_exceptions_by_identity_and_value(self):
        x = ("11", "W1", "W2", "0.07589000", "below", "0")
        t = ("5", "P1418288", "W1625731", "0.0127101698", "below", "1")
        self.assertEqual(margins.difference([x, t], [x]), [x])
        for wrong in ([t, x], [("11", "W1", "W3", *x[3:])], [], [x, x]):
            with self.assertRaises(ValueError):
                margins.difference([x, t], wrong)
