import unittest
from math import pi
from tempfile import TemporaryDirectory
from pathlib import Path
from importlib.util import find_spec
from ice44 import body


class SolidAudit(unittest.TestCase):
    def test_slotted_void_length_in_area_and_clearance(self):
        p = body.Cut("slot", 5.0, 5.0, 1.0, 0.0, 0.5)
        self.assertAlmostEqual(p.area, pi + 2)
        self.assertEqual(len(p.axes()), 2)
        self.assertEqual(body.Cut("round", 4.0, 5.0, 1.0).axes(), [(4, 5, 1)])
        with self.assertRaises(ValueError):
            body.Cut("bad", 5.0, 5.0, 1.0, 1.0, 1.0)
        with self.assertRaises(ValueError):
            body.Cut("zero", 5.0, 5.0, 0.0)

    @unittest.skipUnless(find_spec("numpy"), "geometry extras")
    def test_corner_and_between_holes_are_checked_before_extrusion(self):
        checks = body.clearance(
            (10.0, 10.0, 2.0), [body.Cut("a", 5.0, 5.0, 1.0, 0.0, 0.5), body.Cut("b", 5.0, 8.0, 1.0)]
        )
        self.assertAlmostEqual(checks["between_mm"], 0.5)
        self.assertAlmostEqual(checks["edge_mm"], 1.0)
        for bad in [body.Cut("a", 5.0, 8.0, 1.6), body.Cut("a", 0.33, 0.33, 0.1)]:
            with self.assertRaises(ValueError):
                body.clearance((10.0, 10.0, 2.0), [bad, body.Cut("b", 5.0, 5.0, 1.0, 0.0, 0.5)])

    @unittest.skipUnless(find_spec("OCP"), "optional Open CASCADE")
    def test_roundtrip_accepts_only_the_right_axis_and_height(self):
        dims = (10.0, 10.0, 1.0)
        cuts = [body.Cut("h", 5.0, 2.0, 0.2), body.Cut("j", 6.0, 6.0, 0.5, 0.25)]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "exercise.step"
            body.emit(path, dims, cuts, 0.75)
            info = body.inspect(path, dims, cuts, 0.75)
            self.assertEqual(info["cylinder_axes"], 7)
            self.assertAlmostEqual(
                info["volume_mm3"], 0.75 * (100 - (4 - pi) - sum(p.area for p in cuts)), places=5
            )
            with self.assertRaises(ValueError):
                body.inspect(path, dims, [body.Cut("h", 5.0, 3.0, 0.2), cuts[1]], 0.75)
            with self.assertRaises(ValueError):
                body.inspect(path, dims, cuts, 0.76)
            with self.assertRaises(ValueError):
                body.emit(path, dims, cuts, 0.75)
