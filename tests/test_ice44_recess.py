from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from ice44 import recess


class RecessLinks(unittest.TestCase):
    def setUp(self):
        self.mark = {
            "word": 5376,
            "direction": [26, 6, 5],
            "span": [1, 26],
            "taps": [1, 5],
            "wire_layers": [5],
            "net": "CLK",
        }
        self.sample = [[6, "A10", 0.21], [10, "V11", 0.16]]
        self.board = {
            "mode": "R11",
            "barrels": [[1.0, 2.0, 1, 26, 0.1524, 0.4064], [1.25, 2.0, 27, 44, 0.254, 0.508]],
            "drillInfo": [["V1", "CLK"], ["V2", "SG"]],
        }

    def test_minimum_understood_as_condition_on_the_layer_only(self):
        value = recess.summary("V1", self.mark, self.sample)
        self.assertEqual(value["closest"], self.sample[1])
        self.assertAlmostEqual(value["diameter"], 0.3048)
        self.assertIsNone(recess.summary("V1", self.mark, [])["closest"])
        for bad in [
            [[5, "A2", 0.2]],
            [[27, "V1", 0.15]],
            [[8, "V1", 0.1]],
            [*self.sample, self.sample[1]],
            [[7, "A3", 0.26]],
        ]:
            with self.assertRaises(ValueError):
                recess.summary("V1", self.mark, bad)

    def test_duplicate_mark_and_unregistered_files(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "x"
            path.write_text("[]")
            with self.assertRaises(ValueError):
                recess.read(path, Path(root))

    def test_require_same_layer_map_and_same_owner(self):
        data = {"V1": recess.summary("V1", self.mark, self.sample)}
        data["V1"]["ray"] = dict(layer=10, other="V11", endpoints=[[1.1524, 2], [1.3124, 2]])
        pairs = [["V1", "V2", -0.0294]]
        recess.attach(self.board, data, pairs)
        self.assertEqual(self.board["expanded"], pairs)
        self.assertEqual(self.board["recess"]["V1"]["span"], [1, 26])
        for bad in (
            dict(self.board, mode="R9"),
            dict(self.board, drillInfo=[["V1", "X"], ["V2", "SG"]]),
        ):
            with self.assertRaises(ValueError):
                recess.attach(bad, data, pairs)
        for bad in ([["V1", "V2", -0.00012]], [["V1", "V1", -0.001]]):
            with self.assertRaises(ValueError):
                recess.attach(self.board, data, bad)

    def test_visible_ray_is_the_actual_radial_measurement(self):
        row = {"closest": [12, "A2", 0.125], "diameter": 0.3048}
        probe = {"layer": 12, "other": "A2", "endpoints": [[0.1524, 0], [0.2774, 0]]}
        self.assertTrue(recess.verify_ray(row, probe, [0, 0]))
        for diff in [
            dict(probe, layer=11),
            dict(probe, other="A1"),
            dict(probe, endpoints=[[0.1524, 0], [0.1524, 0.125]]),
        ]:
            with self.assertRaises(ValueError):
                recess.verify_ray(row, diff, [0, 0])

    def test_explicit_window_bound_by_mark_direction_with_no_measured_depth(self):
        items = {"V7": {"direction": [26, 8, 7]}}
        record = dict(
            measured_mm=None,
            release="BLOCKED",
            machining_approved=False,
            marks="observation",
            entries=[
                dict(
                    layers=[26, 8, 7],
                    quantity=1,
                    tsc=0,
                    text_object=11,
                    nominal_mil=4,
                    tolerance_mil=2,
                    window_mm=[0.0508, 0.1524],
                    measured_mm=None,
                )
            ],
        )
        recess.assign_notes(items, record, "observation")
        self.assertEqual(items["V7"]["requirement"]["text_object"], 11)
        self.assertEqual(items["V7"]["requirement"]["nominal_mil"], 4)
        for bad in (
            dict(record, release="OK"),
            dict(record, marks="other"),
            dict(record, measured_mm=0.06),
            dict(record, entries=[]),
            dict(record, entries=[dict(record["entries"][0], quantity=2)]),
            dict(record, entries=[dict(record["entries"][0], window_mm=[0.0508, 0.3048])]),
        ):
            with self.assertRaises(ValueError):
                recess.assign_notes({"V7": {"direction": [26, 8, 7]}}, bad, "observation")
