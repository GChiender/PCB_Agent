"""Keep one-terminal nets open for human review, including NC labels."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from ice44 import pinlegend as legend


def token(t, x, y, width=3.0, height=4.315, page=1):
    return legend.Word(page, t, x, y, x + width, y + height)


class Review(TestCase):
    def test_match_the_inside_label_and_do_not_use_the_outer_net(self):
        number = token("A151", 132.24, 266.83, 4.62, 2.277)
        left = token("EXTERNAL", 104.1, 266.1, 21.3)
        name = token("PT3_IDDQ", 143.76, 266.1)
        below = token("PT3_JTCE0", 143.76, 271.3)
        duplicate = token("other", 143.81, 266.2)
        wrong = token("x", 143.76, 266.1, page=2)
        pool = [number, left, below, name, wrong]
        self.assertEqual(legend.inside(pool, number, "left"), name)
        self.assertEqual(legend.inside(pool, number, "right"), left)
        with self.assertRaises(ValueError):
            legend.inside(pool + [duplicate], number, "left")
        with self.assertRaises(ValueError):
            legend.inside([below, wrong], number, "left")

    def test_dnu_and_nc_are_not_a_waiver_or_a_functional_signal(self):
        for raw in ("N/C", "NC", "DNU4", "DNU8"):
            self.assertEqual(legend.category("4", raw), "explicit")
        self.assertEqual(legend.category("4", "RESET*/DNU1"), "legend")
        self.assertEqual(legend.category("A8", "A8"), "number")
        self.assertEqual(legend.category("4", None), "symbol")
        self.assertEqual(legend.category("3", "NCSENSE"), "legend")

    def test_footprint_without_a_real_reference_stays_off_the_pdf(self):
        self.assertEqual(
            legend.pair({}, "ANONPART63509", "1", "FID040"),
            {"type": "placeholder", "page": None, "point": None, "text": None},
        )
        with self.assertRaises(ValueError):
            legend.pair({}, "ANONPART63509", "1", "BGA")
        with self.assertRaises(ValueError):
            legend.pair({}, "R1", "1", "FID040")

    def test_require_the_correct_pdf_before_parsing_any_text(self):
        with TemporaryDirectory() as tmp:
            fake = Path(tmp) / "icesmb.pdf"
            fake.write_bytes(b"%PDF-wrong edition")
            with self.assertRaisesRegex(ValueError, "schematic"):
                legend.words(fake)

    @skipUnless(
        os.getenv("S44_LOCAL") and os.getenv("S44_REPLAY"), "needs the private source PDF and index"
    )
    def test_registered_655_labels_can_be_located_or_held_individually(self):
        root = Path(os.environ["S44_LOCAL"])
        run = Path(os.environ["S44_REPLAY"])
        evidence = legend.check(root / "offline/ref/icesmb.pdf", run / "SMB-R6.sqlite")
        self.assertEqual(evidence["release"], "BLOCKED")
        rows = evidence["labels"]
        self.assertEqual(len(rows), 655)
        self.assertEqual(len({r["terminal"] for r in rows.values()}), 655)
        self.assertEqual(sum(r["page"] is not None for r in rows.values()), 645)
        self.assertEqual(sum(r["text"] is not None for r in rows.values()), 642)
        by_part = {r["terminal"]: r for r in rows.values()}
        for name, page, text in (
            ("U1.A151", 129, "PT3_IDDQ"),
            ("U1.A207", 130, "SKT_TEST_1_1"),
            ("U24.61", 104, "N/C"),
            ("U11.4", 112, "DNU2"),
            ("PU501.5", 57, "GL"),
            ("J1.A8", 172, "A8"),
            ("Q139.4", 8, None),
            ("ANONPART63509.1", None, None),
        ):
            row = by_part[name]
            self.assertEqual((row["page"], row["text"]), (page, text))
            self.assertEqual(row["status"], "REVIEW")

    def test_review_register_preserves_unresolved_issues_and_decomposes_totals(self):
        from ice44 import ledger, reference as ref

        def data(key):
            return ledger.read(ref.HERE / "evidence" / (key + ".json"))

        self.assertTrue((ref.HERE / "evidence/checklist.json").is_file(), "no verified review table")
        table = data("checklist")
        self.assertFalse(table["reviewed"])
        self.assertEqual(table["release"], "BLOCKED")
        self.assertEqual(table["filename"], "S44-R12-review.xlsx")
        self.assertEqual(table["items"], 9)
        self.assertEqual(table["source"], data("model12")["source"])
        self.assertEqual(
            table["catalog"], data("packet")["entries"]["catalog12/SMB-R12.sqlite"]["sha256"]
        )
        self.assertEqual(table["labels"], data("pinmap")["erc"]["matched_ids"])
        self.assertEqual(table["pinmap_pages"], 16)
        self.assertEqual((table["sheets"], table["filters"], table["validations"]), (3, 2, 3))
        self.assertEqual(table["columns"], ["pairs", "foreign", "tsc", "interface", "interface_foreign"])
        self.assertEqual(table["all"], [a + b for a, b in zip(table["nominal"], table["extra"])])
        self.assertEqual(table["nominal"][2], data("locations12")["any_TSC"]["pair hole"])
        self.assertEqual(table["extra"][2], data("catalog12")["additional_projections"])
        for group, span in [("nominal", "nominal_xy"), ("all", "enlarged_xy")]:
            a, b, _, d, e = table[group]
            self.assertEqual(
                dict(projected=a, same_net=a - b, interface=d, interface_foreign=e), data("webs")[span]
            )
        self.assertEqual(table["formulas"], 33 + table["all"][0] + table["labels"])
        self.assertEqual(
            table["detail_cells_without_formulas"], table["all"][0] * 24 + table["labels"] * 14
        )
        q = table["surveyed"]
        self.assertEqual(q["counts"], dict(explicit=11, legend=598, number=33, placeholder=10, symbol=3))
        self.assertEqual(sum(q["counts"].values()), table["labels"])
        self.assertEqual(q["positions"] + q["counts"]["placeholder"], table["labels"])
        self.assertEqual(q["positions"], q["inside_checked"] + q["unit_only"])
        self.assertEqual(q["pages"], 66)
        self.assertEqual(q["source"], ref.INPUTS["icesmb.pdf"])
        self.assertEqual(q["ledger"], data("pinmap")["ledger"])
        self.assertRegex(q["labels_sha256"], "^[0-9a-f]{64}$")
        self.assertRegex(table["sha256"], "^[0-9a-f]{64}$")
        self.assertGreater(table["bytes"], 0)

    def test_exact_query_requires_a_frozen_map_and_cannot_be_used_with_prompt(self):
        from ice44 import flow, reference as ref

        with TemporaryDirectory() as root:
            path = Path(root) / "labels.json"
            path.write_text('{"labels":{},"release":"BLOCKED"}')
            with self.assertRaises(ValueError):
                flow.Request.make("prompt", ref.HERE, path, None, None, None, None)
            with self.assertRaises(ValueError):
                flow.Request.make("legend", ref.HERE, None, "U1.A151", None, None, None)
            req = flow.Request.make("legend", ref.HERE, path, "U1.A151", None, None, None)
            with self.assertRaisesRegex(ValueError, "label"):
                flow.retrieve(req)
            with self.assertRaises(ValueError):
                legend.registry(Path(root))

    @skipUnless(os.getenv("S44_LOCAL"), "private pin notes")
    def test_no_approximate_answers_or_implicit_dispositions(self):
        from ice44 import flow

        source = Path(os.environ["S44_LOCAL"]) / "Review/S44-PinMap-labels.json"
        for query in ("U1.A151", "anon_72359"):
            result = flow.execute("legend", file=source, term=query, engine="python")
            self.assertEqual(result["status"], "EVIDENCE")
            self.assertEqual(result["scope"], "G0001-08-SC")
            self.assertEqual(result["steps"][-2:], ["grade", "lookup"])
            self.assertEqual(result["release"], "BLOCKED")
            row = result["result"]
            self.assertEqual((row["terminal"], row["net"]), ("U1.A151", "ANON_72359"))
            self.assertEqual(row["status"], "REVIEW")
            self.assertEqual(row["page"], 129)
            self.assertEqual(row["text"], "PT3_IDDQ")
            self.assertEqual(row["point"], [132.24, 266.83])
        for key in ("U1", "U1.EG113", "NC", "ANON_", "ANON%", "U1.A15*"):
            with self.assertRaises(ValueError):
                legend.lookup(source, key)
        row = legend.lookup(source, "ANONPART63509.1")
        self.assertIsNone(row["point"])
        self.assertIsNone(row["text"])
        self.assertIsNone(row["page"])
        self.assertEqual(row["status"], "REVIEW")
