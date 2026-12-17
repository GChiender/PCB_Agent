import unittest
from ice44 import whole

BASE = """I:
--- netlist check ---
I: Congratulations!!
The layout is complete and has no shorted nets.
DRC: 1/12 hole_overlap 540/55918 Violations: 1
DRC: 2/12 net_break 10/5837 Violations: 0
DRC: 3/12 net_short 25/5837 Violations: 1
DRC: 12/12 invalid_text_chars -1/-1
1: overlapping holes: overlapping holes
within (123.45, 567.80, 234.53, 621.21) mil
padstack holes overlap

2: shorted nets: net too close to other net
within (133.45, 567.80, 234.53, 621.21) mil
insufficient clearance between an object of the network and objects of other networks

"""


class Whole(unittest.TestCase):
    def test_zero_rats_and_drc_are_two_distinct_outcomes(self):
        report = whole.parse(BASE, 0)
        self.assertTrue(report["native_connected"])
        self.assertEqual(report["violations"], {"overlapping holes": 1, "shorted nets": 1})
        self.assertEqual(report["release"], "BLOCKED")
        self.assertFalse(report["clear"])
        self.assertFalse(whole.parse(BASE, 3)["native_connected"])

    def test_short_message_cannot_be_erased_by_zero_rats(self):
        log = BASE.replace(
            "The layout is complete and has no shorted nets.",
            'W: SHORT: net "SG" is shorted to "PWR1" at terminal PC1465-1',
        )
        report = whole.parse(log, 0)
        self.assertFalse(report["native_connected"])
        self.assertEqual(report["shorted_pairs"], [["PWR1", "SG"]])

    def test_reject_truncated_wrong_model_and_error(self):
        for text in (
            BASE.split("12/12")[0],
            BASE.replace("5837", "2048"),
            BASE.replace("2: short", "1: short"),
            BASE.replace("55918", "8282"),
            BASE + "E: query failed\n",
            BASE.split("within (133")[0],
        ):
            with self.assertRaises(ValueError):
                whole.parse(text, 0)

    def test_partial_records_and_corrupt_progress_are_not_proof(self):
        for text in [
            BASE.replace("2: shorted nets", "4: shorted nets"),
            BASE.replace("540/55918", "56001/55918"),
            BASE.replace("within (123.45, 567.80, 234.53, 621.21) mil\n", ""),
            BASE.replace("padstack holes overlap\n", ""),
            BASE.replace("Violations: 1", "Violations: 2", 1),
            BASE.replace(
                "1/12 hole_overlap 540",
                "1/12 hole_overlap 540/55918 Violations: 1\nDRC: 1/12 hole_overlap 540",
            ),
            BASE.replace(
                "12/12 invalid_text_chars -1/-1",
                "12/12 invalid_text_chars -1/-1\nDRC: 2/12 net_break 9/5837 Violations: 0",
            ),
        ]:
            with self.subTest(text=text[:62]), self.assertRaises(ValueError):
                whole.parse(text, 0)

    def test_patched_board_must_have_its_own_native_roundtrip(self):
        from pathlib import Path
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "native").mkdir()
            src = root / "S44-R7.lht"
            dst = root / "native/roundtrip.lht"
            src.write_bytes(b"R7")
            dst.write_bytes(b"saved7")

            def evidence(rev):
                return dict(
                    revision=rev,
                    source=whole.ref.digest(src),
                    roundtrip={"evidence": {"roundtrip.lht": whole.ref.digest(dst)}},
                )

            with patch.object(whole.ledger, "read", return_value=evidence("S44-R7")):
                self.assertEqual(whole.verify(root, 7)[0], dst)
            with patch.object(whole.ledger, "read", return_value=evidence("S44-R6")):
                with self.assertRaises(ValueError):
                    whole.verify(root, 7)
            with patch.object(whole.ledger, "read", return_value=evidence("S44-R7")):
                dst.write_bytes(b"saved6")
                with self.assertRaises(ValueError):
                    whole.verify(root, 7)
            src.rename(root / "S44-R8.lht")
            src = root / "S44-R8.lht"
            src.write_bytes(b"R8")
            dst.write_bytes(b"saved8")
            with patch.object(whole.ledger, "read", return_value=evidence("S44-R8")):
                self.assertEqual(whole.verify(root, 8)[0], dst)
            with patch.object(whole.ledger, "read", return_value=evidence("S44-R7")):
                with self.assertRaises(ValueError):
                    whole.verify(root, 8)


class QueryStages(unittest.TestCase):
    def test_filter_runs_over_all_objects_before_hole_pairs(self):
        q = "DRC: 1/12 hole_overlap 335039/967644 Violations: 0\n"
        a = BASE.replace("DRC: 1/12", q + "DRC: 1/12")
        self.assertEqual(whole.parse(a, 0, 967644), whole.parse(BASE, 0))
        for damaged in (
            a.replace("967644", "967643"),
            a.replace("335039", "967645"),
            a.replace("967644 Violations: 0", "967644 Violations: 1"),
            a.replace("540/55918", "540/967644"),
            BASE.replace("DRC: 2/12", q + "DRC: 2/12"),
            a.replace("335039", "0"),
            a.replace("DRC: 12/", "DRC: 10/12 invalid_polygons 50/967645 Violations: 0\nDRC: 12/"),
        ):
            with self.subTest(text=damaged[:200]), self.assertRaises(ValueError):
                whole.parse(damaged, 0, 967644)
        with self.assertRaises(ValueError):
            whole.parse(a, 0)

    def test_query_object_count_includes_parts_and_their_three_axes(self):
        self.assertEqual(
            whole.scope(
                dict(
                    counts={"pin_bearing_parts": 8313},
                    roundtrip={"counts": {"line": 836348, "padstack_ref": 90054, "polygon": 7990}},
                )
            ),
            967644,
        )
