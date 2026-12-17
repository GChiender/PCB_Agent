from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ice44 import book


class FieldBook(unittest.TestCase):
    def test_sheets_include_every_layer_with_counts(self):
        sheets = book.sheets()
        self.assertEqual(len(sheets), 11)
        self.assertEqual([n for group in sheets for n in group], list(range(1, 45)))
        self.assertIn("HOLD", book.cover())
        self.assertIn("L26", book.stack())

    def test_picture_sheet_refuses_missing_witness_or_hidden_network(self):
        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                book.assets(Path(d))
        self.assertEqual(book.fmt(17325633), "17,325,633")

    def test_atlas_accounts_for_the_signed_profile(self):
        self.assertEqual(book.MODEL["revision"], "S44-R12")
        self.assertIn("R12", book.cover())
        self.assertIn("1,308,144", book.via_detail())
        self.assertIn("36,506", book.via_detail())
        self.assertIn("1,734", book.recess())
        self.assertEqual(sum(book.line_count(row) for row in book.LAYER.values()), 836054)
        self.assertEqual(
            sum(book.line_count(row) for row in book.LAYER.values()) + 294,
            book.MODEL["roundtrip"]["counts"]["line"],
        )
        self.assertEqual(book.line_count(book.LAYER[28]), 6688)
        self.assertIn("6,688", book.atlas([28]))
        self.assertIn("U1.E99", book.bridge())
        self.assertIn("0.148082", book.balance())
        self.assertIn("0.6580632", book.feeds())

    def test_incomplete_or_approved_rule_records_fail_closed(self):
        evidence = {
            f"R{i}": {
                "release": "BLOCKED",
                "rats": 0,
                "total": 1,
                "shorted_pairs": [],
                "violations": {"pair hole": 1},
            }
            for i in range(4, 13)
        }
        self.assertIn("R12", book.rules(evidence))
        for bad in [
            dict(evidence, R11=dict(evidence["R11"], release="ok")),
            dict(evidence, R9=None),
            dict(evidence, R12=None),
            dict(evidence, R8=dict(evidence["R8"], total=2)),
        ]:
            with self.assertRaises(ValueError):
                book.rules(bad)

    def test_screen_evidence_and_enlarged_projections_are_separate(self):
        self.assertIn("716", book.extra())
        self.assertIn("95", book.extra())
        self.assertIn("55,816", book.recess())
        self.assertIn("V271716", book.recess())
        self.assertIn("ENEPIG", book.talk())
        self.assertEqual(book.talk().count("youtube.com/watch"), 4)
        self.assertIn("t=595s", book.talk())

    def test_curves_use_distances_and_draw_an_explicit_zero(self):
        r = {"profile": [[0, -0.25], [2, -0.1], [3, 0.3]], "peak": 2, "z": 9}
        out = book.chart("TSC09_TD4", r)
        for s in ("<svg", "TSC09_TD4", "L9", "0.300", "polyline", "3.00"):
            self.assertIn(s, out)
        with self.assertRaises(ValueError):
            book.chart("TSC09_TD4", dict(r, peak=0))

    def test_notes_do_not_convert_requirements_into_measurements(self):
        s = book.fabrication()
        self.assertIn("4 ± 2", s)
        self.assertIn("7 ± 5", s)
        self.assertIn("0.0508–0.1524", s)
        self.assertIn("未实测", s)
        self.assertIn("4,258", s)
        self.assertNotIn("残桩要求未完整给出", book.holes())

    def test_copper_chart_has_a_clipped_top_and_correct_sign(self):
        cells = [[0] * 37 for _ in range(27)]
        cells[-1][-1] = 100
        drawing = book.surface(18, cells)
        self.assertIn("M360 0h10v5h-10z", drawing)
        self.assertIn("M0 255h10v10h-10z", drawing)
        fill = book.ratio_table(book.ledger.read(book.BASE / "density.json")["layers"])
        self.assertEqual(fill.count("<tr>"), 46)
        self.assertIn("15.657", fill)
        self.assertIn("93.559", fill)

    def test_layout_map_on_the_supply_spread_uses_bottom_side_without_mirroring(self):
        example = {
            "supply": {"xy_mm": [170, 122], "direct": True},
            "ground": {"xy_mm": [171, 123], "direct": False},
        }
        svg = book.decap_map({"C85": example})
        self.assertIn("C85", svg)
        self.assertIn('x1="8" y1="52"', svg)
        self.assertIn('x2="10" y2="50"', svg)
        self.assertEqual(svg.count("<line "), 1)


class HolePages(unittest.TestCase):
    def test_web_page_separates_foreign_and_same_net(self):
        report = book.ledger.read(book.BASE / "webs.json")
        html = book.webs(report)
        self.assertIn("0.295148", html)
        self.assertIn("L27", html)
        self.assertIn("0.203200", html)
        self.assertIn("WEB-X-12", html)
        for bad in [
            dict(report, source=None),
            dict(report, axial_gap_mm=0),
            dict(report, manufacturing_signoff=True),
            dict(report, closest={}),
        ]:
            with self.assertRaises(ValueError):
                book.webs(bad)
