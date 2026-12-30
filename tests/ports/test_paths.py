"""Executable review path tests. All fixtures are synthetic, in millimetres."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


def run_case(**attrs):
    data = dict(net="TEST", pins=["J1.1", "J2.1"], role="signal",
                expected=["J1.1", "J2.1"], rule="star", root=["U1.1"],
                reach=True, complete=True, faults=[], cuts=[], shared=[],
                unknown=[], widths=[0.1], ref_max=0.15, min_mm=0.0889)
    data.update(attrs)
    return subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "portguard", "case"],
                          input=json.dumps(data), text=True, encoding="utf-8", cwd=ROOT,
                          capture_output=True, timeout=30)


class DecisionPaths(unittest.TestCase):
    def test_thin_tracks_can_still_chain_ports(self):
        p = run_case(cuts=[{"via": "J1", "lost": ["J2"]}])
        self.assertEqual(p.returncode, 3, p.stderr)
        result = json.loads(p.stdout)
        self.assertEqual(result["decision"], "BLOCK")
        self.assertIn("PAD_CHAIN", result["reasons"])
        self.assertIn("topology", result["path"])
        self.assertNotIn("accept", result["path"])

sys.path.insert(0, str(ROOT))
from portguard.flow import decide


def screen(**changes):
    base = dict(net="V", pins=["J1.1", "J2.1"], role="signal",
                expected=["J1.1", "J2.1"], rule="star", root=["U1.1"],
                reach=True, complete=True, faults=[], cuts=[], shared=[],
                unknown=[], widths=[0.1], ref_max=0.15, min_mm=0.0889)
    return decide({**base, **changes})


class Review(unittest.TestCase):
    def test_two_branch_case(self):
        q = screen()
        self.assertEqual(q["decision"], "PASS")
        self.assertFalse(q["production"])
        self.assertIn("topology", q["path"])
        self.assertIn("width", q["path"])

    def test_shared_signal_without_star_permission(self):
        self.assertIn("MULTIPORT_SIGNAL", screen(rule="point")["reasons"])

    def test_unexpected_port_is_blocked_even_with_legal_wires(self):
        self.assertIn("PIN_MISMATCH", screen(expected=["J1.1"])["reasons"])

    def test_common_leg_with_legal_width(self):
        z = screen(shared=[{"item": "t9", "lost": ["J1", "J2"]}])
        self.assertIn("SHARED_LEG", z["reasons"])
        self.assertEqual(z["decision"], "BLOCK")

    def test_pad_aliases_of_same_connector(self):
        z = screen(pins=["J3.B6", "J3.A6", "J3.B6"], expected=["J3.A6", "J3.B6"],
                   rule="point", role="differential")
        self.assertIn("single", z["path"])
        self.assertNotIn("MULTIPORT_SIGNAL", z["reasons"])
        self.assertEqual(z["decision"], "REVIEW")

    def test_wide_without_short(self):
        z = screen(role="supply", widths=[0.5], rule="rail")
        self.assertIn("OVER_REFERENCE", z["reasons"])
        self.assertIn("POWER_CHECK", z["reasons"])
        self.assertNotIn("PAD_CHAIN", z["reasons"])
        self.assertEqual(z["decision"], "REVIEW")

    def test_supplies_need_current_even_when_thin(self):
        z = screen(role="supply", rule="rail")
        self.assertEqual(z["decision"], "REVIEW")
        self.assertIn("POWER_CHECK", z["reasons"])

    def test_explicit_signal_limit_and_design_floor(self):
        self.assertEqual(screen(widths=[0.12], limit_mm=0.12)["decision"], "PASS")
        self.assertEqual(screen(widths=[0.120001], limit_mm=0.12)["decision"], "BLOCK")
        self.assertIn("BELOW_MIN", screen(widths=[0.0888])["reasons"])

    def test_hard_fault_dominates_width_review(self):
        z = screen(widths=[0.25], faults=["shorting_items"])
        self.assertEqual(z["decision"], "BLOCK")
        self.assertIn("DRC_FAULT", z["reasons"])
        self.assertIn("OVER_REFERENCE", z["reasons"])

    def test_missing_evidence_stops(self):
        for what in ({"complete": False}, {"widths": []}, {"unknown": ["shape"]},
                     {"root": []}, {"ref_max": None}):
            with self.subTest(what=what):
                self.assertEqual(screen(**what)["decision"], "REVIEW")
        self.assertEqual(screen(reach=False)["decision"], "BLOCK")

    def test_intentionally_open_pin(self):
        z = dict(role="unused", rule="open", widths=[], root=[], ref_max=None,
                 pins=["J3.A8"], expected=["J3.A8"])
        self.assertIn("open", screen(**z)["path"])
        self.assertEqual(screen(**z)["decision"], "PASS")
        self.assertEqual(screen(**{**z, "widths": [0.1]})["decision"], "BLOCK")

    def test_ground_never_forces_star(self):
        z = screen(role="return", rule="plane", root=[], widths=[0.3])
        self.assertIn("plane", z["path"])
        self.assertIn("RETURN_CHECK", z["reasons"])
        self.assertNotIn("MULTIPORT_SIGNAL", z["reasons"])

    def test_invalid_or_inconsistent_evidence_stops(self):
        for change in ({"pins": []}, {"complete": "true"}, {"rule": "off"},
                       {"reach": 1}, {"widths": [0]}, {"widths": [float("nan")]},
                       {"widths": [True]}, {"role": "signal", "rule": "plane"},
                       {"cuts": [{"via":"J5","lost":["J5"]}]},
                       {"shared": [{"item":"t1","lost":["J2","J2"]}]},
                       {"limit_mm": 0.01}, {"min_mm": -5}, {"foo": True}):
            with self.subTest(change=change):
                self.assertEqual(screen(**change)["decision"], "INVALID")
        self.assertEqual(decide({})["decision"], "INVALID")

    def test_cli_bad_numbers(self):
        p = run_case(widths=[-1])
        self.assertEqual(p.returncode, 2)
        self.assertEqual(json.loads(p.stdout)["decision"], "INVALID")

    def test_losing_a_whole_plane_is_evidence_not_a_series_connection(self):
        z = screen(role="supply", rule="star", planes=["f25.1"])
        self.assertEqual(z["decision"], "REVIEW")
        self.assertIn("PLANE_DEPENDENCY", z["reasons"])
        self.assertNotIn("PAD_CHAIN", z["reasons"])

    def test_incomplete_and_blank_cases_cannot_pass(self):
        for data in [{"widths":[0.1], "pins":["J1.1"], "expected":["J1.1"],
                      "unknown":["unverified input"]},
                     {"pins":["J1.1"],"expected":["J1.1"],"rule":"bus"},
                     {"rule":"open","role":"unused","pins":["J3.1","J3.2"],
                      "expected":["J3.1","J3.2"],"root":[], "widths":[]}]:
            self.assertNotEqual(screen(**data)["decision"],"PASS")
