"""Default replay follows the strict saved design. Preserve the earlier branch study."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


def replay(*args):
    return subprocess.run([sys.executable,"-B","-X","utf8","pcb","ports","replay",*args],
                          cwd=ROOT,capture_output=True,text=True,encoding="utf8",timeout=60)


class StrictEdition(unittest.TestCase):
    def test_sixth_is_strict_save_not_fifth(self):
        p = replay("--sixth", "--net", "VBATT")
        self.assertEqual(p.returncode, 3, p.stderr[:200])
        d = json.loads(p.stdout)
        self.assertEqual((d["current"]["errors"], d["current"]["warnings"]), (501,3))
        self.assertEqual((d["refilled"]["errors"], d["refilled"]["warnings"]), (502,3))
        self.assertEqual(d["current"]["rings"],196)
        self.assertEqual(d["current"]["drill_pairs"],699)
        self.assertEqual(d["previous"]["errors"],508)
        self.assertEqual(d["drc"]["initial"]["resolved"],132)
        self.assertEqual(d["current"]["board"],
                         "2f5a82c17a49472d8c82e4bc13948334b90656c9f12bb006cfe61aeefe1f0f5c")
        self.assertEqual(d["focus"]["current"]["route_action"],"KEEP")
        self.assertEqual(d["focus"]["current"]["bare"]["reached"],
                         {"U5.2":["J5.2"],"U5.3":["J1.1"]})
        self.assertFalse(d["production"])
        self.assertEqual(d["revision_runs"],340)
        self.assertEqual(d["revision_trials"],114)


class FifthEdition(unittest.TestCase):
    def test_latest(self):
        p=replay("--fifth","--net","VBATT")
        self.assertEqual(p.returncode,3,p.stderr[:200])
        result=json.loads(p.stdout)
        self.assertEqual(result["net_runs"],680)
        self.assertEqual(result["before"]["tracks"],3282)
        self.assertEqual(result["refilled"]["errors"],509)
        self.assertEqual(result["refilled"]["unconnected"],0)
        self.assertEqual(result["focus"]["refilled"]["route_action"],"KEEP")
        self.assertEqual(result["controls"]["objects"]["after"]["delta"],[])
        self.assertEqual(result["controls"]["objects"]["refilled"]["delta"],[])
        self.assertEqual((result["trials"],result["refill_trials"]), (244,57))
        self.assertEqual(result["focus"]["before"]["route_action"],"REWORK")
        curr=result["focus"]["current"]
        self.assertEqual(curr["route_action"],"KEEP")
        self.assertEqual(curr["peak"],.185)
        self.assertEqual(curr["over_net"],0)
        self.assertEqual(curr["bare"]["reached"],{"U5.2":["J5.2"],"U5.3":["J1.1"]})
        self.assertEqual(curr["plane_loss"],{})
        self.assertFalse(result["production"])
        self.assertIn("DRC_ERROR",curr["reasons"])
        self.assertEqual(result["current"]["unconnected"],0)

    def test_same_design_scope_in_cli_and_view(self):
        p = replay("--fifth", "--net", "VBATT")
        self.assertEqual(p.returncode, 3, p.stderr[:180])
        result = json.loads(p.stdout)
        self.assertEqual(result.get("scope", {}).get("other_tracks"), 3260)
        scope = result["scope"]
        self.assertEqual((scope["drills"], scope["vias"], scope["fixed_pads"]), (512,441,1097))
        self.assertEqual((scope["removed"], scope["added"]), (14,17))
        self.assertEqual(result["current"]["port_over"],86)
        self.assertEqual(result["trials"],244)
        self.assertEqual(len(result["blocked_interfaces"]),39)
        self.assertEqual(result["focus"]["current"]["stroke_faults"], {})
        self.assertEqual(result["current"]["errors"],508)

    def test_changed_current_does_not_use_the_archive(self):
        page = (ROOT/"notes"/"Blind6"/"index.html").read_bytes()
        marker = b'<script type="application/json" id="vbData">'
        self.assertEqual(page.count(marker), 1)
        with tempfile.TemporaryDirectory() as where:
            path = Path(where)/"changed.html"
            path.write_bytes(page.replace(marker,marker + b" ",1))
            result = replay(str(path), "--net", "VBATT")
            self.assertEqual(result.returncode, 2, result.stderr[:180])
            self.assertEqual(json.loads(result.stdout)["decision"], "INVALID")
            self.assertFalse(json.loads(result.stdout)["production"])

    def test_archive_instructions_match_the_actual_switch(self):
        html = (ROOT/"notes"/"Blind6"/"index.html").read_text(encoding="utf8")
        self.assertTrue("<code>./pcb ports replay --historical</code>" in html)
        self.assertTrue("<code>./pcb ports replay --net VBATT</code>" in html)
