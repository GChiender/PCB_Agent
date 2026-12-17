"""Correlate the editor with raw segments, including one-to-many arc tessellation."""

import unittest
from ice44 import lineage


class Origins(unittest.TestCase):
    def test_width_family_is_conserved_over_arc_chords(self):
        # DBU size 0.000254 mm, orientation in the source coordinate frame.
        raw = [
            [8, 1, 6, 4, 40, 300, 1000, 1000, 2000, 1000, 0, 0, 0, 0],
            [8, 1, 6, 4, 41, 300, 2000, 1000, 3000, 2000, -1, 2000, 2000, 1000],
            [9, 2, 6, 4, 42, 600, 1000, 5000, 2000, 5000, 0, 0, 0, 0],
        ]
        groups = lineage.split(raw, {"1": "CLK", "2": "AUX"}, set())
        self.assertGreater(len(groups[5]), 3)
        k = groups[5][0]
        self.assertEqual(
            (k.chain, k.source, k.a, k.b, k.width, k.name),
            (8, 40, (254000, 254000), (254000, 508000), 76200, "CLK"),
        )
        self.assertEqual(k.count, 1)
        self.assertEqual(groups[5][1].count, len(groups[5]) - 2)
        self.assertEqual(groups[5][1].source, 41)
        with self.assertRaises(ValueError):
            lineage.split(raw + raw[:1], {"1": "CLK", "2": "AUX"}, set())

    def test_same_number_does_not_allow_swap_or_rename(self):
        ref = lineage.split(
            [[8, 1, 6, 4, 42, 300, 1000, 1000, 2000, 1000, 0, 0, 0, 0]], {"1": "SG"}, set()
        )
        trace = "ha:line.11 { x1=0.254mm; y1=0.254mm; x2=0.254mm; y2=0.508mm; thickness=0.0762mm; ha:attributes { s44_net=SG; s44_source=BRD; } }"

        def rows(line):
            return list(lineage.match(["ha:Cu05_L05 {", line], ref))

        self.assertEqual(rows(trace)[0][0], 11)
        for wrong in (
            trace.replace("SG", "SK"),
            trace.replace("BRD", "GUIDED"),
            trace.replace("508", "507"),
            trace.replace("0762", "0763"),
            "",
        ):
            with self.assertRaises(ValueError):
                rows(wrong)
