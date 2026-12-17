import unittest
from importlib.util import find_spec
from ice44 import atlas


@unittest.skipUnless(find_spec("shapely"), "study polygons")
class Atlas(unittest.TestCase):
    def test_compact_encoding_keeps_each_window_and_negative_deltas(self):
        import shapely as sh

        box = sh.box(1.123456, 2.5, 369.7, 260.2).difference(sh.box(40, 50, 111.1, 120.3))
        raw = atlas.pack([(0, box), (1, sh.box(1, 1, 2, 2))])
        self.assertEqual((raw["count"], raw["voids"], raw["points"]), (2, 1, 12))
        a, b = atlas.decode(raw)
        self.assertEqual([a[0], b[0]], [0, 1])
        self.assertTrue(box.equals_exact(a[1], 1e-9))
        for key in ("voids", "count", "points"):
            with self.assertRaises(ValueError):
                atlas.decode(dict(raw, **{key: raw[key] + 1}))

    def test_cap_geometry_excludes_circular_mounts(self):
        self.assertEqual(atlas.drill(0, 0, 0.8, 0.8), [0, 0, 0.8, 0.8])
        with self.assertRaises(ValueError):
            atlas.drill(0.0, 0.0, 0.8, 0.45)


class R6Inspection(unittest.TestCase):
    def test_r6_cues_require_verified_mask_and_two_distinct_routes(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                atlas.extra([], {}, Path(d), Path(d))

    def test_r6_must_preserve_historical_modes_in_viewer(self):
        from ice44 import reference as ref

        from ice44 import ledger

        script = (ref.HERE / "reader/view.js").read_text()
        self.assertIn(script, (ref.HERE / "index.html").read_text())
        runs = ledger.read(ref.HERE / "evidence/viewer.json")["runs"]
        self.assertEqual(
            [r["mode"] for r in runs], ["R2", "R3F", "R5", "R6", "R7", "R8", "R9", "R10", "R11", "R12"]
        )
        for entry in runs:
            self.assertEqual((entry["modes"], entry["layers"], entry["covered_pairs"]), (3, 44, 1024))
            self.assertFalse(entry["errors"] or entry["external"])
        self.assertEqual(runs[3]["review_positions"], 52)
        self.assertEqual(runs[3]["map"]["alerts"], 6690)

    def test_retained_r6_view_payload_has_all_seven_margin_witnesses(self):
        import os
        from pathlib import Path
        from ice44 import ledger, reference as ref, view

        if not os.environ.get("S44_REVIEW"):
            self.skipTest("optional private viewer")
        file = Path(os.environ["S44_REVIEW"]) / "R6-h.html"
        self.assertEqual(
            ref.digest(file),
            ledger.read(ref.HERE / "evidence/deliverables.json")["items"]["viewer/R6-h.html"],
        )
        self.assertIn((ref.HERE / "reader/view.js").read_text(), file.read_text())
        d = view.unpack(file)
        self.assertEqual((d["mode"], len(d["layers"]), len(d["margins"])), ("R6", 44, 7))
        repair = d["margins"][0]
        self.assertEqual((repair["label"], repair["mate"]), ("TSC05_TD1N", "ME99.3"))
        self.assertLess(repair["before"], 0.0762)
        self.assertAlmostEqual(repair["after"], 0.582701969, 9)
