import math
from pathlib import Path
import shutil
import tempfile
import unittest

from ice44 import reference as ref


class Inputs(unittest.TestCase):
    def test_pre_review_answer_is_fixed(self):
        self.assertTrue(ref.frozen())
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            shutil.copytree(ref.HERE / "attempt", root / "attempt")
            shutil.copy(ref.HERE / "PROMPT.md", root)
            self.assertTrue(ref.frozen(root))
            for name in (
                "PROMPT.md",
                "attempt/PROMPT.md",
                "attempt/check.py",
                "attempt/answer.json",
                "attempt/routes.csv",
                "attempt/SHA256SUMS",
            ):
                f = root / name
                with self.subTest(name=name):
                    old = f.read_bytes()
                    f.write_bytes(old + b" ")
                    try:
                        with self.assertRaises(ValueError):
                            ref.frozen(root)
                    finally:
                        f.write_bytes(old)

    def test_requires_all_verified_smb_sources(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with self.assertRaises(ValueError):
                ref.sources(root)
            for name in ref.INPUTS:
                (root / name).write_text("IceCube PIC")
            with self.assertRaises(ValueError):
                ref.sources(root)


class Geometry(unittest.TestCase):
    def test_true_quarter_arc_and_direction(self):
        arc = [1, 12, 6, 4, 32, 470, 1000, 0, 0, 1000, -1, 0, 0, 1000]
        self.assertAlmostEqual(ref.length(arc), math.pi / 2 * 0.254)
        arc[10] = 1
        with self.assertRaises(ValueError):
            ref.length(arc)
        arc[10] = -1
        arc[13] = 999
        with self.assertRaises(ValueError):
            ref.length(arc)

    def test_same_count_wrong_net_layer_launch_via_or_pin_must_fail(self):
        name = "TSC00_TD0P"
        lines = [
            [1, 12, 6, 4, 29, 470, 2000, 0, 1100, 0, 0, 0, 0, 0],
            [1, 12, 6, 4, 31, 470, 1100, 0, 0, 0, 0, 0, 0, 0],
        ]
        vias = [
            [2, 12, 0, 0, 18, 16, "V006C016P_ANTI24_1-26NSM", 26, 5376, 600],
            [3, 12, 2000, 0, 18, 16, "V006C016P_ANTI24_1-26NSM", 26, 5376, 600],
        ]
        pads = [
            [4, 40, 12, "U1.EG113", -900, -900, 900, 900, 0],
            [5, 50, 12, "J17.A2", 1010, -990, 2990, 990, 0],
        ]
        pdf = ("U1.EG113", "J17.A2")
        self.assertAlmostEqual(ref.check_route(name, lines, vias, pads, pdf), 0.508)
        for item, idx, value in [
            (lines[1], 3, 6),
            (lines[0], 1, 13),
            (lines[0], 8, 1101),
            (vias[0], 2, 12),
            (vias[1], 8, 4096),
            (vias[0], 7, 44),
            (pads[1], 3, "J17.A3"),
            (pads[1], 4, 2100),
            (pads[1], 2, 19),
            (pads[0], 3, "U1.EG112"),
        ]:
            saved = item[idx]
            item[idx] = value
            try:
                with self.subTest(index=idx, value=value), self.assertRaises(ValueError):
                    ref.check_route(name, lines, vias, pads, pdf)
            finally:
                item[idx] = saved


class CrossReview(unittest.TestCase):
    def test_rows_with_split_labels_and_mirrored_pin_columns(self):
        labels = "E TSC00_RD4N TSC02_RD4N TSC04_RD4N TSC06_RD4N E"
        pins = "119C2< D6 D6 D22 D22 119J2< 119C9< D6 D6 D22 D22 119J9<"
        row = "TSC00_TD0P A2 A2 A18 A18 TSC02_TD0P TSC04_TD0P A2 A2 A18 A18 TSC06_TD0P"
        text = "J17 J18\n" + row + "\n" + labels + "\n" + pins + "\n"
        pin = ref.connector(text)
        self.assertEqual(pin["TSC04_TD0P"], "J18.A2")
        self.assertEqual(pin["TSC02_RD4N"], "J17.D22")
        for damaged in (
            text + row,
            text.replace("D6 D6", "D6 D9"),
            text.replace(pins, ""),
            text.replace("J17 J18", "J17 J17"),
        ):
            with self.assertRaises(ValueError):
                ref.connector(damaged)

    def test_board_match_must_not_clear_variant_or_assembly_conflicts(self):
        a = {"U1": "B1", "PCB": "05", "R5": "0R"}
        b = {"U1": "B0", "PCB": "05", "C2": "100n"}
        result = ref.variant_diff(a, b)
        self.assertEqual(result, {"first_only": ["R5"], "second_only": ["C2"], "changed": ["U1"]})


class Mechanical(unittest.TestCase):
    def test_centre_match_is_bijective_with_controlled_orientation(self):
        from ice44.compare import register

        features = [(-177.0, -120.0, 1.7), (95, 106.0, 3.65)]
        parts = {"ME1": (8.0, 252.5, 1.7), "ME2": (280.0, 26.5, 3.65)}
        self.assertEqual(register(features, parts)["matched"], 2)
        for p in (
            {**parts, "ME2": (280.0, 26.5, 1.7)},
            {**parts, "ME1": (8.0, 12.5, 1.7)},
            {"ME1": parts["ME1"], "ME2": parts["ME1"]},
            {"ME2": parts["ME2"]},
        ):
            with self.assertRaises(ValueError):
                register(features, p)
