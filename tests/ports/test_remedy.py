"""Public decisions must be conservative on missing or contradictory evidence."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]

def invoke(*args, case=None):
    return subprocess.run([sys.executable, "-B", "-X", "utf8", "pcb", "ports", "drc", *args],
                          input=json.dumps(case), text=True, encoding="utf-8",
                          cwd=ROOT, capture_output=True, timeout=90)

def ring(**update):
    return dict({"kind":"ring", "key":"v2", "hole":0.15, "diameter":0.28,
                 "ring_min":0.10, "copper_min":0.089, "drill_min":0.25, "edge_min":0.50,
                 "candidate":0.35, "copper":0.102, "drill_gap":0.26,
                 "edge":1.21, "extra_contacts":[], "exposed":[], "layers":6,
                 "keepout":False, "net":1, "fixed":True, "source":"fixture"}, **update)

class Decisions(unittest.TestCase):
    def run_case(self, case, action, code):
        p = invoke("--evaluate", case=case)
        self.assertEqual((p.returncode, bool(p.stderr)), (code,False), p.stderr[:220])
        verdict = json.loads(p.stdout)
        self.assertIs(verdict["production"], False)
        self.assertEqual(verdict.get("action", verdict["decision"]),action)
        return verdict

    def test_permitted_outer_ring_only(self):
        result=self.run_case(ring(), "PROPOSE", 4)
        self.assertEqual(result["size"],0.35)
        self.assertEqual(result["path"], ["validate", "ring", "propose"])

    def test_neighboring_drill_prevents_new_violation(self):
        x=self.run_case(ring(drill_gap=0.2499),"HOLD",3)
        self.assertIn("OTHER_DRILL", x["reasons"])

    def test_incomplete_rejected(self):
        x=ring()
        del x["drill_gap"]
        self.run_case(x, "INVALID",2)

    def test_contact_and_mask(self):
        x=self.run_case(ring(extra_contacts=["t7"], exposed=["p9"]), "HOLD",3)
        self.assertEqual(x["reasons"],["NEW_CONTACT","MASK"])

    def test_bad_controls_do_not_allow_changes(self):
        for arg in [dict(copper=-0.01),dict(edge=0.499),dict(keepout=True),dict(fixed=False)]:
            with self.subTest(arg=arg):
                self.run_case(ring(**arg),"HOLD",3)

    def test_unexpected_rule_cannot_pass(self):
        for arg in [dict(ring_min=0.065),dict(hole=0.16),dict(layers=5),dict(candidate=0.36),dict(copper=float("nan"))]:
            with self.subTest(arg=arg):
                self.run_case(ring(**arg),"INVALID",2)

import hashlib
import os

@unittest.skipUnless(os.environ.get("PORT_R5"),"requires frozen Windows measurements")
class Measured(unittest.TestCase):
    def test_all_annuli_and_both_sides_of_clearance(self):
        path = Path(os.environ["PORT_R5"])
        result=invoke("--plan",str(path))
        self.assertEqual(result.returncode,3,result.stderr[:180])
        data=json.loads(result.stdout)
        self.assertEqual(len(data["candidates"]),441)
        self.assertEqual(data["source"],hashlib.sha256((path/"Check.kicad_pcb").read_bytes()).hexdigest())
        ids={item["uid"] for item in data["candidates"]}
        self.assertEqual(len(ids),441)
        approved=[r for r in data["candidates"] if r["verdict"]["action"]=="PROPOSE"]
        blocked=[r for r in data["candidates"] if r["verdict"]["action"]=="HOLD"]
        self.assertTrue(approved and blocked)
        self.assertTrue(any("OTHER_DRILL" in r["verdict"]["reasons"] for r in blocked))
        self.assertTrue(all(r["measured"]["drill_gap"]>=0.25 and
                            r["measured"]["copper"]>=0.089 for r in approved))
        self.assertEqual(data["envelope"]["decision"],"NOMINAL")
        self.assertEqual(data["envelope"]["half"],[1.35,1.05])
        self.assertFalse(data["production"])

    def test_exposed_copper_distinct_from_covered_pad(self):
        p=invoke("--plan",os.environ["PORT_R5"])
        self.assertEqual(p.returncode,3,p.stderr[:160])
        result=json.loads(p.stdout)
        sample={x["measured"]["key"]:x for x in result["candidates"]}
        self.assertEqual(sample["v29"]["verdict"]["action"],"PROPOSE")
        self.assertEqual(sample["v29"]["proof"]["new_openings"],[])
        self.assertIn("MASK",sample["v62"]["verdict"]["reasons"])
        self.assertIn("NEW_CONTACT",sample["v349"]["verdict"]["reasons"])
        self.assertEqual(result["checks"]["openings"],967)

    def test_usb_bypass_after_cut_is_rejected(self):
        p=invoke("--plan",os.environ["PORT_R5"])
        self.assertEqual(p.returncode,3,p.stderr[:160])
        rows={r["measured"]["key"]:r for r in json.loads(p.stdout)["candidates"]}
        usb=rows["v311"]
        self.assertEqual(usb["verdict"]["action"],"HOLD")
        self.assertEqual(usb["proof"]["single_cut"]["t2031"],["t2028"])
        self.assertIn("NEW_CONTACT",usb["verdict"]["reasons"])
        self.assertEqual(rows["v258"]["verdict"]["action"],"PROPOSE")
        self.assertEqual(rows["v258"]["proof"]["single_cut"],{})

    def test_project_without_inputs_fails_closed(self):
        p=invoke("--plan",str(ROOT/"tests"))
        self.assertEqual((p.returncode,bool(p.stderr)), (2,False))
        self.assertEqual(json.loads(p.stdout)["decision"],"INVALID")

class Envelope(unittest.TestCase):
    def test_unknown_assembly_does_not_shrink(self):
        case=dict(kind="court", part="UNKNOWN", body=[1.6,1.6],
                  half_lands=[1.1,0.70], clearance=0.25, complete=True)
        p=invoke("--evaluate",case=case)
        self.assertEqual(p.returncode,3,p.stdout[:160])
        data=json.loads(p.stdout)
        self.assertEqual(data["action"],"HOLD")
        self.assertFalse(data["production"])


class Closeout(unittest.TestCase):
    def test_board_summary_and_one_fixed_item(self):
        p=invoke("--item","F001")
        self.assertEqual((p.returncode,p.stderr),(3,""),p.stderr[:300])
        out=json.loads(p.stdout)
        self.assertFalse(out["production"])
        self.assertEqual(out["decision"],"BLOCK")
        self.assertEqual(out["strict"],{"errors":501,"warnings":3,"unconnected":0})
        self.assertEqual(out["initial"]["exact"],323)
        self.assertEqual(out["initial"]["resolved"],132)
        self.assertEqual(out["initial"]["held"],379)
        self.assertEqual(out["physical"]["rings_fixed"],245)
        self.assertEqual(out["physical"]["drill_pairs"],699)
        self.assertEqual(out["item"]["status"],"RESOLVED")
        self.assertEqual(out["item"]["id"],"F001")
        self.assertEqual(out["item"]["change"],"ANNULUS")
        self.assertAlmostEqual(out["item"]["facts"]["after"],.100)
        self.assertIn("withhold",out["path"])

    def test_same_layer_does_not_imply_identical(self):
        p=invoke("--sixth")
        self.assertEqual((p.returncode,p.stderr),(3,""),p.stdout[:260])
        report=json.loads(p.stdout)
        self.assertEqual(report["initial"]["origin"],{
            "EXACT":323, "SAME_PAIR":98, "OTHER_TRACK":83,
            "OTHER_NET":2, "OTHER_LAYER":5})
        self.assertEqual(report["initial"]["not_relisted"],8)
        self.assertEqual(report["refill"]["errors"],502)
        self.assertEqual(report["physical"]["unchanged_cuts"],3761)
        self.assertEqual(report["physical"]["rings_held"],196)

    def test_same_dangling_via_stays_blocked(self):
        p=invoke("--item","F509")
        self.assertEqual((p.returncode,p.stderr),(3,""))
        row=json.loads(p.stdout)["item"]
        self.assertEqual((row["status"],row["origin"]),("HOLD","EXACT"))
        self.assertEqual(row["facts"]["connected"],[1])
        self.assertEqual(row["facts"]["original_layers"],[1])
        self.assertTrue(row["refs"]["O"] and row["refs"]["S"])
        self.assertFalse(json.loads(p.stdout)["production"])

    def test_invalid_item_cannot_pick_the_last_row(self):
        for name in ("S000","F512","S-1","Z01","S999","S1 ","F001x"):
            p=invoke("--item",name)
            self.assertEqual((p.returncode,p.stderr),(2,""),name)
            self.assertEqual(json.loads(p.stdout)["decision"],"INVALID")

    def test_equal_pair_retains_both_directions(self):
        import os
        from portguard.defects import read_receipt, review
        source = os.getenv("PORT_RECEIPT")
        doc = (json.loads(Path(source).read_bytes()) if source else
               read_receipt(ROOT/"notes/Blind6/index.html"))
        row = review(doc, "F208")["summary"]["item"]
        facts = row["facts"]
        self.assertEqual(len(facts.get("witnesses", [])), 2)
        self.assertEqual({(q["d"],q["c"]) for q in facts["witnesses"]},
                         {("v296","v297"),("v297","v296")})
        self.assertEqual(facts["peer"]["layers"], [1,2,3,4,5,6])
        self.assertNotIn("layer", facts["peer"])
        self.assertEqual(row["status"], "HOLD")
