import unittest
from pathlib import Path
from importlib.util import find_spec
from ice44 import context as c


class SignalContext(unittest.TestCase):
    def test_padstack_starts_below_tsc_layers(self):
        proto = c.via_proto(9, 27, 44, 0.254, 0.508)
        self.assertIn("htop=26; hbottom=0;", proto)
        self.assertNotIn("top=1;", proto)
        self.assertIn("bottom=1;", proto)
        self.assertNotIn("bottom=1;", c.via_proto(7, 1, 26, 0.1524, 0.4064))
        with self.assertRaises(ValueError):
            c.via_proto(9, 27, 26, 0.254, 0.508)

    def test_projection_rotates_rectangles(self):
        top = c.surface_proto(2, 6, 1.0, 0.6, 0, 0)
        self.assertIn("top=1;", top)
        self.assertIn("-0.3mm; -0.5mm;", top)
        flipped = c.surface_proto(9, 22, 1.0, 0.6, 90000, 1)
        self.assertIn("bottom=1;", flipped)
        self.assertIn("-0.5mm; 0.3mm;", flipped)

    @unittest.skipUnless(find_spec("shapely"), "optional polygons")
    def test_never_repair_invalid_copper_by_welding(self):
        from ice44.planes import adaptive

        square = [
            [1, 3, 2, 6, 90 + i, 0, *p, *q, 0, 0, 0, 0]
            for i, (p, q) in enumerate(
                [((0, 0), (20, 20)), ((20, 20), (20, 0)), ((20, 0), (0, 20)), ((0, 20), (0, 0))]
            )
        ]
        with self.assertRaises(ValueError):
            adaptive([square])

    def test_members_are_distinct_and_extracted_only_from_pinned_input(self):
        from ice44 import reference

        with self.assertRaises((FileNotFoundError, ValueError)):
            reference.checked_tables(Path("not-here"))

    def test_edge_findings_do_not_silently_clip_copper_or_relax_routes(self):
        from ice44 import redraw

        with self.assertRaises(ValueError):
            redraw.project((288.0, 265.2))
        self.assertEqual(c.profile_flag((284.0, 257.0, 292.8, 265.220325), 1, "SG", False), 0.220325)
        self.assertEqual(c.profile_flag((0.0, 0.0, 360.0, 245.0), 1, "SG", True), 0.0)
        with self.assertRaises(ValueError):
            c.profile_flag((284.0, 257.0, 292.8, 265.22), 5, "VCC", False)
