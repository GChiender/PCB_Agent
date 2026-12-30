import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


def runfile(page):
    return subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "portguard",
                           "replay", str(page), "--historical"], cwd=ROOT, capture_output=True, text=True, encoding="utf8",
                          timeout=40)


class Page(unittest.TestCase):
    def test_recompute_historical_paths_without_pcb(self):
        f = Path(os.environ.get("PORT_PAGE", ROOT / "notes/Blind6/index.html"))
        p = runfile(f)
        self.assertEqual(p.returncode, 3, p.stderr[:200])
        x = json.loads(p.stdout)
        self.assertEqual(x["mode"], "replay")
        self.assertEqual(x["net_runs"], 340)
        self.assertEqual(x["trials"], 129)
        self.assertEqual(x["current"]["port_decisions"], {"BLOCK":1, "REVIEW":21, "PASS":23})
        self.assertFalse(x["production"])

    def test_modified_receipt_fails_closed(self):
        f = Path(os.environ.get("PORT_PAGE", ROOT / "notes/Blind6/index.html"))
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td)/"bad.html"
            s = f.read_text(encoding="utf8")
            left, sep, right = s.partition('id="portEvidence">')
            self.assertTrue(sep)
            corrupt = right.replace('"SHARED_LEG"', '"POWER_CHECK"', 1)
            self.assertNotEqual(corrupt,right)
            bad.write_text(left+sep+corrupt,encoding="utf8")
            p = runfile(bad)
            self.assertEqual(p.returncode,2)
            self.assertEqual(json.loads(p.stdout)["decision"], "INVALID")
