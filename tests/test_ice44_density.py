from importlib.util import find_spec
from shutil import which
import unittest

from ice44 import density


@unittest.skipUnless(
    which("g++") and find_spec("shapely") and find_spec("numpy"), "needs the study environment"
)
class CopperCoverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = density.engine()

    def test_union_removes_voids_and_drills_and_never_counts_disabled_rings(self):
        import shapely as sh

        frame = sh.box(0, 0, 20, 10) - sh.box(8, 2, 9, 8)
        positive = [sh.box(0, 0, 6, 10), sh.box(4, 0, 14, 10) - sh.box(10, 3, 11, 5)]
        disabled = [sh.box(13, 0, 16, 10)]
        drill = [sh.box(13, 0, 15, 2), sh.box(8, 4, 9, 5)]
        # Total board 194, live copper before drilling 132, masked additional copper after drilling 18.
        for swap in (0, 1):
            data = density.measure(
                self.worker, [frame], positive, drill, disabled, nx=2, ny=1, step=0.05, swap=swap
            )
            self.assertEqual(data.shape, (1, 2, 7))
            for got, want in zip(data.sum(axis=(0, 1)), [194, 4, 132, 130, 18, 20, 6]):
                self.assertAlmostEqual(got, want)
            self.assertAlmostEqual(data[0, 0, 3], 94)
            self.assertAlmostEqual(data[0, 1, 3], 36)

    def test_against_exact_polygon_union_on_tapered_trace_and_oval_bores(self):
        import shapely as sh

        outline = sh.box(1, 1, 28, 17).buffer(0.8)
        tracks = [
            sh.Polygon([(5, 3), (23, 12), (12, 13)]),
            sh.LineString([(2, 10), (18, 7), (23, 9)]).buffer(0.82),
        ]
        negative = [sh.Point(6, 4).buffer(0.65), sh.LineString([(15, 8), (17, 8)]).buffer(0.82)]
        hole = sh.union_all(negative)
        copper = sh.union_all(tracks)
        expected = ((copper - hole) & outline).area
        for swap in (0, 1):
            ans = density.measure(self.worker, [outline], tracks, negative, [], 3, 2, 0.0025, swap)
            self.assertAlmostEqual(ans[:, :, 3].sum(), expected, delta=0.002)
            self.assertAlmostEqual(ans[:, :, 1].sum(), hole.area, delta=0.002)
            self.assertTrue((ans[:, :, 0] >= ans[:, :, 3]).all())

    def test_invalid_polygon_or_incompatible_pitch_is_rejected(self):
        import shapely as sh

        sq = sh.box(0, 0, 9, 9)
        for bad in (sh.Point(1, 1), sh.Polygon([(0, 0), (5, 5), (5, 0), (0, 5)]), sh.Polygon()):
            with self.assertRaises(ValueError):
                density.measure(self.worker, [sq], [bad], [], [], 1, 1, 0.1, 1)
        for step in (-0.1, 0, 0.032, 0.000000001, float("nan")):
            with self.assertRaises(ValueError):
                density.measure(self.worker, [sq], [sq], [], [], 1, 1, step, 1)

    def test_summary_tracks_the_removed_area_instead_of_assuming_a_full_disk(self):
        import numpy as np

        a = np.array([[[40, 6, 23, 18, 2, 7, 0], [20, 0, 10, 10, 0, 0, 0]]], float)
        b = a.copy()
        b[0, 0, 3] -= 0.0002
        stats, tile = density.assess(3, 60, 6, a, b)
        self.assertAlmostEqual(stats["percent"], 100 * 28 / 60, places=5)
        self.assertAlmostEqual(stats["previous_pct"], 50)
        self.assertAlmostEqual(stats["lost_area_mm2"], 2)
        self.assertEqual(tile, [[45, 50]])
        for key in (0, 1, 2, 3, 4):
            bad = a.copy()
            bad[0, 0, key] += 100
            with self.assertRaises(ValueError):
                density.assess(3, 60, 6, a, bad)
        with self.assertRaises(ValueError):
            density.assess(2, 60, 6, a, b)


class BoardMaps(unittest.TestCase):
    def test_no_drift_in_scope_or_cell_count(self):
        from ice44 import masks
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import json
        from ice44 import reference as ref

        proof = masks.facts("runtime12")
        case = dict(
            source=proof["source"],
            layers={str(n): dict(layer=n, percent=30, previous_pct=31) for n in range(1, 45)},
            tile_grid=[37, 27],
            model=proof["model"],
            release="BLOCKED",
            measured=False,
            drill_faces=proof["drill_faces"],
            copper_faces=proof["copper_faces"],
            process_copper=False,
        )
        data = {k: [[30] * 37 for i in range(27)] for k in case["layers"]}
        with TemporaryDirectory() as root:
            path = Path(root) / "tiles.json"
            path.write_text(json.dumps(data))
            case["tiles"] = ref.digest(path)
            self.assertEqual(density.load(path, case)["grid"]["37"][25][30], 30)
            for bad in (
                dict(case, measured=True),
                dict(case, release="OK"),
                dict(case, tiles="x"),
                dict(case, model="S44-R11"),
                dict(case, drill_faces=0),
            ):
                with self.assertRaises(ValueError):
                    density.load(path, bad)
            data["14"][7][4] = 101
            path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                density.load(path, dict(case, tiles=ref.digest(path)))
            del data["14"]
            path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                density.load(path, dict(case, tiles=ref.digest(path)))
