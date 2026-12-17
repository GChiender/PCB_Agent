import unittest
from ice44 import widen, guided


class Widen(unittest.TestCase):
    line = "ha:line.18 { x1=0mm; y1=1mm; x2=3mm; y2=4mm; thickness=0.0762mm; clearance=0mm; ha:attributes { s44_net=A; s44_source=BRD; } }\n"
    deck = ["ha:meta { title={S44-R8 | training} }\n", "ha:Cu28_L28_SIG11 { li:objects {\n", line]

    def test_only_whitelisted_width_changes(self):
        changes = {18: (28, 76200, "A")}
        output = list(widen.apply(self.deck, changes))
        self.assertIn("S44-R9 |", output[0])
        self.assertEqual(output[2], self.line.replace("0.0762", "0.1143").replace("=BRD", "=WIDTH9"))
        self.assertEqual(guided.RULES["min_wid"], 0.11)
        self.assertEqual(changes, {18: (28, 76200, "A")})
        for change in (
            {},
            {18: (27, 76200, "A")},
            {18: (28, 76200, "B")},
            {18: (28, 88900, "A")},
            {19: (28, 76200, "A")},
        ):
            with self.assertRaises(ValueError):
                list(widen.apply(self.deck, change))
        for bad in [
            self.deck[1:],
            self.deck + [self.line],
            self.deck[:2] + [self.line.replace("BRD", "GUIDED")],
        ]:
            with self.assertRaises(ValueError):
                list(widen.apply(bad, changes))

    def test_changing_a_path_preserves_coordinates_and_normal_widths(self):
        a = [(0.0, 0.0), (2.0, 0.0)]
        b = [(2.0, 0.0), (2.0, 2.0)]
        self.assertEqual(widen.profile([(a, 0.0762), (b, 0.23)]), [(a, 0.1143), (b, 0.23)])
        for routes in [[], [(a, 0.2)], [(a, 0.04)], [(b, 0.08)]]:
            with self.assertRaises(ValueError):
                widen.profile(routes)

    def test_cannot_inherit_approval_by_omitting_one_entry(self):
        rows = ["18\t100\t77\t28\t1\t2\t76200\tA", "19\t100\t77\t28\t2\t2\t76200\tA"]
        ids, chains = widen.selected(rows)
        self.assertEqual(ids, {18: (28, 76200, "A"), 19: (28, 76200, "A")})
        self.assertEqual(chains, {"W77": (28, "A")})
        for label in ("TH6_PCIE_INTR_L", "TH6_PCIE_PERST_L", "TH6_PCIE_WAKE_L"):
            self.assertEqual(
                widen.selected(
                    [r.replace("A", label).replace("28", "42").replace("76200", "88900") for r in rows]
                )[1],
                {"W77": (42, label)},
            )
        for label in ("TH6_PCIE_TXP_0", "TH6_PCIE_TXN_0", "C_TH6_PCIE_UNUSED"):
            with self.assertRaises(ValueError):
                widen.selected([r.replace("A", label) for r in rows])
        for bad in [
            rows[:1],
            rows + rows,
            [rows[0], rows[1].replace("28", "42")],
            [r.replace("A", "TSC00_TD0P") for r in rows],
        ]:
            with self.assertRaises(ValueError):
                widen.selected(bad)
