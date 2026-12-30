"""Integration test for this board profile. The fixture is the independently measured r3."""
from pathlib import Path
import json
import os
import subprocess
import sys
import unittest

BASE = Path(__file__).resolve().parents[2]


@unittest.skipUnless(os.environ.get("PORT_RECHECK"), "needs the paired 1号机 exports")
class Board(unittest.TestCase):
    def run_check(self, expected):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "portguard", "recheck",
                                 os.environ["PORT_RECHECK"], "--sha256", expected],
                                cwd=BASE, text=True, encoding="utf-8", capture_output=True, timeout=80)
        self.assertEqual(result.returncode, 3, result.stderr[:240])
        return json.loads(result.stdout)

    def test_actual_plane_contact_and_width(self):
        d = self.run_check(os.environ["PORT_RECHECK_SHA"])
        q = next(n["before"] for n in d["rows"] if n["name"] == "VBATT")
        self.assertEqual(d["summary"]["before"]["tracks"],3282)
        self.assertFalse(d["production"])
        self.assertEqual(q["route_action"], "REWORK")
        self.assertEqual(q["over_net"],14)
        self.assertEqual(q["facts"]["inspection"]["plane_loss"], {"f26.1":["J1.1"]})
        self.assertEqual(q["facts"]["inspection"]["bare"]["reached"],{"U5.2":["J5.2"], "U5.3":[]})
        self.assertIn("DRC_ERROR",q["reasons"])
        self.assertEqual(len(d["rows"]),170)
        if "after" in d["summary"]:
            self.assertEqual(d.get("scope",{}).get("other_tracks"),3260)
            self.assertEqual(d["scope"]["drills"],512)
            self.assertEqual(d["scope"]["fixed_pads"],1097)
            self.assertEqual((d["scope"]["added"],d["scope"]["removed"]),(17,14))
            latest = d["rows"][106]["after"]
            self.assertEqual((latest["route_action"],latest["decision"]), ("KEEP","BLOCK"))
            self.assertFalse(latest["production"])
            self.assertFalse(latest["facts"]["inspection"]["bored"])
            self.assertEqual(latest["facts"]["inspection"]["stroke_faults"],{})
            self.assertEqual(latest["over_net"],0)
            for n, key, adjusted in ((165,"t3186",2.89401), (166,"t3205",2.80599)):
                with self.subTest(analog=n):
                    row = d["rows"][n-1]["after"]
                    self.assertIn(key, row["facts"]["inspection"]["bored"])
                    metric = row["facts"]["inspection"]["study"]
                    self.assertEqual(metric["length"], adjusted)
                    self.assertIn("TIMING_DELTA",row["reasons"])
                    self.assertIn("VOID_PROJECTION",row["reasons"])
                    self.assertNotIn(key, row["projection"]["keys"])
            with self.subTest(review="object-level drill and zone controls"):
                self.assertIn("refilled", d["summary"])
                self.assertEqual((d["net_runs"],d["trials"]), (680,244))
                self.assertEqual(d["summary"]["refilled"]["unconnected"],0)
                self.assertEqual(d["rows"][106]["refilled"]["route_action"],"KEEP")
                self.assertIn("f25.1",d["rows"][90]["refilled"]["facts"]["planes"])
                self.assertEqual(d["rows"][60]["refilled"]["decision"],"BLOCK")
                self.assertEqual(set(d["controls"]["reviewed"]),{1,61,91,135,12,87,99,98,94,96,95,97,
                                                                       161,164,163,162,165,166,167,169,168})
                for key in ("after","refilled"):
                    audit = d["controls"]["objects"][key]
                    self.assertEqual((audit["drill_pairs"], audit["rings"]),(699,441))
                    self.assertEqual(audit["extra"]+audit["missing"]+audit["changed"],0)
                self.assertEqual({(v["layer"],v["net"])for v in d["controls"]["differential"]},{(4,91),(4,61)})
                self.assertFalse(d["controls"]["production"])
        for n in d["rows"]:
            s=n["before"]
            if s["facts"]["inspection"]["errors"]:
                self.assertEqual(s["decision"],"BLOCK")
            self.assertFalse(s["production"])

    def test_input_version_does_not_fall_back(self):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "portguard", "recheck",
                                 os.environ["PORT_RECHECK"], "--sha256", "0"*64],
                                cwd=BASE,text=True,encoding="utf-8",capture_output=True,timeout=15)
        self.assertEqual(result.returncode,2)
        self.assertEqual(json.loads(result.stdout)["decision"], "INVALID")
