import unittest
from ice44 import core, powerdraw


class TestCoreDrawing(unittest.TestCase):
    def test_stack_all_parallel_pins_on_buses_at_different_coordinates(self):
        pins = powerdraw.stage()
        self.assertEqual(len(pins), 25)
        self.assertEqual(len({(x, y) for x, y, _, _ in pins}), 25)
        self.assertEqual({n for x, y, n, s in pins if s == "SW"}, set(range(10, 18)))
        self.assertEqual({n for x, y, n, s in pins if s == "VIN"}, {2, 3, 4, 23, 24, 25})
        self.assertEqual({n for x, y, n, s in pins if s == "SG"}, {6, 7, 8, 9, 18, 19, 20, 21, 22, 33})
        self.assertEqual(
            {n for _, _, n, _ in pins},
            {6, 7, 8, 9, 18, 19, 20, 21, 22, 33, 2, 3, 4, 23, 24, 25, 28, *range(10, 18)},
        )

    def test_local_projection_rejects_second_sheet_reuse_or_silent_pin_swap(self):
        wanted = {"SG": {"R1.2", "PU1.3"}, "SW": {"PU1.2", "C1.1"}}
        xml = b"""<export><nets>
        <net name="SG"><node ref="R1" pin="2"/><node ref="PU1" pin="3"/></net>
        <net name="/Power01/SW"><node ref="PU1" pin="2"/><node ref="C1" pin="1"/></net></nets></export>"""
        self.assertEqual(powerdraw.verify(xml, wanted), 4)
        for wrong in (
            xml.replace(b'PU1" pin="3', b'PU1" pin="4'),
            xml.replace(b'pin="1"/>', b'pin="1"/><node ref="C1" pin="1"/>'),
            xml.replace(b"</nets>", b'<net name="/Power02/SW"/></nets>'),
            xml.replace(b"/Power01/", b"/Other/"),
            xml.replace(b"SW", b"SW2"),
        ):
            with self.assertRaises(ValueError):
                powerdraw.verify(wrong, wanted)

    def test_choke_winding_sequence_in_schematic(self):
        b = core.Branch(
            "1B",
            "14",
            "PR3026",
            "PU3036",
            "PL3053",
            "C3316",
            "R3028",
            "VDD_CORE_S_16A1B",
            "VDD_CORE_S_1B3B",
        )
        cell = powerdraw.arm(b, "Power01", 50)
        self.assertIn("XP0R8V_TH6_VDDC_PWM1_B", cell)
        self.assertEqual(cell.count("(dnp yes)"), 2)
        self.assertIn("VDD_CORE_S_16A1B", cell)
        self.assertIn("VDD_CORE_S_1B3B", cell)
        self.assertIn("XP12R0V_XP0R8V_TH6_VDDC_VIN_1", cell)
        self.assertNotIn("XP12R0V_XP0R8V_TH6_VDDC_VIN_0", cell)

    def test_do_not_let_excluded_parts_become_an_assembly_list(self):
        xml = b'<export><components><comp ref="R1"><property name="exclude_from_board"/><property name="exclude_from_bom"/><property name="dnp"/></comp></components></export>'
        self.assertEqual(powerdraw.flags(xml, {"R1"}, {"R1"}), 1)
        for broken in (b"dnp", b"exclude_from_bom", b"exclude_from_board", b"R1"):
            with self.assertRaises(ValueError):
                powerdraw.flags(xml.replace(broken, b"x"), {"R1"}, {"R1"})

    def test_exchange_only_two_selected_link_labels(self):
        a = powerdraw.label("16A", core.PREFIX + "16A1B", 403, 42)
        b = powerdraw.label("16B", core.LAST, 403, 76)
        c = powerdraw.label("1B", core.PREFIX + "16A1B", 334, 5, left=True)
        text = powerdraw.permute(a + b + c)
        self.assertEqual(text, a.replace("16A1B", "16BLC") + b.replace("16BLC", "16A1B") + c)
        with self.assertRaises(ValueError):
            powerdraw.permute(a + a + b + c)
