"""Numerical conventions for counters on artificial coordinates."""
from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parent/'tools'))
from portguard.trace_measure import span,overlap,centres

class Ruler(unittest.TestCase):
    def test_clock_stops_at_receiver(self):
        rows=[(1,110,0,0,3000000,0),(6,110,3000000,0,3000000,5000000),(1,100,3000000,0,3000000,2000000)]
        # The clock load is on the front, its tail on the back.
        self.assertEqual(span(rows,[(3000000,0)],(0,0),(3000000,2000000))['mm'],5.)
    def test_refuse_broken_net(self):
        self.assertEqual(span([(1,1,0,0,9,0)],[],(0,0),(9,1))['mm'],None)
    def test_cross_layer_without_a_drill(self):
        self.assertIsNone(span([(1,1,0,0,5,0),(6,1,5,0,10,0),(1,1,10,0,15,0)],[(10,0)],(0,0),(15,0))['mm'])
    def test_along_vias(self):
        q=span([(1,1,0,0,5,0),(6,1,5,0,10,0),(1,1,10,0,15,0)],[(5,0),(10,0)],(0,0),(15,0))
        self.assertEqual((q['mm'],q['vias']),(0.000015,2))
    def test_no_optimum_is_guessed(self):
        loop=[(1,1,0,0,1,0),(1,1,1,0,2,0),(1,1,2,0,0,2),(1,1,0,2,0,0)]
        self.assertIsNone(span(loop,[],(0,0),(1,0))['mm'])
    def test_partial_overlap(self):
        a=[(1,110,0,0,5000000,0)];b=[(1,110,4000000,0,1000000,0),(1,80,6000000,0,4000000,0)]
        self.assertEqual(overlap(a,b),[4.,3.])
    def test_reverse_and_split_is_equivalent(self):
        a=[(3,120,0,0,3000000,4000000)]
        b=[(3,120,1500000,2000000,0,0),(3,120,1500000,2000000,3000000,4000000)]
        self.assertEqual(overlap(a,b),[5.,5.])
    def test_layer_and_offset(self):
        x=[(3,100,0,0,8000000,0)]
        self.assertEqual(overlap(x,[(3,100,0,1,8000000,1),(6,100,0,0,8000000,0)]),[0.,0.])
    def test_primary_width(self):
        x=[(1,80000,0,0,100,0),(1,130000,100,0,900,0),(1,80000,900,0,1000,0)]
        self.assertEqual(centres(x)['primary'],130000)
    def test_unassigned_width(self):
        self.assertIsNone(centres([])['primary'])
    def test_interior_join(self):
        x=[(1,121000,0,0,4000000,0),(1,90000,2000000,0,2000000,1000000)]
        self.assertEqual(span(x,[],(0,0),(2000000,1000000))['mm'],3.)
    def test_overlap_parallel_duplicate_projected_once(self):
        x=[(1,121000,0,0,3000000,0),(1,89000,2000000,0,3000000,0),(1,89000,3000000,0,4000000,0)]
        a=span(x,[],(0,0),(4000000,0))
        self.assertEqual(a['mm'],4.)
        self.assertEqual(a['tail'],1.)
    def test_one_nm_same_barrel(self):
        x=[(1,100000,0,0,1000000,0),(6,100000,1000001,0,2000000,0),(1,100000,2000000,0,3000000,0)]
        self.assertEqual(span(x,[(1000001,0),(2000000,0)],(0,0),(3000000,0),grid=1)['mm'],2.999999)
        self.assertIsNone(span(x,[(1000001,0),(2000000,0)],(0,0),(3000000,0))['mm'])
    def test_offset_inside_landing(self):
        x=[(1,100000,50000,0,2000000,0)]
        self.assertIsNone(span(x,[],(0,0),(2000000,0))['mm'])
        self.assertEqual(span(x,[],(0,0),(2000000,0),radii=(75000,75000))['mm'],1.95)
        self.assertIsNone(span(x,[],(0,0),(2000000,0),radii=(35000,75000))['mm'])
