import math
import unittest
from ice44 import tandem as t


class TrunkSections(unittest.TestCase):
    def test_matching_parameter_measurement_is_signed_and_reports_only_interior_extrema(self):
        p = [(0, 0), (2, 0), (3, 0)]
        n = [(0, 1), (1, 1), (3, 1)]
        data = t.walk(p, n, (-0.2, 0))
        self.assertEqual(data["profile"], [[0, -0.2], [1.5, 0.8], [3, -0.2]])
        self.assertEqual(data["peak"], 1)
        self.assertEqual(data["pitch_mm"], [1, round(math.sqrt(2), 9)])
        self.assertNotIn("timing", data)
        negative = t.walk(n, p, (0, -0.2))
        self.assertEqual([v[1] for v in negative["profile"]], [0.2, -0.8, 0.2])
        self.assertEqual(negative["peak"], 1)

    def test_equal_parameter_minimum_can_lie_between_vertices(self):
        self.assertAlmostEqual(t.min_pitch((-1, 2), (1, 2)), 2)
        self.assertEqual(t.min_pitch((2, 2), (1, 1)), math.sqrt(2))
        self.assertEqual(t.min_pitch((1, 0), (1, 0)), 1)

    def test_reversed_or_unequal_samples_may_not_be_used_as_a_pair(self):
        p = [(0, 0), (1, 0), (2, 0)]
        for n in (
            [(0, 1), (1, 1)],
            [(2, 1), (1, 1), (0, 1)],
            [(0, 1), (1, -1), (2, 1)],
            [(0, 1), (0, 1), (2, 1)],
        ):
            with self.assertRaises(ValueError):
                t.walk(p, n, (0, 0))

    def test_projection_rejects_off_segment_and_overshoot(self):
        self.assertAlmostEqual(t.cut((0, 0), (3, 4), (1.5, 2)), 2.5)
        for point in [(1.5, 2.000003), (6, 8), (-3, -4)]:
            with self.assertRaises(ValueError):
                t.cut((0, 0), (3, 4), point)

    def test_quantization_matches_editor_as_rotated_not_reflected_coordinates(self):
        raw = "ha:line.23 { x1=2mm; y1=1.005mm; x2=1.122mm; y2=1.2mm; thickness=0.14986mm; clearance=0mm; ha:flags { clearline=0; } ha:attributes { s44_net=TSC00_TD0N; s44_source=GUIDED; } }"
        self.assertEqual(
            t.edit_line(raw), ("TSC00_TD0N", (1005000, 2000000), (1200000, 1122000), 149860)
        )
        for bad in [
            raw.replace("GUIDED", "BRD"),
            raw.replace("0.14986", "0.14987"),
            raw.replace("TD0N", "INVALID"),
        ]:
            with self.assertRaises(ValueError):
                t.edit_line(bad)

    def test_peak_spans_signed_difference_of_only_the_new_paired_trunk(self):
        start = (1, 1)
        result = t.walk([(0, 0), (1, 0), (2, 0)], [(0, 1), (1, 1), (2, 1)], start)
        self.assertEqual(result["peak"], 0)
        self.assertEqual(result["profile"][-1], [2, 0])

    def test_markers_bound_to_drawn_polarity_and_sample_spacing(self):
        from ice44 import overlay

        p = {
            "id": "TSC00_TD0",
            "z": 5,
            "p": {"fit": "M0 2 3 2", "length": 4},
            "n": {"fit": "M0 1 3 1", "length": 4.4},
        }
        row = dict(
            z=5, profile=[[0, -0.4], [3, -0.4]], peak=0, path_mm=[4, 4.4], peak_p=[0, 2], peak_n=[0, 1]
        )
        overlay.sections(p, row)
        self.assertEqual(p["delta"]["profile"][1][1], -0.4)
        for bad in [
            dict(row, z=7),
            dict(row, peak=1),
            dict(row, peak_p=[0, 1]),
            dict(row, path_mm=[4.4, 4]),
            dict(row, profile=[[0, -0.4], [2, -0.4]]),
        ]:
            with self.assertRaises(ValueError):
                overlay.sections(p, bad)

    def test_profiles_reject_unrelated_file_before_loading(self):
        from pathlib import Path

        with self.assertRaises(ValueError):
            t.read(Path(__file__), "fake")
        with self.assertRaises(ValueError):
            t.read(Path(__file__), t.evidence("model12")["source"])
