from importlib.util import find_spec
import unittest
from ice44 import launch


@unittest.skipUnless(find_spec("shapely") and find_spec("numpy"), "geometry extras")
class Apertures(unittest.TestCase):
    def test_equal_totals_cannot_hide_new_cutouts(self):
        import shapely as sh

        old = sh.box(0, 0, 2, 2)
        same = sh.box(0.03, 0, 2, 2.1)
        new = sh.box(0, 2, 2, 4)
        covers = sh.box(-5, -5, 5, 5) - sh.box(0.2, 0.2, 1, 1) - sh.box(0.2, 3, 1, 3.5)
        entries = launch.compare(old, same, covers)
        self.assertEqual(len(entries), 1)
        with self.assertRaises(ValueError):
            launch.compare(old, new, covers)
        with self.assertRaises(ValueError):
            launch.compare(old, sh.box(0, 0, 7, 2), covers)
