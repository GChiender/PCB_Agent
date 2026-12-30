"""Topology is computed from copper, including interior contacts, planes and layers."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from portguard.copper import measure


def pad(pin, x, y, layer=1):
    ref, num = pin.split(".")
    ring = [[x-.25,y-.25],[x+.25,y-.25],[x+.25,y+.25],[x-.25,y+.25]]
    return dict(uid=pin, ref=ref, pin=num, xy=[x,y], plated=False, layers=[layer],
                copper={str(layer): [ring]}, hole=[])


def track(tag, a, b, layer=1, width=.1):
    return dict(key=tag, a=a, b=b, layer=layer, w=width)


def path(tracks, zones=None, vias=None, third=None):
    return measure(dict(pads=[pad("U1.1",0,0),pad("J1.1",4,0),third or pad("J2.1",8,0)],
                        tracks=tracks, vias=vias or [], filled=zones or []),
                   ["U1.1"], ["J1.1","J2.1"])


class Copper(unittest.TestCase):
    def test_pass_through_middle_is_cut_even_if_track_unsplit(self):
        r = path([track("t1",[0,0],[8,0])])
        self.assertTrue(r["reach"])
        self.assertEqual(r["cuts"], [{"via":"J1","lost":["J2"]}])

    def test_thin_star(self):
        r = path([track("t1",[0,0],[4,0]),track("t2",[0,0],[4,4]),track("t3",[4,4],[8,0])])
        self.assertEqual([r["reach"], r["cuts"], r["shared"]], [True, [], []])

    def test_t_with_common_trunk(self):
        r = path([track("T",[0,0],[2,1]),track("A",[2,1],[4,0]),track("B",[2,1],[8,0])])
        self.assertEqual(r["shared"], [{"item":"T", "lost":["J1","J2"]}])
        self.assertFalse(r["cuts"])

    def test_cross_layer_projection_is_not_a_contact(self):
        q = path([track("a",[0,0],[4,0]),track("b",[4,0],[8,0],2)],third=pad("J2.1",8,0,2))
        self.assertFalse(q["reach"])
        self.assertFalse(q["cuts"])

    def test_via_links_layers_but_a_blind_via_stops(self):
        v = dict(key="v1",xy=[2,0],d=.4,drill=.15,layers=[1,2])
        t = [track("t1",[0,0],[4,0]),track("t2",[2,0],[8,0],2)]
        r = path(t, vias=[v], third=pad("J2.1",8,0,2))
        self.assertTrue(r["reach"])
        self.assertFalse(r["cuts"])
        t[1]["layer"] = 3
        self.assertFalse(path(t, vias=[v], third=pad("J2.1",8,0,3))["reach"])

    def test_real_plane_bypass_means_no_pad_dependency(self):
        z = dict(key="z",layer=1,points=[[[-1,-1],[9,-1],[9,1],[-1,1]]])
        q = path([track("a",[0,0],[4,0]),track("b",[4,0],[8,0])], zones=[z])
        self.assertTrue(q["reach"])
        self.assertEqual(q["cuts"], [])
        self.assertEqual(q["shared"], [])

    def test_separate_islands_of_same_zone_are_not_joined(self):
        z = dict(key="z",layer=1,points=[
            [[-1,-1],[5,-1],[5,1],[-1,1]],[[7,-1],[9,-1],[9,1],[7,1]]])
        self.assertFalse(path([], zones=[z])["reach"])

    def test_missing_root_is_not_a_verified_split(self):
        r = measure(dict(pads=[pad("J1.1",0,0)], tracks=[],vias=[],filled=[]),
                    ["U1.1"],["J1.1"])
        self.assertTrue(r["unknown"])
        self.assertFalse(r["complete"])

    def test_repeated_named_land_must_reach_every_physical_copy(self):
        p = pad("J1.1",4,0)
        other = dict(pad("J1.1",4,3), uid="other")
        z = measure(dict(pads=[pad("U1.1",0,0),p,other],tracks=[track("t",[0,0],[4,0])],
                         filled=[],vias=[]),["U1.1"],["J1.1"])
        self.assertFalse(z["reach"])
