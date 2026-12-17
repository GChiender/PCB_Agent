from unittest import TestCase

from ice44 import borecheck, body, drillcheck


def make(shape, change="", owner="V7"):
    return f"""ha:ps_proto_v6.0 {{ {shape} }}
ha:padstack_ref.3 {{ proto=0; x=1.25mm; y=3.5mm; rot=0; xmirror=0; smirror=0; ha:attributes {{ s44_id={owner}; {change} }} }}
ha:Cu01_TOP {{ lid=0;
"""


class BoreCheck(TestCase):
    def test_layer_order_diameter_and_coordinates_are_compared_per_hole(self):
        doc = make("hdia=0.254mm; hplated=1; htop=26; hbottom=0;")
        cuts = borecheck.parse(doc.splitlines())
        expect = drillcheck.Hole("V7", "SG", 3.5 / 0.000254, 1.25 / 0.000254, 1000, 27, 44)
        self.assertEqual(borecheck.compare(cuts, [expect])["max_center_mm"], 0.0)
        for other in ("htop=25", "hdia=0.2mm", "x=1.2mm", "rot=90"):
            old = next(
                k
                for k in ["htop=26", "hdia=0.254mm", "x=1.25mm", "rot=0"]
                if k.split("=")[0] == other.split("=")[0]
            )
            with self.assertRaises(ValueError):
                borecheck.compare(borecheck.parse(doc.replace(old, other).splitlines()), [expect])
        with self.assertRaises(ValueError):
            borecheck.parse((doc.replace("ha:Cu01_TOP { lid=0;", "") + doc.splitlines()[1]).splitlines())

    def test_slot_uses_mechanical_centerline_not_copper_pad(self):
        doc = make("""hdia=0mm; hplated=1; htop=0; hbottom=0; li:shape {
ha:ps_shape_v4 { ha:ps_line { x1=-0.1mm; y1=0mm; x2=0.1mm; y2=0mm; thickness=0.9mm; square=0; } ha:layer_mask { copper=1; } }
ha:ps_shape_v4 { ha:ps_line { x1=-0.508mm; y1=0mm; x2=0.508mm; y2=0mm; thickness=0.9906mm; square=0; } ha:layer_mask { mech=1; } } }""")
        h = borecheck.parse(doc.splitlines())["V7"]
        self.assertEqual(h, (3500000, 1250000, 990600, 1, 44, 508000, 1))
        for bad in ("x2=0.5mm", "square=1"):
            with self.assertRaises(ValueError):
                borecheck.parse(
                    doc.replace("x2=0.508mm" if bad.startswith("x2") else "square=0", bad).splitlines()
                )

    def test_profile_tolerance_is_separate_from_cylinder_comparison(self):
        from ice44 import redraw

        outline = [[(y, x) for x, y in ring] for ring in redraw.profiles()]
        cut = body.Cut("Outline", 8.45, 252.5, 2.65, 0.5)
        info = borecheck.contours(outline, (370, 265, 2), cut)
        self.assertEqual(info["pieces"], [132, 162])
        self.assertGreater(info["max_midpoint_mm"], 0.0001)
        self.assertLess(info["max_midpoint_mm"], 0.00062)
        # The BRD cutout uses its native grid. Preserve the failed sub-grid check.
        actual = body.Cut("Outline", 8.449945, 252.500003, 2.650109, 0.499999)
        measured = borecheck.contours(outline, (370.000022, 264.999978, 1.999996), actual)
        self.assertFalse(measured["vertices_within_0_1_um"])
        self.assertTrue(measured["rings"][0]["vertices_within_0_1_um"])
        self.assertAlmostEqual(measured["rings"][1]["max_vertex_mm"], 0.0001633985, 10)
        with self.assertRaises(ValueError):
            borecheck.contours(outline, (370, 265, 2), body.Cut("Outline", 8.452, 252.5, 2.65, 0.5))
        for pair in [
            outline[:1],
            [outline[0][1:], outline[1]],
            outline[::-1],
            [outline[0][:3] + [(0, 0)] + outline[0][4:], outline[1]],
        ]:
            with self.assertRaises(ValueError):
                borecheck.contours(pair, (370, 265, 2), cut)
