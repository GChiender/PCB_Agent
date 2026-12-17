import unittest

from ice44 import clocks

LEFT = " OUT0_P 3 R_SI5361_1_OUT0_P R582 1 2 0OHM SI5361_1_OUT0_P C2551 1 2 0.01UF TH6_TSC63_PLL0_REFCLKP 128F2<"
RIGHT = "101C11> TH6_TSC63_PLL0_REFCLKP DF100 TSC63_PLL0_REFCLKP"


class ReferenceClock(unittest.TestCase):
    def test_only_exact_source_and_sink_legends(self):
        row = clocks.parse(101, LEFT, RIGHT)
        self.assertEqual(row.driver, "U25")
        self.assertEqual(row.source, "3")
        self.assertEqual(row.target, "DF100")
        self.assertEqual(row.resistor, "R582")
        self.assertEqual(row.capacitor, "C2551")
        self.assertEqual(row.bank, 63)
        for a, b in [
            (LEFT.replace("0OHM", "33OHM"), RIGHT),
            (LEFT.replace("OUT0_P 3", "OUT0_N 3"), RIGHT),
            (LEFT, RIGHT.replace("REFCLKP", "REFCLKN")),
            (LEFT, RIGHT + " " + RIGHT),
        ]:
            with self.assertRaises(ValueError):
                clocks.parse(101, a, b)
        with self.assertRaises(ValueError):
            clocks.parse(104, LEFT, RIGHT)

    def test_ac_coupling_is_not_a_shortcut(self):
        row = clocks.parse(101, LEFT, RIGHT)
        ports = clocks.nodes([row])
        self.assertEqual(len(ports), 3)
        self.assertEqual(ports[row.names[0]], {("U25", "3"), ("R582", "1")})
        self.assertEqual(ports[row.names[1]], {("R582", "2"), ("C2551", "1")})
        self.assertEqual(ports[row.names[2]], {("C2551", "2"), ("U1", "DF100")})
        with self.assertRaises(ValueError):
            clocks.nodes([row, row])

    def test_export_must_check_clock_assignments_and_values(self):
        row = clocks.parse(101, LEFT, RIGHT)
        xml = """<export><components>
         <comp ref="U25"><value>SI5361_OUT</value></comp><comp ref="U1"><value>TH6C_PLL</value></comp>
         <comp ref="R582"><value>0R</value></comp><comp ref="C2551"><value>0.01uF</value></comp>
         </components><nets>
         <net name="/R_SI5361_1_OUT0_P"><node ref="U25" pin="3" pintype="output"/><node ref="R582" pin="1" pintype="passive"/></net>
         <net name="/SI5361_1_OUT0_P"><node ref="R582" pin="2" pintype="passive"/><node ref="C2551" pin="1" pintype="passive"/></net>
         <net name="/TH6_TSC63_PLL0_REFCLKP"><node ref="C2551" pin="2" pintype="passive"/><node ref="U1" pin="DF100" pintype="input"/></net>
        </nets></export>"""
        self.assertEqual(clocks.verify_xml(xml, [row]), 6)
        for bad in [
            xml.replace("DF100", "DF101"),
            xml.replace("0.01uF", "0.1uF"),
            xml.replace("output", "passive"),
        ]:
            with self.assertRaises(ValueError):
                clocks.verify_xml(bad, [row])

    def test_connection_drawing_is_on_grid_without_implicit_bypasses(self):
        row = clocks.parse(101, LEFT, RIGHT)
        block = clocks.link(row, 54)
        self.assertEqual(block.count("(wire "), 3)
        self.assertEqual(block.count('(label "'), 3)
        self.assertIn("R582", block)
        self.assertIn("C2551", block)
        self.assertIn("0.01uF", block)
        self.assertEqual(clocks.axis(16) - clocks.axis(0), 207)
        self.assertLess(clocks.axis(31), 420)
