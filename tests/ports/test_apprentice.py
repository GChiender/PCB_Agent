"""Public CLI checks for the post-freeze OrangeCrab study."""
import json
from pathlib import Path
import subprocess
import sys
import unittest


def run(*args, data=None):
    return subprocess.run([sys.executable, "-IB", "-X", "utf8",
                           str(Path(__file__).resolve().parents[2]/"portguard"/"cli.py"), *args],
                          input=json.dumps(data).encode() if data is not None else None,
                          capture_output=True)


class Apprenticeship(unittest.TestCase):
    def check(self, item, expected):
        cmd=run("lessons","--check",data=item)
        self.assertEqual(cmd.returncode,expected,(cmd.stdout[:460],cmd.stderr[:300]))
        result=json.loads(cmd.stdout)
        self.assertFalse(result["production"])
        return result

    def test_ground_is_not_a_ratsnest_count(self):
        x=dict(kind="x16_return", ball="G8", assigned="", contacts=[])
        out=self.check(x,3)
        self.assertIn("X16_RETURN",out["avoid"])
        self.assertEqual(out["measurement"]["pin"],"VSS")
        self.assertIn("X16_RETURN",self.check(dict(x,ball="P9",assigned="GND",contacts=["GND"]),0)["keep"])
        self.check(dict(x,assigned="GND",contacts=None),4)
        self.check(dict(x,assigned="GND"),3)
        self.check(dict(x,assigned="GND",contacts=["GND","P1.1V"]),3)
        self.check(dict(x,ball="J1"),2)

    def test_byte_and_endpoint(self):
        good=dict(kind="x16_lane",ball="F8",net="RAM_D3",reference=["F3","G3"],
                  length=15.350080842,partners=[15.395239316,15.350054692])
        ok=self.check(good,0)
        self.assertEqual(ok["measurement"]["reference"],["RAM_UDQS+","RAM_UDQS-"])
        self.assertFalse(ok["measurement"]["timing_verified"])
        self.assertIn("BYTE_ANCHOR",self.check(dict(good,reference=["C7","B7"],
                        partners=[15.850062627,15.850018995]),3)["avoid"])
        self.assertIn("BYTE_ANCHOR",self.check(dict(good,net="RAM_D5"),3)["avoid"])
        self.assertIn("KEEP_DELAY",self.check(dict(good,length=10.487616434),3)["avoid"])
        self.check(dict(good,partners=[15.35]),2)
        self.check(dict(good,partners=[True,15.35]),2)
        self.check(dict(good,ball="M7",net="RAM_A15"),2)
        self.check(dict(good,ball="T2",net="RAM_RESET#"),2)
        self.check(dict(good,ball="E7",net="RAM_LDM",length=15.845067033),4)
        clk=dict(good,ball="K9",net="RAM_CKE",reference=["J7","K7"],
                 length=15.020425151,partners=[16.120576055,16.92990894])
        self.assertAlmostEqual(self.check(clk,0)["measurement"]["maximum"],1.909483789)
        self.assertIn("KEEP_DELAY",self.check(dict(clk,length=12.386873960),3)["avoid"])

    def test_same_length_different_copper(self):
        # Two paths of identical length mirror the peak in the same layer.
        x=dict(kind="fold_window",layer=6,net="a",width_nm=121000,
               points_nm=[[0,0],[0,500000],[500000,500000],[500000,0],[1000000,0]],
               neighbors=[dict(points_nm=[[800000,701497],[1200000,701497]],net="b",width_nm=121000,layer=6)],
               minimum_nm=89000)
        y=dict(x,points_nm=[[0,0],[500000,0],[500000,500000],[1000000,500000],[1000000,0]])
        good=self.check(x,0)
        bad=self.check(y,3)
        self.assertIn("FOLD_NEIGHBOR",bad["avoid"])
        self.assertEqual(good["measurement"]["length_nm"],bad["measurement"]["length_nm"])
        self.assertEqual(bad["measurement"]["gap_nm"],80497)
        self.check(dict(x,neighbors=[]),4)
        self.check(dict(x,neighbors=[dict(x["neighbors"][0],layer=3)]),4)
        self.check(dict(x,neighbors=[dict(x["neighbors"][0],net="a")]),4)
        self.check(dict(x,neighbors=[dict(x["neighbors"][0],points_nm=[[0,0],[0,0]])]),2)
        self.check(dict(x,points_nm=[[0,0],[1000000,0],[0,0],[0,0]]),2)

    def test_readonly_study_is_not_a_blind_test_or_a_release(self):
        cmd=run("study","--net","RAM_D3")
        self.assertEqual(cmd.returncode,3,(cmd.stdout[:180],cmd.stderr[:300]))
        out=json.loads(cmd.stdout)
        self.assertFalse(out["production"] or out["blind"])
        self.assertEqual(out["nets"],170)
        self.assertEqual(out["routed"],153)
        self.assertEqual(out["chains"],1049)
        self.assertEqual(out["would_worsen"],350)
        self.assertEqual([m["strokes"] for m in out["rounds"]],[7280]*3)
        self.assertEqual([m["holes"] for m in out["rounds"]],[512]*3)
        self.assertEqual([m["drc"]["error"] for m in out["rounds"]],[506,507,510])
        self.assertEqual(out["ground"]["G8"]["check"],"BLOCK")
        self.assertEqual(out["focus"]["name"],"RAM_D3")
        self.assertEqual(out["focus"]["u4"]["lanes"],["RAM_UDQS+","RAM_UDQS-"])
        self.assertEqual(out["focus"]["by_hand"],180)
        self.assertEqual(out["trials"]["RAM_D3"]["reverse"]["spacing"],"BLOCK")
        self.assertEqual(out["trials"]["RAM_D3"]["reverse"]["length"],"PASS")
        self.assertEqual(out["trials"]["RAM_CKE"]["straight"]["length"],"BLOCK")
        self.assertIn("retain",out["path"])
        self.assertIn("block",out["path"])
        self.assertEqual(run("study","--net","RAM_D28").returncode,2)

    def test_exact_land_and_preservation(self):
        cmd=run("study","--net","GND")
        self.assertEqual(cmd.returncode,3,(cmd.stdout[:200],cmd.stderr[:200]))
        result=json.loads(cmd.stdout)
        spans=result["focus"]["operations"]
        def gap(i):
            hit=next(s for s in spans if i in map(abs,s["steps"]))
            return hit["base"]["copper"]
        self.assertAlmostEqual(gap(463)[1],.088237155,places=9)
        self.assertLess(gap(463)[0],0)
        self.assertGreater(gap(145)[0],0)
        self.assertAlmostEqual(gap(145)[1],.088901,places=9)
        mean=result["trials"]["RAM_D3"]["mean"]
        self.assertEqual((mean["spacing"],mean["length"],mean["fidelity"]),("PASS","PASS","BLOCK"))
        self.assertEqual(result["trials"]["RAM_D3"]["as_drawn"]["fidelity"],"PASS")
        case=dict(kind="x16_lane",ball="E7",net="RAM_LDM",reference=["F3","G3"],
                  length=15.845067033,partners=[15.395239316,15.350054692])
        self.assertNotIn("mask_crossed",self.check(case,4)["measurement"])
        self.assertEqual(self.check(case,4)["measurement"]["check_fpga_ball"],"G16")

    def test_worst_gap_does_not_cover_other_objects(self):
        # Synthetic screen with a new contact and a better category minimum.
        rows=[dict(kind="hole",object="holeA",net=46,limit=0.25,original=0.178564704,trial=0.4),
              dict(kind="hole",object="holeB",net=47,limit=0.25,original=0.3,trial=0.238033677)]
        q=dict(kind="object_delta",pairs=rows)
        result=self.check(q,3)
        self.assertIn("NEW_OBJECT",result["avoid"])
        self.assertEqual(result["measurement"]["new"],["hole/holeB"])
        self.assertEqual(result["measurement"]["removed"],["hole/holeA"])
        self.assertFalse(result["measurement"]["worst_decreased"])
        worse=[dict(rows[0],trial=0.16)]
        self.assertEqual(self.check(dict(q,pairs=worse),3)["measurement"]["deeper"],["hole/holeA"])
        self.check(dict(q,pairs=[dict(rows[0],trial=0.2)]),4)
        self.check(dict(q,pairs=[dict(rows[0],trial=.25)]),0)
        self.check(dict(q,pairs=rows*2),2)
        self.check(dict(q,pairs=[]),4)
        self.check(dict(q,pairs=[dict(rows[1],limit=0)]),2)
        self.check(dict(q,pairs=[dict(rows[0],kind="other")]),2)

    def test_object_screen_is_per_span(self):
        cmd=run("study","--net","P1.35V")
        self.assertEqual(cmd.returncode,3,(cmd.stdout[:200],cmd.stderr[:200]))
        out=json.loads(cmd.stdout)
        self.assertIn("compare_objects",out["path"])
        self.assertGreaterEqual(out["objects"]["changed"],out["would_worsen"])
        self.assertGreater(out["objects"]["missed_by_minimum"],0)
        x=next(r for r in out["focus"]["operations"] if 6319 in map(abs,r["steps"]) and r["chord"])
        self.assertFalse(x["worse"])
        self.assertTrue(x["comparison"]["residual"])
        self.assertTrue(any(v.startswith("hole/v200") for v in x["comparison"]["residual"]))
        self.assertEqual(out["objects"]["still_short_by_hole"],70)
