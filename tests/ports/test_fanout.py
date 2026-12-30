"""Public CLI regressions for the two off-centre GND spokes and nearby controls."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]


def run(*args, data=None):
    p=subprocess.run([sys.executable,"-B","-X","utf8","pcb","ports",*args],
                     input=json.dumps(data),capture_output=True,text=True,encoding="utf8",
                     cwd=ROOT,timeout=75)
    if p.stderr or not p.stdout:
        raise AssertionError((p.returncode,p.stderr[:360]))
    return p.returncode,json.loads(p.stdout)


def fixture(**changes):
    return dict(dict(kind="fanout",pad=[157.45,101.650001],via=[157.7,101.900001],
                     points=[[157.45,101.650001],[157.55,101.650001],
                             [157.7,101.800001],[157.7,101.900001]],
                     context="open",copper_min=.089,copper_gap=.18,drill_min=.25,drill_gap=.28),**changes)


class DirectSpoke(unittest.TestCase):
    def check(self,d,want):
        code,r=run("lessons","--check",data=d)
        self.assertEqual(code,want,str(r)[:325])
        self.assertFalse(r["production"])
        return r

    def test_old_jogs_and_centered_control(self):
        record=fixture()
        old=self.check(record,3)
        self.assertIn("DIRECT_SPOKE",old["avoid"])
        m=old["measurement"]
        self.assertAlmostEqual(m["offset"],.070710678,places=8)
        self.assertAlmostEqual(m["length"],.412132034,places=8)
        self.assertAlmostEqual(m["direct"],.353553391,places=8)
        self.assertEqual(m["bends"],2)
        clean=self.check(fixture(points=[record["pad"],record["via"]]),0)
        self.assertIn("DIRECT_SPOKE",clean["keep"])
        self.assertEqual(clean["measurement"]["offset"],0)
        self.assertEqual(clean["measurement"]["bends"],0)

    def test_no_false_straightening_through_obstacles(self):
        for edit in [dict(context="unknown"),dict(context="length"),dict(context="keepout"),
                     dict(drill_gap=None),
                     dict(via=[157.71,101.900001])]:
            v=self.check(fixture(**edit),4)
            self.assertIn("DIRECT_SPOKE",v["unknown"])
        for edit in [dict(copper_gap=.088),dict(drill_gap=.249)]:
            v=self.check(fixture(**edit),3)
            self.assertIn("SPOKE_MARGIN",v["avoid"])
            self.assertIn("DIRECT_SPOKE",v["unknown"])
        self.check(fixture(points=[[157.45,101.650001]]),2)
        self.check(fixture(copper_gap=float("nan")),2)

    def test_centerline_vs_segmentation_and_reversal(self):
        p=fixture()["pad"]
        v=fixture()["via"]
        mid=[157.575,101.775001]
        self.check(fixture(points=[p,mid,v]),0)
        self.check(fixture(points=[p,mid,[157.56,101.760001],v]),3)
        self.check(fixture(points=[[157.46,101.660001],v]),3)
        self.check(fixture(points=[p,[157.69,101.890001]]),3)
        self.check(fixture(points=[p,[157.575,101.775002],v]),3)
        self.check(fixture(points=[p,p,v]),2)

    def test_visually_straight_is_not_a_waiver(self):
        r=fixture()
        screen=self.check(fixture(points=[r["pad"],r["via"]],drill_gap=.2067627901),3)
        self.assertIn("DIRECT_SPOKE",screen["keep"])
        self.assertIn("SPOKE_MARGIN",screen["avoid"])
        self.assertTrue(screen["measurement"]["centered"])

class Seventh(unittest.TestCase):
    def test_normal_replay_follows_saved_design(self):
        status,r=run("replay","--seventh","--net","GND")
        self.assertEqual(status,3,str(r)[:200])
        self.assertEqual(r["revision"],7)
        self.assertEqual(r["previous"]["board"],"2f5a82c17a49472d8c82e4bc13948334b90656c9f12bb006cfe61aeefe1f0f5c")
        self.assertNotEqual(r["current"]["board"],r["previous"]["board"])
        self.assertEqual(r["current"]["tracks"],3281)
        self.assertEqual(r["current"]["drills"],512)
        self.assertEqual(r["current"]["unconnected"],0)
        self.assertEqual(r["revision_runs"],340)
        self.assertEqual(r["revision_trials"],114)
        self.assertFalse(r["production"])
        self.assertEqual(r["manual"]["untouched"],3279)
        for pin in ("T11","T12","U11","U12"):
            for side in ("current","refilled"):
                leg=r["fanout"][side][pin]
                self.assertEqual(leg["measurement"]["offset"],0)
                self.assertEqual(leg["measurement"]["segments"],1)
                self.assertIn("DIRECT_SPOKE",leg["keep"])
                if pin.startswith("U"):
                    self.assertIn("SPOKE_MARGIN",leg["avoid"])
                else:
                    self.assertEqual(leg["decision"],"PASS")

    def test_default_drc_is_bound_to_updated_board(self):
        code,r=run("drc","--seventh")
        self.assertEqual(code,3,str(r)[:210])
        self.assertEqual(r.get("revision"),7)
        self.assertEqual(r["strict"]["unconnected"],0)
        self.assertEqual(r["physical"]["tracks"],3281)
        self.assertFalse(r["production"])

    def test_archived_drc_and_unknown_net(self):
        code,r=run("drc","--sixth")
        self.assertEqual(code,3,str(r)[:210])
        self.assertEqual(r["strict"]["errors"],501)
        code,r=run("replay","--net","NOT_A_REAL_NET")
        self.assertEqual(code,2)
        self.assertFalse(r["production"])


    def test_other_vias_are_not_implied_destinations(self):
        code,r=run("replay","--seventh","--net","GND")
        self.assertEqual(code,3)
        self.assertIn("nearby",r)
        self.assertEqual(r["nearby"]["groups"],15)
        self.assertEqual(r["nearby"]["changed"],[["v6","U11"],["v6","U12"]])
        self.assertEqual(r["nearby"]["all_four_direct"],11)
        self.assertIn("v8",r["nearby"]["other_topology"])
        self.assertNotIn("v6",r["nearby"]["other_topology"])
        self.assertEqual(r["drc"]["geometry"]["pairs"],699)
        self.assertEqual(len(r["drc"]["geometry"]["delta"]),2)
        self.assertEqual(r["previous"]["errors"],501)
        self.assertEqual(r["current"]["errors"],500)
        self.assertEqual(r["refilled"]["errors"],499)

    def test_downloaded_project_recheck_is_not_the_saved_report(self):
        code,r=run("drc","--seventh")
        self.assertEqual(code,3)
        self.assertEqual(r.get("downloaded"),dict(errors=501,warnings=3,unconnected=0))
        self.assertEqual(r["strict"]["errors"],500)
        self.assertEqual(r["refill"]["errors"],499)
        self.assertEqual(r["geometry"]["pairs"],699)
        self.assertFalse(r["production"])
