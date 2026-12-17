import unittest
from ice44 import overlay


class Variant(unittest.TestCase):
    def test_addition_must_be_a_single_top_side_sg_link(self):
        data = dict(
            mode="R6",
            hash="before",
            terminals={"U1.E99": ["SG", 20, 30, 1, 7, 12, False]},
            drillInfo=[["V1077872", "SG", None, [3]]],
            barrels=[[20.428788413, 30, 1, 26, 0.127, 0.381]],
            tapSummary=[866607, 866597, 830091],
            drc={"violations": {"unrelated": 1}},
        )
        record = dict(
            source="after",
            basis="before",
            local=dict(
                site="U1.E99",
                named_net="SG",
                via="V1077872",
                layer=1,
                width_mm=0.1524,
                added_length_mm=0.428788413,
                common_chord_after_mm=0.1524,
            ),
            added_joins=2,
            release="BLOCKED",
        )
        with self.assertRaises(ValueError):
            overlay.promote(data, dict(record, added_joins=1))
        with self.assertRaises(ValueError):
            overlay.promote(data, dict(record, local=dict(record["local"], via="V11")))
        overlay.promote(data, record)
        self.assertEqual(data["mode"], "R7")
        self.assertEqual(data["hash"], "after")
        self.assertNotIn("drc", data)
        self.assertEqual(data["tapSummary"], [866609, 866599, 830093])
        self.assertEqual(data["patch"]["a"], [20, 30])
        self.assertEqual(data["patch"]["b"], [20.428788413, 30])

    def test_revisions_cannot_reuse_a_different_boards_findings(self):
        info = {
            "source": "abc",
            "violations": {"broken net": 1},
            "total": 1,
            "rats": 0,
            "release": "BLOCKED",
        }
        data = dict(hash="xyz", mode="R7")
        with self.assertRaises(ValueError):
            overlay.results(data, info)
        overlay.results(data, dict(info, source="xyz"))
        self.assertEqual(data["drc"]["total"], 1)
        with self.assertRaises(ValueError):
            overlay.results(data, dict(info, source="xyz", total=0))

    def test_altered_chords_need_local_annotation(self):
        from ice44 import maplink

        line = "ha:line.36 { x1=1.001234mm; y1=2mm; x2=1.042mm; y2=2.03mm; thickness=0.1397mm; ha:attributes { s44_net=C_TH6_PCIE_TXP_0; s44_source=PCIE8; } }"
        src = ["ha:Cu05_L05_SIG2 {", line]
        with self.assertRaises(ValueError):
            maplink.copper(src)
        _, nets, counts = maplink.copper(src, experiment=True)
        self.assertEqual(counts, {"PCIE8": 1})
        self.assertIn("1.001234", nets["C_TH6_PCIE_TXP_0"][0][-1])
        for bad in [src[0].replace("05", "10"), "ha:Cu01_TOP {"]:
            with self.assertRaises(ValueError):
                maplink.copper([bad, line], experiment=True)


class RegisteredBase(unittest.TestCase):
    def test_late_drc_must_match_before_using_identical_drawing(self):
        data = {"hash": "base", "mode": "R6"}
        computed = dict(data)
        record = dict(source="base", release="BLOCKED", rats=0, violations={"pair hole": 2}, total=2)
        overlay.results(computed, record)
        self.assertEqual(overlay.registration(data, record), overlay.registration(computed, record))
        self.assertEqual(computed["drc"]["total"], 2)
        computed["drc"]["total"] = 1
        with self.assertRaises(ValueError):
            overlay.registration(computed, record)
        with self.assertRaises(ValueError):
            overlay.registration(dict(data, drc=None), record)
        self.assertNotEqual(
            overlay.registration(data, record), overlay.registration(dict(data, extra=True), record)
        )
