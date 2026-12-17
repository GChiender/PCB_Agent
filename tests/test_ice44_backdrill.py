import unittest
from ice44 import backdrill as bd


class ReverseLink(unittest.TestCase):
    def test_code_needs_direction_and_protected_signal(self):
        self.assertEqual(bd.bounds(1, 26, 21 * 256), (26, 6, 5))
        self.assertEqual(bd.bounds(1, 44, 39 * 256), (44, 6, 5))
        self.assertEqual(bd.bounds(1, 44, 4), (1, 4, 5))
        for x in (0, 1, 256, 260, 25 * 256, 26 * 256, -1, 65536):
            with self.assertRaises(ValueError):
                bd.bounds(1, 26, x)

    def test_graph_taps_must_stay_outside_projected_interval(self):
        self.assertEqual(bd.guard((26, 6, 5), {1, 5}, {1, 5}, {1, 5}), list(range(6, 27)))
        self.assertEqual(bd.guard((1, 4, 5), {5, 44}, {5, 44}, {5, 44}), list(range(1, 5)))
        for z, earlier, later, links in (
            ((26, 6, 5), {5}, {5, 6}, {5, 6}),
            ((26, 6, 5), {5}, {5}, {5, 6}),
            ((26, 6, 5), {4}, {4}, {4}),
            ((26, 6, 5), {5}, {5}, {1}),
            ((26, 5, 5), {5}, {5}, {5}),
            ((1, 4, 5), {5}, {5}, {1, 5}),
        ):
            with self.assertRaises(ValueError):
                bd.guard(z, earlier, later, links)

    def test_tables_require_unique_mnc_and_identifiable_units(self):
        names = {"TOP": 1, "L04_GND": 4, "L05_SIG": 5}
        row = dict(
            start="TOP",
            stop="L04_GND",
            must_not_cut="L05_SIG",
            quantity=2,
            size_mil=13,
            max_depth_mil=20.4,
            stub="-",
        )
        out = bd.charts([row], names)
        self.assertEqual(out[(1, 4, 5)]["max_depth_mil"], 20.4)
        for seq in [
            [row, row],
            [dict(row, stub="0")],
            [dict(row, quantity=0)],
            [dict(row, stop="TOP")],
            [dict(row, start="unknown")],
        ]:
            with self.assertRaises(ValueError):
                bd.charts(seq, names)

    def test_count_matching_requires_per_row_coverage(self):
        tables = {(1, 4, 5): dict(quantity=1), (26, 6, 5): dict(quantity=2)}
        self.assertTrue(bd.reconcile(tables, [(1, 4, 5), (26, 6, 5), (26, 6, 5)]))
        with self.assertRaises(ValueError):
            bd.reconcile(tables, [(1, 4, 5), (1, 4, 5), (26, 6, 5)])

    def test_projected_holes_never_silently_pass_as_manufacturable(self):
        cases = [dict(a="V1", b="V2", same_net=False, shared_layer=False, layers=[[1, 26], [27, 44]])]
        d = bd.pairing(cases, {"V1": {"tsc": True}})
        self.assertEqual((d["marked"], d["tsc"], d["different_net"], d["interface"]), (1, 1, 1, 1))
        with self.assertRaises(ValueError):
            bd.pairing([dict(cases[0], shared_layer=True)], {})


if __name__ == "__main__":
    unittest.main()
