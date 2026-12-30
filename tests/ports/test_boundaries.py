"""Regression cases for the public graph and the reviewed profile boundary."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from portguard.flow import decide


class Boundaries(unittest.TestCase):
    def test_documented_open_pin_cannot_depend_on_a_plane(self):
        case = dict(net="UNUSED", role="unused", rule="open", pins=["J3.A8"], expected=["J3.A8"],
                    root=[], complete=True, reach=True, faults=[], cuts=[], shared=[], planes=["f1.1"],
                    unknown=[], widths=[], min_mm=0.0889, ref_max=None)
        out = decide(case)
        self.assertEqual(out["decision"], "BLOCK")
        self.assertIn("UNUSED_COPPER", out["reasons"])

    def test_single_signal_plane_dependency_is_not_silently_accepted(self):
        case = dict(net="IO", role="signal", rule="point", pins=["J2.14"], expected=["J2.14"],
                    root=["U2.4"], complete=True, reach=True, faults=[], cuts=[], shared=[],
                    planes=["f9.1"], unknown=[], widths=[0.1], min_mm=0.0889, ref_max=0.15)
        out = decide(case)
        self.assertEqual(out["decision"], "REVIEW")
        self.assertIn("PLANE_DEPENDENCY", out["reasons"])

    @unittest.skipUnless(all(os.environ.get(k) for k in ("PORT_SNAPSHOT","PORT_REFERENCE",
                         "PORT_BOARD","PORT_ORIGINAL")), "Requires both frozen boards")
    def test_changed_policy_cannot_weaken_a_pinned_review(self):
        from test_inspect import inspection
        with tempfile.TemporaryDirectory() as td:
            config = json.loads((ROOT / "portguard/orangecrab.json").read_bytes())
            config["bindings"]["VBATT"]["rule"] = "rail"
            copy = Path(td) / "edited.json"
            copy.write_text(json.dumps(config),encoding="utf8")
            p = inspection("--policy", str(copy))
            self.assertEqual(p.returncode, 2)
            result = json.loads(p.stdout)
            self.assertEqual(result["decision"], "INVALID")
            self.assertIn("policy", result["error"])
