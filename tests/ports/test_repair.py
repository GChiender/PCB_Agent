"""Public entry-point checks for the fixed-track DRC investigation."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


def command(code, *args, payload=None):
    out = subprocess.run(
        [sys.executable, "-IB", "-X", "utf8", str(ROOT / "portguard" / "cli.py"), *args],
        cwd=ROOT, capture_output=True, timeout=100,
        input=None if payload is None else json.dumps(payload).encode(),
    )
    if out.returncode != code or out.stderr:
        raise AssertionError((out.returncode, out.stdout[:190], out.stderr[:120]))
    result = json.loads(out.stdout)
    if result["production"] is not False:
        raise AssertionError("no verification authorizes fabrication")
    return result


def test_rule(status, event):
    return command(status, "lessons", "--check", payload=event)


class RepairExamples(unittest.TestCase):
    def test_actual_edge_role(self):
        window = dict(kind="edge_role", role="castellated", intent=True, bore=1.0,
                      edge_distance=.13, exposed=True, outer=True, paste=False)
        self.assertIn("EDGE_INTENT", test_rule(0, window)["keep"])
        for change in [dict(bore=0), dict(edge_distance=.5), dict(edge_distance=1.27),
                       dict(exposed=False), dict(intent=False), dict(outer=False)]:
            self.assertIn("EDGE_INTENT", test_rule(3, dict(window, **change))["avoid"])
        contact = dict(window, role="contact", bore=0., edge_distance=-.18)
        test_rule(0, contact)
        for change in [dict(paste=True), dict(bore=1.), dict(intent=False), dict(edge_distance=.2)]:
            test_rule(3, dict(contact, **change))
        test_rule(4, dict(contact, intent=None))
        test_rule(2, dict(window, role="blind"))
        test_rule(2, dict(window, bore=True))

    def test_honest_retirement(self):
        edge = dict(kind="marker_proof", limit=.25, gap=.218054098,
                    listed=False, reloaded=False, same_object=True)
        self.assertIn("MARKER_PROOF", test_rule(3, edge)["avoid"])
        test_rule(0, dict(edge, gap=.25))
        test_rule(3, dict(edge, gap=.249999999))
        test_rule(4, dict(edge, gap=None))
        test_rule(4, dict(edge, gap=.33, reloaded=None))
        test_rule(3, dict(edge, gap=.33, listed=True))
        test_rule(3, dict(edge, gap=.33, same_object=False))
        test_rule(2,dict(edge, limit=-1))

    def test_keep_mechanical_envelope(self):
        u10 = dict(kind="guard_body", body_before=.25, body_after=.20,
                   pad_before=.249875, pad_after=.219875, required=.15, closed=True)
        self.assertIn("BODY_GUARD", test_rule(3, u10)["avoid"])
        ok = dict(u10, body_after=.25, pad_after=.249875)
        test_rule(0, ok)
        test_rule(3, dict(ok, closed=False))
        test_rule(3, dict(ok, required=.5))
        test_rule(4, dict(ok, pad_after=None))
        test_rule(3, dict(ok, pad_after=.244))
        test_rule(3, dict(u10, pad_before=.17, pad_after=.23))

    def test_legend_does_not_cover_pad(self):
        prior = dict(kind="ink_window", height=.80, stroke=.1, height_min=.8,
                     stroke_min=.08, text_preserved=True, other_hits=6, pad_hits=3)
        self.assertIn("INK_GUARD",test_rule(3, prior)["avoid"])
        current = dict(prior, other_hits=0, pad_hits=0)
        test_rule(0,current)
        test_rule(3,dict(current,height=.6))
        test_rule(3,dict(current,stroke=.079))
        test_rule(3,dict(current,text_preserved=False))
        test_rule(4,dict(current,pad_hits=None))
        test_rule(2,dict(current,pad_hits=-1))

    def test_locked_copper_and_rules(self):
        baseline = dict(kind="locked_repair", traces=0, drills=0, positions=0, pads=0,
                        class_changes=0, changed_rules=0, exclusions=0, missing=0)
        test_rule(0,baseline)
        for key in baseline:
            if key!="kind":
                self.assertIn("REPAIR_LOCK",test_rule(3,dict(baseline,**{key:1}))["avoid"])
        test_rule(4,dict(baseline,drills=None))
        test_rule(2,dict(baseline,traces=False))

class Casebook(unittest.TestCase):
    def test_retained_incidents(self):
        d = command(3,"repair")
        self.assertEqual(d["decision"],"BLOCK")
        self.assertEqual(d["path"][-1],"hold")
        self.assertEqual(d["current"],dict(error=502,warning=5,open=0,short=0))
        self.assertEqual(d["disposition"],dict(fixed=186,semantic=84,held=370))
        self.assertEqual(d["extra"],10)
        self.assertEqual(d["comparison"]["O"],dict(exact=447,site=33,geometry=155,absent=5))
        self.assertEqual(d["physical"]["annular_before"],441)
        self.assertEqual(d["physical"]["annular_after"],194)
        self.assertEqual(d["physical"]["bore_copper_pairs"],745)
        self.assertEqual(d["physical"]["drills"],512)
        self.assertEqual(d["physical"]["traces"],4131)
        self.assertTrue(d["trajectory_unchanged"])
        self.assertFalse(d["reran_kicad"])
        self.assertEqual(d["decision"],command(3,"repair","--item","T001")["decision"])

    def test_case_links_and_rejections(self):
        for key,state in [("T258","held"),("T591","held"),("N001","new")]:
            rec=command(3,"repair","--item",key)
            self.assertEqual(rec['focus']['state'],state)
            self.assertEqual(rec['focus']['id'],key)
            self.assertTrue(rec['focus']['views'][3]['m']!='absent')
        self.assertEqual(command(2,"repair","--item","T999")["decision"],"INVALID")

    def test_independent_data_guards(self):
        from copy import deepcopy
        sys.path.insert(0,str(ROOT))
        try:
            from portguard.repair import read_data, inspect
            source=read_data(ROOT/"notes/Blind6/index.html")
            expected = {
                "collar":"view and ledger differ", "pin":"protected geometry or rules",
                "verdict":"disposition does not follow", "proof":"hole regression",
                "severity":"severity totals","native":"mismatched evidence",
                "wrong-register":"courtyard changes","measured-gap":"inconsistent projection",
                "zone":"new plane conflict", "case-id":"case identifiers",
                "native-same":"annular object mismatch","swapped":"reversed drill and copper",
                "actual":"final paired diameters","reference":"wrong comparison versions"
            }
            for mutate, message in expected.items():
                with self.subTest(mutate=mutate):
                    d=deepcopy(source)
                    if mutate=="collar":d["ledger"]["collars"][0]["after"]=.42
                    if mutate=="pin":d["pins"]["frozen"][1]["drills"]="1"*64
                    if mutate=="verdict":d["rows"][0]["state"]="held"
                    if mutate=="proof":d["pins"]["result_set"]="2"*64
                    if mutate=="severity":d["byId"]["T001"]["sev"]="warning"
                    if mutate=="native":d["rows"][0]["views"][0]["ids"]=["O991"]
                    if mutate=="wrong-register":d["pins"]["locations"]=["U10"]
                    if mutate=="measured-gap":d["ledger"]["probes"][0][6]=.35
                    if mutate=="zone":d["pins"]["zone"]["eroded"]=[["v1",.01]]
                    if mutate=="case-id":d["rows"].pop()
                    if mutate=="native-same":d["rows"][0]["views"][0]["ids"]=["O002"]
                    if mutate=="swapped":
                        row=d["rows"][368]
                        row["views"][1].update(m="exact",ids=["A212"],opposite=[])
                    if mutate=="actual":d["ledger"]["collars"][142]["final_c"]=.175899191
                    if mutate=="reference":d["runs"][0]["input"]=d["origin"]["compatibility"]
                    with self.assertRaisesRegex(ValueError, message):
                        inspect(d)
        finally:sys.path.pop(0)

    def test_direction_is_not_swappable(self):
        sys.path.insert(0,str(ROOT))
        try:
            from portguard.repair import read_data
            d=read_data(ROOT/"notes/Blind6/index.html")
            byid={row["id"]:row for row in d["rows"]}
            # Same pair, opposite copper owner in revision nine.
            row=byid["T369"]
            self.assertEqual(row["spec"]["secondVia"],"v320")
            self.assertEqual(row["spec"]["via"],"v322")
            self.assertEqual(row["views"][1]["m"],"geometry")
            self.assertNotIn("A212",row["views"][1]["ids"])
            self.assertIn("0.2065",d["byId"]["A212"]["desc"])
            self.assertEqual(row["views"][1]["amount"],.196532827)
            locator = byid["T300"]["spec"]
            self.assertTrue(locator["pad"].startswith("J3."))
            self.assertEqual(locator["via"], "")
            self.assertEqual(locator["secondVia"], "v82")
            # Equal diameters must not erase the direction either.
            self.assertEqual(byid["T291"]["spec"]["secondVia"],"v164")
            self.assertEqual(byid["T291"]["spec"]["via"],"v71")
            for r in d["rows"]:
                if r["kind"]!="hole_clearance":
                    continue
                for comp in r["views"]:
                    if comp["m"]!="exact":
                        continue
                    for key in comp["ids"]:
                        text=d["byId"][key]["desc"].rsplit("actual ",1)[1]
                        self.assertAlmostEqual(float(text.split(" ")[0]),comp["amount"],delta=.00021)
        finally:
            sys.path.pop(0)

    def test_final_distance_after_both_collars_have_grown(self):
        sys.path.insert(0,str(ROOT))
        try:
            from portguard.repair import read_data
            d=read_data(ROOT/"notes/Blind6/index.html")
            for row in [r for r in d["rows"]if r["id"]in ("T142","T144")]:
                self.assertIn("0.150899191",row["check"])
            records=d["ledger"]["collars"]
            self.assertEqual(records[142]["id"],"v143")
            self.assertAlmostEqual(records[142]["final_c"],.150899191,places=9)
        finally:
            sys.path.pop(0)
