"""Behavior checks on S44, including corruption that preserves the object count."""

import json
from pathlib import Path
import unittest
from ice44 import layout


def stack():
    rows = ["tEDAx v1", "begin stackup v1 -"]
    for k in range(1, 45):
        side = "top" if k == 1 else "bottom" if k == 44 else "inner"
        rows += [f" layer Cu{k:02} {side} copper", f"  lprop Cu{k:02} display-color #8b2323"]
        if k < 44:
            rows += [f" layer sep{k} inner insulator"]
    return "\n".join(rows + [" layer pcb_outline all boundary", "end stackup", ""])


class StackTest(unittest.TestCase):
    def test_copper_identity_after_editor_roundtrip(self):
        self.assertEqual(layout.stack_names(stack()), [f"Cu{i:02}" for i in range(1, 45)])
        for damage in (
            "layer Cu39 inner insulator",
            "layer Cu40 inner copper",
            "layer Cu39 bottom copper",
            "layer Cu38 inner copper",
        ):
            with self.subTest(damage=damage), self.assertRaises(ValueError):
                layout.stack_names(stack().replace("layer Cu39 inner copper", damage))
        for damage in ("end stackup", "layer sep1 inner insulator"):
            with self.assertRaises(ValueError):
                layout.stack_names(stack().replace(damage, ""))


def answer():
    with open(Path(__file__).resolve().parents[1] / "ice44/attempt/answer.json") as f:
        return json.load(f)


class GeometryTest(unittest.TestCase):
    def test_all_polarities_and_plated_spans(self):
        data = answer()
        report = layout.audit(data)
        self.assertEqual(
            (1024, 2048, 4096),
            (report.get("pairs"), report.get("conductors"), report.get("transitions")),
        )
        self.assertGreaterEqual(report["minimum_gap_mm"], 0.15)
        self.assertEqual(report["release"], "BLOCKED")
        p = data["pairs"][0]
        for item, key, value in [
            (p, "N", p["P"]),
            (p, "lane", 1),
            (p, "layer", 2),
            (p["N"]["vias"][0], "used", [1, 44]),
            (p["P"]["pads"][0], "x", 0),
            (p["P"]["segments"][1], "points", [[0, 0], [1, 2]]),
            (p["P"]["vias"][0], "return_id", "fake"),
            (data["layers"][5], "kind", "power"),
        ]:
            with self.subTest(field=key):
                old = item[key]
                item[key] = value
                try:
                    with self.assertRaises(ValueError):
                        layout.audit(data)
                finally:
                    item[key] = old
        data["holes"][0].update(x=88.0, y=137.0)
        with self.assertRaises(ValueError):
            layout.audit(data)


class ArtworkTest(unittest.TestCase):
    def test_draws_copper_pins_and_plated_and_unplated_holes(self):
        import tempfile
        import re

        with tempfile.TemporaryDirectory() as dirname:
            dest = Path(dirname) / "s44.lht"
            layout.write(answer(), dest)
            s = dest.read_text()
            self.assertEqual(s.count("li:conn "), 2048)
            self.assertEqual(s.count("ha:padstack_ref."), 4096 * 3 + 12)
            self.assertEqual(s.count("ha:polygon."), 20)
            self.assertEqual(len(re.findall(r"ha:Cu\d\d_\w+ \{", s)), 44)
            self.assertEqual(s.count("hplated=0"), 2)
            self.assertIn("ASIC_N-P01_L0_TX_P", s)
            self.assertIn("J16-P64_L7_RX_N", s)
            self.assertIn("Cu44_RESERVED", s)
            self.assertIn("Cu11_PWR_RESERVED", s)
            with self.assertRaises(FileExistsError):
                layout.write(answer(), dest)


class RevisionTest(unittest.TestCase):
    def test_add_margin_without_altering_endpoints_or_relaxing_rule(self):
        from math import dist

        initial = answer()
        changed = layout.revised(initial)
        self.assertEqual(initial["rules"]["main_pair_pitch"], 0.25)
        self.assertEqual(changed["rules"]["clearance"], 0.15)
        self.assertEqual(changed["pairs"][0]["P"]["pads"], initial["pairs"][0]["P"]["pads"])
        self.assertEqual(changed["pairs"][0]["P"]["vias"], initial["pairs"][0]["P"]["vias"])
        for pair in changed["pairs"]:
            a, b = (pair[k]["segments"][1]["points"][1] for k in "PN")
            self.assertAlmostEqual(dist(a, b), 0.35)
        result = layout.audit(changed)
        self.assertEqual(result["minimum_gap_mm"], 0.15)
        self.assertEqual(result["discrete_gap_mm"], 0.24)
        self.assertEqual(result["via_plane_clearance_mm"], 0.15)
        self.assertEqual(result["nearest"]["kind"], "via_plane_clearance")
        self.assertEqual(result["max_geometric_skew_mm"], 0.0)
        self.assertEqual(result["release"], "BLOCKED")


class NativeTest(unittest.TestCase):
    def test_drc_failure_is_not_a_successful_process_exit(self):
        from ice44 import native

        start = "--- netlist check ---\nThe layout is complete and has no shorted nets.\n"
        clean = start + "DRC: 12/12 invalid_text_chars -1/-1\n"
        self.assertTrue(native.verdict(clean))
        for bad in (
            start,
            "",
            clean + "1: shorted nets: net too close to other net\n",
            clean + "E: save error\n",
            clean.replace("no shorted", "shorted"),
            clean.replace("12/12", "8/12"),
            "DRC: 12/12 invalid_text_chars -1/-1\n",
        ):
            with self.subTest(log=bad):
                self.assertFalse(native.verdict(bad))

    def test_reopened_inch_and_micron_coordinates(self):
        from ice44.native import number

        for text, mm in [("5.20472441in", 132.2), ("25.4um", 0.0254), ("1mil", 0.0254), ("1mm", 1.0)]:
            self.assertEqual(number(text), mm)
        with self.assertRaises(ValueError):
            number("200nbsp")

    def test_outline_from_edited_file_uses_profile_centerline(self):
        from ice44.native import records

        export = """ha:Outline {
ha:line.12 {
 x1=0.0; y1=0.0; x2=265.0mm; y2=0.0; thickness=0.1mm; clearance=0.0;
 ha:attributes {
 s44=profile
 }
}"""
        self.assertEqual(records(export)[3], {(0.0, 0.0, 265.0, 0.0): 1})


class Scope(unittest.TestCase):
    def test_embedded_font_strokes_are_not_outline_segments(self):
        from ice44.native import records

        s = """ha:Outline {
ha:line.10 {
 x1=0; y1=12mm; x2=1mm; y2=12mm; thickness=0.1mm;
 s44=profile
}
}
ha:font {
 ha:line.0 {
 x1=0; y1=0; x2=0.5mm; y2=0.5mm; thickness=0.1mm;
 }
}
ha:layer_stack {
 s44_z=UNVERIFIED
}"""
        self.assertEqual(records(s)[3], {(0.0, 12.0, 1.0, 12.0): 1})


class Batch(unittest.TestCase):
    def test_only_recognized_editor_progress_is_harmless(self):
        from ice44.native import quiet

        progress = "progress: 81136/0 Clipping polygons...\n"
        self.assertTrue(quiet(""))
        self.assertTrue(quiet(progress))
        for bad in ["W: no copper\n", "progress: failed", progress + "E: lost pad"]:
            self.assertFalse(quiet(bad))
