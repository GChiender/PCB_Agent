import unittest
from ice44 import redraw as r


class Physical(unittest.TestCase):
    def test_drill_reaches_26_only(self):
        p = r.blind(0, 0.1524, 0.4064)
        self.assertIn("hbottom=18;", p)
        self.assertIn("htop=0;", p)
        self.assertIn("hdia=0.1524mm;", p)
        self.assertNotIn("bottom=1; ", p)
        self.assertIn("intern=1;", p)
        self.assertIn("top=1;", p)

    def test_clockwise_lab_axes_must_not_mirror_a_bga(self):
        self.assertEqual(r.project((0, 0)), (0, 0))
        self.assertEqual(r.project((370, 265)), (265, 370))
        self.assertEqual(r.project((1, 2)), (2, 1))
        self.assertEqual(r.project((185, 132.5)), (132.5, 185.0))
        with self.assertRaises(ValueError):
            r.project((-1.0, 15.0))

    def test_connected_paths_are_ordered_from_U1_not_object_id(self):
        pins = [
            [1, 99, 4, "J23.C1", 900, 900, 1100, 1100, 0],
            [4, 98, 4, "U1.B2", -100, -100, 100, 100, 0],
        ]
        result = r.ports({"pins": pins, "pads": ["U1.B2", "J23.C1"]})
        self.assertEqual(result[0][0], "U1.B2")
        self.assertEqual(result[1][1], (0.254, 0.254))
        with self.assertRaises(ValueError):
            r.ports({"pins": pins, "pads": ["U1.B2", "J23.C2"]})


class Stack(unittest.TestCase):
    def test_empty_layers_are_preserved_without_phantom_bottom_copper(self):
        layers = [f"Cu{i:02}_SMB" for i in range(1, 45)]
        rows = ["tEDAx v1", "begin stackup v1 -"]
        data = []
        for i, layer in enumerate(layers, 1):
            side = "top" if i == 1 else "bottom" if i == 44 else "inner"
            if i > 1:
                rows.append(f" layer sep{i - 1} inner insulator")
            rows.append(f" layer {layer} {side} copper")
            empty = "no" if i <= 26 else "yes"
            data.append(" name={" + layer + "}\n empty=" + empty)
        text = "\n".join(data + [" physical_copper_layers=26"])
        physical = "\n".join(rows + ["end stackup"])
        self.assertEqual(r.read_stack(text, physical, layers), 44)
        for bad in (
            text.replace("26_SMB", "36_SMB"),
            text.replace("=26", "=27"),
            text.replace("44_SMB}\n empty=yes", "44_SMB}\n empty=no"),
        ):
            with self.assertRaises(ValueError):
                r.read_stack(bad, physical, layers)
        with self.assertRaises(ValueError):
            r.read_stack(text, physical.replace("L", "M").replace("Cu44_SMB", "Cu44_SMF"), layers)
