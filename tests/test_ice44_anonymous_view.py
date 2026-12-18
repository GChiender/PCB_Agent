"""Native pads, vias and copper in the indexed S44 review."""

from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ice44 import reference as ref
from ice44.tools import anonymous as anon, anonymous_view as viewer


class AnonymousBrowser(unittest.TestCase):
    def test_pad_shapes_are_transposed_once_and_keep_nonrectangular_vertices(self):
        row = dict(side=1, point=[2000, 3000])
        a = dict(s44_pin="P1", x="0.003mm", y="0.002mm")
        info = [("hdia", 0)]
        body = (("top", "copper"), "ps_poly", [0, 0, -19, 14, 8, 21, 19, 17])
        shape = viewer.land(row, a, (info, [body]))
        self.assertEqual(shape, dict(polygon=[[0, 0], [14, -19], [21, 8], [17, 19]]))
        for changed in (dict(a, x="0.004mm"), dict(a, rot="90"), dict(a, xmirror="1")):
            with self.assertRaises(ValueError):
                viewer.land(row, changed, (info, [body]))
        with self.assertRaises(ValueError):
            viewer.land(dict(row, side=44), a, (info, [body]))

    def test_copper_and_hole_have_independent_bounds(self):
        v = dict(key="V3", xy=[2000, 3000], source_drill_nm=150000)
        row = dict(side=44, via=v, objects={"V3": [27, 44]})
        a = dict(x="0.003mm", y="0.002mm", s44_id="V3")
        info = dict(hdia=150000, htop=26, hbottom=0, hplated=1)
        circle = (("top", "copper"), "ps_circ", {"x": 0, "y": 0, "dia": 300000})
        self.assertEqual(viewer.ring(row, a, (info, [circle]), {29}), dict(dia=300000, omitted=[29]))
        for bad in (dict(info, hdia=300001), dict(info, hplated=0), dict(info, htop=0)):
            with self.assertRaises(ValueError):
                viewer.ring(row, a, (bad, [circle]), set())
        for wrong in ({44}, {20}):
            with self.assertRaises(ValueError):
                viewer.ring(row, a, (info, [circle]), wrong)

    @unittest.skipUnless(os.getenv("S44_PORTABLE"), "private geometry")
    def test_full_source_readback_and_portable_html(self):
        root = Path(os.environ["S44_PORTABLE"])
        model = root / "Windows/S44-R12.lht"
        raw = anon.reopen(root / anon.FILENAME)
        sheet = viewer.geometry(model, raw)
        self.assertEqual(len(sheet), 655)
        self.assertEqual(
            Counter("dia" in item["pad"] for item in sheet.values()), {True: 455, False: 200}
        )
        self.assertEqual(sum("ring" in p for p in sheet.values()), 356)
        self.assertEqual(
            sheet["ANON_72407"], dict(pad=dict(dia=499872), ring=dict(dia=406400, omitted=[]))
        )
        with TemporaryDirectory() as name:
            dest = Path(name) / viewer.NAME
            data = viewer.write(raw, sheet, dest)
            self.assertEqual(data["index_keys"], 3276)
            self.assertEqual(data["polygons"], 845)
            self.assertEqual(viewer.verify(dest, raw), data)
            self.assertEqual(data, json.loads((ref.HERE / "evidence/anonymous_view.json").read_bytes()))
            with self.assertRaises(FileExistsError):
                viewer.write(raw, sheet, dest)
            dest.write_bytes(dest.read_bytes().replace(b"TS_PLL_TESTOUT_N_RM4", b"unrelated"))
            with self.assertRaises(ValueError):
                viewer.verify(dest, raw)
            wrong = deepcopy(raw)
            wrong["terminals"]["ANON_72407"]["point"][0] += 1
            with self.assertRaises(ValueError):
                viewer.geometry(model, wrong)
            with self.assertRaises(ValueError):
                viewer.geometry(dest, raw)

    @unittest.skipUnless(os.getenv("S44_PORTABLE"), "private geometry")
    def test_measure_drawn_copper_and_holes_independently(self):
        try:
            import shapely
        except ImportError:
            self.skipTest("needs shapely")
        self.assertTrue(shapely.__version__)
        root = Path(os.environ["S44_PORTABLE"])
        raw = anon.reopen(root / anon.FILENAME)
        shapes = viewer.geometry(root / "Windows/S44-R12.lht", raw)
        result = viewer.measure(raw, shapes)
        self.assertEqual(result["edges"], 464)
        self.assertEqual(result["regions"], 845)
        self.assertEqual(result["smallest"]["objects"], ["V1081433", "W1410991"])
        self.assertAlmostEqual(result["smallest"]["overlap_mm2"], 0.01677975, places=7)
        changed = deepcopy(raw)
        changed["terminals"]["ANON_72407"]["edges"].pop()
        with self.assertRaises(ValueError):
            viewer.measure(changed, shapes)
        changed = deepcopy(raw)
        changed["regions"]["A1328295"]["rings"].pop()
        with self.assertRaises(ValueError):
            viewer.measure(changed, shapes)
