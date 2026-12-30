"""New guidance must change the public decision, survive reloads and never waive DRC."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import shutil
from hashlib import sha256
import unittest

ROOT = Path(__file__).resolve().parents[2]


def cli(*args, data=None, root=ROOT):
    p = subprocess.run([sys.executable, "-B", "-X", "utf8", "pcb", "ports", *args],
                       cwd=root, input=json.dumps(data), capture_output=True, text=True,
                       encoding="utf8", timeout=60)
    return p.returncode, p.stdout, p.stderr


class Experience(unittest.TestCase):
    def test_star_width_uses_approved_limit(self):
        d = json.loads((ROOT/"portguard/example.json").read_bytes())
        d.update(role="supply", ref_max=.20, widths=[.185, .265])
        rc, out, err = cli("case", data=d)
        self.assertEqual((rc, err), (3, ""), out[:210])
        obj = json.loads(out)
        self.assertEqual(obj["decision"], "BLOCK")
        self.assertIn("BRANCH_WIDTH", obj["experience"]["avoid"])
        self.assertFalse(obj["production"])
        d["widths"] = [.185,.185]
        rc, out, err = cli("case", data=d)
        self.assertEqual((rc, err), (4, ""), out[:210])
        self.assertIn("BRANCH_WIDTH", json.loads(out)["experience"]["keep"])
        self.assertIn("POWER_CHECK", json.loads(out)["reasons"])

    def test_meanders_match_length_and_fit_the_corridor(self):
        d = dict(kind="meander", heights=[.73]*3, radii=[.136]*3,
                 width=.127, gap_min=.127, available=.862, extra=3.680,
                 extra_tolerance=.003, uniform_tolerance=.005)
        code, raw, err=cli("lessons","--check",data=d)
        self.assertEqual((code,err),(0,""),err)
        q=json.loads(raw)
        self.assertFalse(q["production"])
        self.assertIn("U_CHANNEL",q["keep"])
        self.assertAlmostEqual(q["measurement"]["gap"],.145)
        self.assertAlmostEqual(q["measurement"]["added"],3.680,delta=.003)
        for hs,expected,key in [([1.957],3,"U_CHANNEL"),([1.037]*2,3,"U_CHANNEL"),
                                ([.70,.73,.76],4,"U_REPEAT"),([.6]*3,3,"U_LENGTH")]:
            code, raw, err=cli("lessons","--check",data=dict(d,heights=hs,radii=[.136]*len(hs)))
            self.assertEqual((code,err),(expected,""),raw[:220])
            self.assertIn(key,json.loads(raw)["avoid"])
        code, raw, err=cli("lessons","--check",data=dict(d,radii=[.136]))
        self.assertEqual((code,err),(2,""))

    def test_missing_hole_geometry_cannot_claim_frozen_layout(self):
        old=dict(kind="design",moved_drills=0,changed_tracks=0,moved_parts=0,automatic=False,
                 copied=False,early_reference=False,weakened_rules=0,unassigned=0)
        code, raw, err=cli("lessons","--check",data=old)
        self.assertEqual((code,err),(2,""),raw[:180])

    def test_locked_geometry_and_manual_work(self):
        d=dict(kind="design", moved_drills=0, changed_tracks=0,
               moved_parts=0, changed_drill_sizes=0, changed_via_spans=0, changed_pads=0,
               automatic=False, copied=False, early_reference=False,
               weakened_rules=0, unassigned=0)
        for change,expect in [({},0), ({"automatic":True},3), ({"moved_drills":1},3),
                              ({"changed_drill_sizes":1},3), ({"changed_via_spans":1},3),
                              ({"changed_pads":1},3), ({"copied":True},3), ({"early_reference":True},3),
                              ({"weakened_rules":1},3), ({"changed_tracks":1},3)]:
            code, raw, err=cli("lessons","--check",data=dict(d,**change))
            self.assertEqual((code,err),(expect,""),raw[:240])
            self.assertFalse(json.loads(raw)["production"])

        for key in ("changed_drill_sizes","changed_via_spans","changed_pads"):
            self.assertEqual(cli("lessons","--check",data={k:v for k,v in d.items() if k!=key})[0],2)

    def test_disappeared_marker_and_stale_ui_are_not_a_fix(self):
        for context,key in [
            (dict(kind="closure",meets_limit=False,listed=False,refill_listed=False,
                  strict=True,missing_contacts=0),"MEASURE_FIRST"),
            (dict(kind="view",selected="v311",shown="v94",layer=1,displayed_layer=1,
                  ambiguous=False,qualified=True),"EXACT_OBJECT"),
            (dict(kind="view",selected="v311",shown="v311",layer=1,displayed_layer=5,
                  ambiguous=False,qualified=True),"LAYER_READOUT")]:
            code, raw, err=cli("lessons","--check",data=context)
            self.assertEqual((code,err),(3,""),raw[:240])
            self.assertIn(key,json.loads(raw)["avoid"])

    def test_approved_lessons_are_indexed_and_applied_to_real_boards(self):
        rc, raw, err = cli("lessons","--find","v311")
        self.assertEqual((rc,err),(0,""))
        self.assertIn("NO_BYPASS",[x["id"] for x in json.loads(raw)["entries"]])
        rc, raw, err = cli("replay","--sixth","--net","VBATT")
        self.assertEqual((rc,err),(3,""))
        data=json.loads(raw)
        self.assertTrue("experience" in data, "latest replay did not run the library")
        self.assertIn("BRANCH_WIDTH",data["experience"]["current"]["VBATT"]["keep"])
        self.assertIn("BRANCH_WIDTH",data["experience"]["current"]["PUSB_VBUS"]["avoid"])
        self.assertEqual(data["experience"]["annuli"]["counts"]["NO_BYPASS"]["rejected"],35)
        self.assertEqual(data["experience"]["annuli"]["counts"]["COPPER_MARGIN"]["rejected"],149)
        self.assertEqual(data["experience"]["closure"]["counts"]["MEASURE_FIRST"]["kept"],132)
        self.assertEqual(data["experience"]["closure"]["counts"]["MEASURE_FIRST"]["rejected"],379)
        self.assertEqual(data["decision"],"BLOCK")

    def test_lesson_survives_process_restart_and_preserves_history(self):
        with tempfile.TemporaryDirectory() as cache:
            root = Path(cache)
            for path in ("pcb","design.py"):
                shutil.copy2(ROOT/path, root/path)
            shutil.copytree(ROOT/"portguard", root/"portguard", ignore=shutil.ignore_patterns("__pycache__"))
            book=root/"portguard/experience.json"
            before=book.read_bytes()
            revision=sha256(before.replace(b"\r\n",b"\n")).hexdigest()
            sample=dict(kind="meander", heights=[.71,.73,.75], radii=[.136]*3,
                        width=.127, gap_min=.127, available=.862, extra=3.680,
                        extra_tolerance=.003, uniform_tolerance=.10)
            record=dict(id="DEMO_UNIFORM", group="meander", metric="height_span", maximum=.015,
                        on_excess="REVIEW", source="regression", keep="Same row, same height",
                        avoid="Unnecessary height variation", repair="Check and align the peaks",
                        good={"case":"Fixture with adjacent peaks","value":.010},
                        bad={"case":"Fixture with uneven peaks","value":.04})
            def write(row, version):
                return cli("lessons","--remember","--expect",version,root=root,data=row)
            def check(data):
                return cli("lessons","--check",root=root,data=data)
            self.assertEqual(check(sample)[0],0)
            code, raw, err=write(record,revision)
            self.assertEqual((code,err),(0,""),raw[:120])
            result=json.loads(raw)
            self.assertTrue(result["changed"])
            self.assertEqual(result.get("effect_on_bad"), {"before":"PASS","after":"REVIEW","changed":True})
            saved=book.read_bytes()
            rev=sha256(saved).hexdigest()
            self.assertEqual(result["revision"],rev)
            self.assertEqual(json.loads(before)["entries"],json.loads(saved)["entries"][:-1])
            code, raw, err=check(sample)
            self.assertEqual((code,err),(4,""),raw[:120])
            self.assertIn(record["id"],json.loads(raw)["avoid"])
            # Inputs inside limits stay approved for this screening only.
            self.assertEqual(check(dict(sample,heights=[.73]*3))[0],0)
            self.assertFalse(json.loads(write(record,revision)[1])["changed"])
            for entry,version in [
                (dict(record,id="STALE_COPY"),revision),
                (dict(record,maximum=.02),rev),
                (dict(record,id="LOST_GOOD",maximum=.005,good={"case":"zero","value":0}),rev),
                (dict(record,id="INVALID_EVENT",bad=record["good"]),rev),
                (dict(record,id="RELAX_EVENT",on_excess="PASS"),rev),
                (dict(record,id="UNKNOWN",metric="absent"),rev)
            ]:
                rc, raw, err=write(entry,version)
                self.assertEqual((rc,err),(2,""),raw[:180])
                self.assertEqual(json.loads(raw)["decision"],"INVALID")
                self.assertEqual(book.read_bytes(),saved)
            alt=dict(record,id="SECOND_PITCH",metric="pitch_excess",maximum=.001,
                     good={"case":"No drift","value":0},bad={"case":"Different pitch","value":.004})
            code, raw, err=write(alt,rev)
            self.assertEqual((code,err),(0,""),raw[:120])
            example=json.loads(raw)
            self.assertTrue(example["changed"])
            self.assertEqual(example.get("effect_on_bad"), {"before":"REVIEW","after":"REVIEW","changed":False})
            self.assertNotEqual(example["revision"],rev)
            tampered=json.loads(book.read_bytes())
            tampered["entries"].pop(0)
            book.write_text(json.dumps(tampered),encoding="utf8")
            self.assertEqual(check(sample)[0],2)

    def test_pitch_drift_even_when_height_gap_and_length_pass(self):
        d=dict(kind="meander", heights=[.730]*3, radii=[.1345,.136,.1375],
               width=.127, gap_min=.127, available=.862, extra=3.680,
               extra_tolerance=.003, uniform_tolerance=.008)
        code, raw, err=cli("lessons","--check",data=d)
        self.assertEqual((code,err),(4,""),raw[:210])
        r=json.loads(raw)
        self.assertAlmostEqual(r["measurement"]["pitch_span"],.012)
        self.assertIn("U_PITCH",r["avoid"])
        self.assertTrue({"U_REPEAT","U_LENGTH","U_GAP","U_CHANNEL"}.issubset(r["keep"]))
        code, raw, err=cli("lessons","--check",data=dict(d,radii=[.136]*3))
        self.assertEqual((code,err),(0,""))
        self.assertIn("U_PITCH",json.loads(raw)["keep"])

    def test_front_door_applies_evidence_to_individual_remedies(self):
        record=dict(kind="ring",key="v2",source="case",net=1,layers=6,fixed=True,
                    hole=.15, diameter=.28, ring_min=.1, copper_min=.089, drill_min=.25,
                    edge_min=.50, candidate=.35, copper=.11, drill_gap=.27, edge=.63,
                    extra_contacts=["t2"], exposed=[], keepout=False)
        code, raw, err=cli("drc","--evaluate",data=record)
        self.assertEqual((code,err),(3,""),raw[:220])
        r=json.loads(raw)
        self.assertIn("experience",r)
        self.assertIn("NO_BYPASS",r["experience"]["avoid"])
        self.assertEqual(r["action"],"HOLD")
        code, raw, err=cli("drc","--evaluate",data=dict(record,extra_contacts=[]))
        self.assertEqual((code,err),(4,""),raw[:210])
        r=json.loads(raw)
        self.assertIn("NO_BYPASS",r["experience"]["keep"])
        self.assertEqual(r["action"],"PROPOSE")
