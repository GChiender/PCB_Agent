from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from ice44 import revision


class PhysicalPatch(unittest.TestCase):
    @unittest.skipUnless(find_spec("shapely"), "practice geometry")
    def test_boundary_hole_keeps_copper_on_one_side_and_removes_overlap(self):
        import shapely as sh

        region = sh.box(0.0, 0.0, 4.0, 4.0)
        new, audit = revision.modify(region, 0.0, 1.0, 2, 0.4318, 0.4318, 0.6858, 0.6858)
        self.assertGreaterEqual(audit["after_gap_mm"], 0.0762)
        self.assertEqual(audit["before_gap_mm"], 0.0)
        self.assertTrue(new.within(region))
        self.assertGreater(new.area, 15.8)
        self.assertFalse(new.contains(sh.Point(0.10, 1.0)))

    @unittest.skipUnless(find_spec("shapely"), "practice geometry")
    def test_too_small_antipad_requires_explicit_local_proposal(self):
        import shapely as sh

        plane = sh.box(0, 0, 10, 10)
        _, audit = revision.modify(plane, 3.0, 4.0, 12, 1.6, 2.7, 1.57, 2.59)
        self.assertEqual(audit["basis"], "study enlargement")
        self.assertGreater(audit["after_gap_mm"], 0.1)
        with self.assertRaises(ValueError):
            revision.modify(plane, -1.0, 2.0, 2, 0.5, 0.5, 0.7, 0.7)

    def test_reject_disconnected_copper_proposal_without_verified_graph(self):
        with TemporaryDirectory() as d:
            folder = Path(d)
            with self.assertRaises(ValueError):
                revision.prepare(folder, folder, folder, folder / "out")
            self.assertFalse((folder / "out").exists())
