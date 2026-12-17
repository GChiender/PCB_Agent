import unittest

from ice44 import roundtrip as rt


class RoundTrip(unittest.TestCase):
    def test_roundtrip_normalizes_units_but_includes_group_and_polarity(self):
        source = (
            "ha:Cu05_SIG {\nha:line.511 { x1=2.54mm; y1=1mm; x2=2.6mm; y2=1mm; "
            "thickness=0.127mm; ha:attributes { s44_net=TSC00_TD0P; s44_source=GUIDED; } }\n"
        )
        saved = """ha:Cu05_SIG {
ha:line.511 {
 x1=100mil; y1=1.0mm; x2=2.6mm; y2=1mm; thickness=5mil; clearance=0.0;
 ha:attributes {
  s44_source=GUIDED
  s44_net=TSC00_TD0P
 }
}
"""
        result = rt.fingerprint(source.splitlines(), False)
        self.assertEqual(result, rt.fingerprint(saved.splitlines(), True))
        for left, right in [("05_", "06_"), ("0P", "0N"), ("2.6mm", "2.600001mm")]:
            self.assertNotEqual(result, rt.fingerprint(saved.replace(left, right).splitlines(), True))

    def test_hole_shape_order_and_parent_region(self):
        shell = "ta:contour { { 1mm; 2mm } { 1mm; 4mm } { 5mm; 4mm } }"
        inner = "ta:contour { { 1.5mm; 3mm } { 2mm; 3.5mm } { 2mm; 3mm } }"
        line = (
            "ha:polygon.100 { li:geometry { " + shell + " " + inner + " } "
            "ha:attributes { s44_net=SG; s44_region=R301; } }"
        )
        layer = "ha:Cu22_SIG {"
        src = rt.fingerprint([layer, line], False)
        self.assertEqual(src["counts"]["vertices"], 6)
        self.assertEqual(src["counts"]["windows"], 1)
        mutated = line.replace("3.5mm", "3.501mm")
        self.assertNotEqual(src, rt.fingerprint([layer, mutated], False))
        self.assertNotEqual(src, rt.fingerprint([layer, line.replace("R301", "R302")], False))

    def test_component_frame_is_not_copper(self):
        saved = """ha:line.30734 {
          x1=3.88in; y1=8.22in; x2=3.88in; y2=209mm; thickness=0.1mm;
          ha:attributes {
            subc-role=y
          }
         }
        ha:subc.30741 {
         ha:attributes {
           s44_part=C65766
         }
        }
        """
        self.assertEqual(rt.fingerprint(saved.splitlines(), True)["counts"], {})


class DeviceShapes(unittest.TestCase):
    def test_prototype_binds_local_slot_dimensions_and_layer_masks_to_component(self):
        from ice44 import lands

        t = lands.slot(1, (3900, 7900), (5500, 9500), 0)
        board = "ha:subc.460 {\n" + t + "\n"
        shapes = rt.prototypes(board.splitlines())
        self.assertIn(("460", "1"), shapes)
        self.assertEqual(
            shapes, rt.prototypes(["ha:subc.460 {", "li:padstack_prototypes { " + t + " }"])
        )
        self.assertEqual(shapes, rt.prototypes(board.replace("0.9906mm", "39mil").splitlines()))
        self.assertNotEqual(shapes, rt.prototypes(board.replace("0.9906mm", "38mil").splitlines()))
        self.assertNotEqual(shapes, rt.prototypes(board.replace("bottom=1", "top=1").splitlines()))
        with self.assertRaises(ValueError):
            rt.prototypes((board + t).splitlines())
        with self.assertRaises(ValueError):
            rt.prototypes(board[:-4].splitlines())

    def test_custom_recess_must_survive_editor(self):
        from ice44 import context

        t = context.prototype(2, ["bottom"], "li:ps_poly { 0; 0; 1mm; 0; 0; 1mm; }")
        self.assertNotEqual(rt.prototypes([t]), rt.prototypes([t.replace("1mm", "2mm")]))
