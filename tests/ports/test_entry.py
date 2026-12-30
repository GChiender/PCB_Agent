"""The PCB Agent must preserve the result and exit status of the graph."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
EXECUTABLE = Path(os.environ.get("PORT_ENTRY", ROOT / "pcb"))


def entry(*args, data=None):
    with tempfile.TemporaryDirectory() as td:
        return subprocess.run([sys.executable, "-B", "-X", "utf8", str(EXECUTABLE), *args],
                              cwd=td, input=data, text=True, encoding="utf8",
                              timeout=45, capture_output=True)


class Agent(unittest.TestCase):
    def test_help_shows_verbs_and_preserves_old_commands(self):
        p = entry("--help")
        self.assertEqual(p.returncode, 0)
        for verb in ("ice", "plan", "ports", "chat", "draw", "build"):
            self.assertIn(verb, p.stdout)
        if (ROOT / "pcb-rag").is_file() or os.environ.get("PORT_EXPECT_RAG") == "1":
            self.assertIn("rag", p.stdout)
        q = entry("ports", "--help")
        self.assertEqual(q.returncode, 0, q.stderr)
        for action in ("case", "audit", "replay"):
            self.assertIn(action, q.stdout)

    def test_archived_read_only_result_is_returned_to_the_caller(self):
        p = entry("ports", "replay", "--historical")
        self.assertEqual(p.returncode, 3, p.stderr)
        result = json.loads(p.stdout)
        self.assertEqual((result["decision"], result["net_runs"], result["trials"]),
                         ("BLOCK", 340, 129))
        self.assertIs(result["production"], False)

    def test_case_exit_codes(self):
        case = dict(net="IO", role="signal", rule="star",
                    pins=["J1.1", "J2.1"], expected=["J1.1", "J2.1"], root=["U1.5"],
                    reach=True, complete=True, faults=[], cuts=[], shared=[], unknown=[],
                    widths=[0.1, 0.1], ref_max=0.12, min_mm=0.0889)
        for change, code, decision in [({}, 0, "PASS"), ({"widths":[0.2]}, 4, "REVIEW"),
                ({"shared":[{"item":"t1","lost":["J1","J2"]}]}, 3, "BLOCK"),
                ({"reach": "false"}, 2, "INVALID")]:
            with self.subTest(decision=decision):
                p = entry("ports", "case", data=json.dumps({**case, **change}))
                self.assertEqual(p.returncode, code, p.stderr)
                self.assertEqual(json.loads(p.stdout)["decision"], decision)
                self.assertFalse(json.loads(p.stdout)["production"])

    def test_legacy_plan_still_has_the_same_entry(self):
        p = entry("plan", "--help")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("plan", p.stdout)

    def test_historical_net_filter_preserves_board_result(self):
        p = entry("ports", "replay", "--historical", "--net", "VBATT")
        self.assertEqual(p.returncode, 3, p.stderr)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["decision"], "BLOCK")
        self.assertEqual(obj["focus"]["name"], "VBATT")
        self.assertEqual(obj["focus"]["current"]["shared"], [{"item":"t2301","lost":["J1","J5"]}])
        self.assertEqual(obj["focus"]["original"]["shared"], [])
        self.assertEqual(obj["focus"]["current"]["lost_pins"], {"t2301":["J1.1","J5.2"]})
        self.assertIn("VBATT", obj["blocked_interfaces"])
        q = entry("ports", "replay", "--historical", "--net", "IO_SCL")
        self.assertEqual(q.returncode, 3, q.stderr)
        self.assertEqual(json.loads(q.stdout)["focus"]["current"]["decision"], "PASS")
        missing = entry("ports", "replay", "--historical", "--net", "NO_SUCH_NET")
        self.assertEqual(missing.returncode, 2)
        self.assertEqual(json.loads(missing.stdout)["decision"], "INVALID")
