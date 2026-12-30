"""Acceptance for measured OrangeCrab copies. Values verified independently via KiCad."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


def inspection(*flags):
    cmd = [sys.executable, "-B", "-X", "utf8", "-m", "portguard", "audit",
           "--policy", "portguard/orangecrab.json", "--current", os.environ["PORT_SNAPSHOT"],
           "--current-dir", os.environ["PORT_BOARD"], "--original", os.environ["PORT_REFERENCE"],
           "--original-dir", os.environ["PORT_ORIGINAL"], *flags]
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, encoding="utf8", timeout=60)


@unittest.skipUnless(all(os.environ.get(k) for k in ("PORT_SNAPSHOT", "PORT_REFERENCE",
                     "PORT_BOARD", "PORT_ORIGINAL", "PORT_NATIVE", "PORT_PRIOR_NATIVE")),
                     "Requires the frozen boards, captures and native trials")
class LiveBoard(unittest.TestCase):
    def test_observed_width_and_topology(self):
        p = inspection()
        self.assertEqual(p.returncode, 3, p.stderr[-400:])
        d = json.loads(p.stdout)
        self.assertFalse(d["production"])
        self.assertEqual(d["engine"],"langgraph")
        self.assertEqual(len(d["nets"]),170)
        self.assertEqual([d["current"][k] for k in ("tracks","ports","port_tracks","over","port_over",
                         "wide_nets","port_wide_nets","worst","errors","warnings","unconnected")],
                         [3281,45,1110,283,98,14,5,0.86,502,3,0])
        self.assertEqual([d["original"][k] for k in ("tracks","over","worst","errors","warnings")],
                         [7280,0,0.25,505,8])
        nets = {r["name"]: r for r in d["nets"]}
        self.assertEqual({r["name"] for r in d["nets"] if len(r["ports"]) > 1},
                         {"VBATT", "PUSB_VBUS", "GND"})
        battery = nets["VBATT"]["current"]
        self.assertEqual(battery["decision"],"BLOCK")
        self.assertIn("SHARED_LEG",battery["reasons"])
        self.assertFalse(battery["facts"]["cuts"])
        self.assertEqual(battery["facts"]["shared"],[{"item":"t2301","lost":["J1","J5"]}])
        self.assertEqual([w["w"] for w in battery["items"] if w["key"]=="t2301"],[0.225])
        self.assertFalse(nets["VBATT"]["original"]["facts"]["shared"])
        usb = nets["PUSB_VBUS"]["current"]
        self.assertEqual(len(usb["tests"]),2)
        self.assertEqual(len(usb["facts"]["pins"]),5)
        self.assertFalse(usb["facts"]["cuts"])
        self.assertEqual(usb["wide"],17)
        self.assertEqual(nets["/IO/_USB_D_N"]["ports"],["J3"])
        self.assertEqual(nets["/IO/_USB_D_P"]["ports"],["J3"])
        self.assertEqual(nets["/DRAM/RAM_VDD"]["current"]["peak"],0.86)
        for row in d["nets"]:
            for side in ("current","original"):
                self.assertNotEqual(row[side]["decision"], "INVALID")
                if row["ports"]:
                    self.assertTrue(row[side]["facts"]["reach"], row["name"])
                    self.assertTrue(row[side]["facts"]["complete"], row["name"])
        self.assertEqual(sum(len(n["current"]["items"]) for n in d["nets"]),3281)

    def test_mixed_captures_block_input(self):
        p = inspection("--current",os.environ["PORT_REFERENCE"])
        self.assertEqual(p.returncode, 2)
        self.assertEqual(json.loads(p.stdout)["decision"], "INVALID")

    def test_full_plane_and_branch_are_distinct(self):
        p = inspection()
        self.assertEqual(p.returncode,3)
        d = json.loads(p.stdout)
        usb = d["nets"][90]["current"]
        self.assertEqual(usb["facts"].get("planes"), ["f25.1"])
        self.assertEqual(usb["facts"]["shared"], [])
        self.assertEqual(usb["decision"], "REVIEW")

    def test_native_connectivity_matches_geometric_probes(self):
        d = json.loads(inspection().stdout)
        count = 0
        for side, path in [("current","PORT_NATIVE"), ("original","PORT_PRIOR_NATIVE")]:
            native = json.loads(Path(os.environ[path]).read_bytes())
            self.assertEqual(native["sha256"],d[side]["board"])
            for n, row in native["results"].items():
                result = d["nets"][int(n)-1][side]
                self.assertEqual(row["start"]["outlets"], result["facts"]["pins"])
                trials = result.get("isolation", {})
                self.assertEqual(len(trials),len(row["cases"]))
                for item, v in row["cases"].items():
                    key = item + ".1" if item.startswith("f") else item
                    self.assertEqual(trials[key], v["outlets"], (side,n,key))
                    count += 1
        self.assertEqual(count, 129)
