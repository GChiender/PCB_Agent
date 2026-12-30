"""Physical copies survive together or the pin fails, even when components differ."""
import unittest
from portguard.copper import measure


def land(ref, x, y, pin="1"):
    ring = [[x-.15,y-.15],[x+.15,y-.15],[x+.15,y+.15],[x-.15,y+.15]]
    return dict(ref=ref, pin=pin, layers=[1], plated=False, hole=[], copper={"1":[ring]})


def trace(key, a, b):
    return dict(key=key, layer=1, w=.12, a=a, b=b)


class PhysicalCuts(unittest.TestCase):
    def test_partial_loss(self):
        parts = dict(pads=[land("U",0,0), land("A",1,0), land("A",2,0), land("B",0,1)],
                     tracks=[trace("t1",[0,0],[1,0]), trace("t2",[1,0],[2,0]),
                             trace("t3",[0,0],[0,1])], vias=[], filled=[])
        self.assertEqual(measure(parts, ["U.1"], ["A.1","B.1"])["isolation"]["t2"], ["B.1"])

    def test_separate_islands(self):
        parts = dict(pads=[land("U",0,0), land("A",1,0), land("B",3,0)],
                     tracks=[trace("t1",[0,0],[3,0])], vias=[], filled=[])
        self.assertEqual(measure(parts, ["U.1"], ["A.1","B.1"])["shared"],
                         [{"item":"t1","lost":["A","B"]}])

    def test_one_missing_without_a_pour(self):
        parts = dict(pads=[land("U",0,0), land("A",1,0), land("A",2,0), land("B",0,1)],
                     tracks=[trace("t1",[0,0],[1,0]), trace("t2",[0,0],[0,1])], vias=[],
                     filled=[dict(key="f1",layer=1,points=[[[.8,-.2],[2.2,-.2],[2.2,.2],[.8,.2]]])])
        result = measure(parts, ["U.1"], ["A.1","B.1"])
        self.assertTrue(result["reach"])
        self.assertEqual(result.get("bare",{}).get("reached"), {"U.1":["B.1"]})
        self.assertEqual(result["bare"]["pads"], {"A.1":2,"B.1":1})
        self.assertEqual(result["bare"]["partial"], {"U.1":["A.1"]})
        self.assertEqual(result["isolation"]["f1.1"], ["B.1"])

    def test_separate_roots_stay_separate(self):
        parts = dict(pads=[land("U",0,0),land("U",0,1,"2"),land("A",2,0),land("B",2,1)],
                     tracks=[trace("t1",[0,0],[2,0]),trace("t2",[0,1],[2,1])],vias=[],
                     filled=[dict(key="f1",layer=1,points=[[[-.2,-.2],[.2,-.2],[.2,1.2],[-.2,1.2]]])])
        result = measure(parts, ["U.1","U.2"], ["A.1","B.1"])
        self.assertEqual(result.get("bare",{}).get("reached"), {"U.1":["A.1"],"U.2":["B.1"]})
        self.assertEqual(result["bare"]["tracks"], {"U.1":["t1"],"U.2":["t2"]})
        self.assertEqual(result["bare"]["joined"], [])
