import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from ice44 import refined


class Refined(unittest.TestCase):
    def test_must_not_use_unregistered_raw_thermal_reliefs(self):
        with TemporaryDirectory() as d:
            folder = Path(d)
            with self.assertRaises(ValueError):
                refined.run(folder, folder, folder, folder / "out", "no-editor")
            self.assertFalse((folder / "out").exists())

    def test_different_copper_diameters_keep_correct_face(self):
        def row(w):
            return (0, 1, 0, 0, 2, 900, 900, 2, w, w, 0, 0, 0)

        code = [row(12000)] + [row(11000)] * 42 + [row(10000)]
        out = refined.pin_proto(3, code, 1, 9000)
        # source bottom has its pin's first layer on the bottom
        self.assertRegex(out, r"dia=2.54mm; [^\n]*?top=1")
        self.assertRegex(out, r"dia=3.048mm; [^\n]*?bottom=1")
        self.assertIn("dia=2.794mm", out)
        with self.assertRaises(ValueError):
            refined.pin_proto(3, code[:1], 1, 9000)

    @unittest.skipUnless(find_spec("shapely"), "geometry")
    def test_plated_slot_has_two_round_ends_and_a_full_aperture(self):
        shape = refined.capsule((0.0, 0.0), 1.0, 2.0)
        self.assertEqual(shape.bounds, (-0.5, -1.0, 0.5, 1.0))
        self.assertAlmostEqual(shape.area, 1.785, places=2)

    def test_each_high_speed_lane_keeps_its_existing_intersections(self):
        example = {
            "source": [["TD", 6, "V9"]],
            "new_run": [],
            "guided": [["TD", 6, "V9"]],
            "added": [],
            "removed": [],
        }
        self.assertTrue(refined.retained(example))
        for field in ("new_run", "added", "removed"):
            self.assertFalse(refined.retained(dict(example, **{field: [["TD", 6, "V1"]]})))
        self.assertFalse(refined.retained(dict(example, guided=[])))
