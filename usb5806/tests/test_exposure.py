"""Independent fixtures for paired trace spacing and finite, parallel projection."""
import unittest, math
from usb5806.exposure import intervals, union_length

class Projection(unittest.TestCase):
    def test_same_line_direction_does_not_matter(self):
        edge=[(0.,0.),(10.,0.)]
        for other in [[(2.,.3),(6.,.3)],[(6.,.3),(2.,.3)]]:
            close,parallel=intervals(*edge,*other,.5)
            self.assertAlmostEqual(union_length(close),4.8)
            self.assertAlmostEqual(union_length(parallel),4.)
    def test_perpendicular_end_caps_and_clipping(self):
        close,parallel=intervals((0,0),(10,0),(0,.3),(0,2),.5)
        self.assertAlmostEqual(union_length(close),.4)
        self.assertFalse(parallel)
        close,parallel=intervals((0,0),(10,0),(2,1),(2,-1),.5)
        self.assertAlmostEqual(union_length(close),1.)
        self.assertFalse(parallel)
    def test_equal_to_limit_is_clear(self):
        self.assertEqual(intervals((0,0),(4,0),(0,.5),(4,.5),.5),([],[]))
    def test_union_deduplicates_neighbors(self):
        self.assertAlmostEqual(union_length([(2,5),(1,3),(4,5),(6,7),(1,3)]),5)
    def test_diagonal_section(self):
        close,par=intervals((0,0),(3,3),(0,.4),(3,3.4),.3)
        self.assertAlmostEqual(union_length(par),math.sqrt(18)-.2*math.sqrt(2))
        self.assertGreater(union_length(close),union_length(par))
    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            intervals((1,1),(1,1),(0,0),(0,1),.4)
