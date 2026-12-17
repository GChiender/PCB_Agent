from itertools import combinations
import math
import random
import unittest

from ice44 import webs
from ice44.drillcheck import Hole
from ice44.reference import UNIT


def h(name, x, y=0, d=600, a=1, b=44, extent=0):
    return Hole(name, "1", x, y, d, a, b, extent)


class Webs(unittest.TestCase):
    def test_projected_crossing_and_shared_layer_are_distinct(self):
        top = h("A", 0, b=26)
        bottom = h("B", 300, a=27)
        third = h("C", 1000)
        result = webs.inspect([top, bottom, third], {})
        self.assertEqual(set(result["expanded"]), {("A", "B")})
        self.assertAlmostEqual(result["nominal"][("A", "B")], -300 * UNIT)
        self.assertEqual(result["closest"]["1"]["ids"], ["A", "C"])
        self.assertEqual(result["closest"]["27"]["ids"], ["B", "C"])
        with self.assertRaisesRegex(ValueError, "shared"):
            webs.inspect([top, h("B", 300, a=26)], {})
        with self.assertRaisesRegex(ValueError, "shared"):
            webs.inspect([top, h("B", 600, a=26)], {})

    def test_cut_only_changes_web_in_affected_layers(self):
        holes = [h("X", 0, b=26), h("Z", 1100, b=26)]
        result = webs.inspect(holes, {"X": (1200, 6, 26)})
        self.assertAlmostEqual(result["closest"]["5"]["gap_mm"], 500 * UNIT)
        self.assertAlmostEqual(result["closest"]["6"]["gap_mm"], 200 * UNIT)
        self.assertAlmostEqual(result["closest"]["26"]["gap_mm"], 200 * UNIT)
        self.assertNotIn("27", result["closest"])
        with self.assertRaises(ValueError):
            webs.inspect(holes, {"Z": (1200, 3, 44)})
        with self.assertRaises(ValueError):
            webs.inspect(holes, {"L": (800, 1, 22)})

    def test_slot_end_and_long_edge(self):
        slot = h("S", 0, 0, 1200, extent=1400)
        stats = webs.inspect([slot, h("E", 0, 2400), h("P", 1000, -925)], {})
        self.assertAlmostEqual(stats["closest"]["42"]["gap_mm"], 100 * UNIT)
        self.assertEqual(stats["closest"]["9"]["ids"], ["E", "S"])
        self.assertEqual(stats["tallies"]["slots"], 2)

    def test_enlargement_adds_only_one_projected_pair(self):
        holes = [h("V1", 0, b=26), h("V2", 820, a=27)]
        data = webs.inspect(holes, {"V1": (1200, 4, 26)})
        self.assertEqual(data["nominal"], {})
        self.assertAlmostEqual(data["expanded"][("V1", "V2")], -80 * UNIT)
        with self.assertRaisesRegex(ValueError, "shared"):
            webs.inspect([h("V1", 0, b=26), h("V2", 820, a=5)], {"V1": (1200, 4, 26)})

    def test_broad_phase_equals_exhaustive_even_for_unequal_sizes(self):
        rng = random.Random(621)
        holes = [
            h(
                str(i),
                rng.randint(0, 50000),
                rng.randint(0, 35000),
                rng.randint(400, 7100),
                extent=rng.choice((0, 1500)),
            )
            for i in range(280)
        ]
        expected = {
            tuple(sorted((a.key, b.key)))
            for a, b in combinations(holes, 2)
            if math.hypot(a.x - b.x, max(0, abs(a.y - b.y) - a.half_run - b.half_run))
            <= (a.diameter + b.diameter) / 2 + 1000
        }
        actual = [tuple(sorted((a.key, b.key))) for a, b, d in webs.near(holes, {}, 1000)]
        self.assertEqual(set(actual), expected)
        self.assertEqual(len(actual), len(expected))
        self.assertEqual(list(webs.near([h("A", 0), h("B", 1600)], {}, 1000))[0][2], 1600)

    def test_order_independent_gap_and_layer_proof(self):
        holes = [h("V1", 0, b=26), h("V2", 810, a=27)]
        sample = [
            dict(
                a="V2",
                b="V1",
                same_net=True,
                layers=[[1, 26], [27, 44]],
                gap_xy_mm=-0.02286,
                shared_layer=False,
            )
        ]
        data = webs.inspect(holes, {"V1": (1200, 4, 26)})
        self.assertEqual(webs.confirm(holes, sample, data["expanded"])["interface"], 1)
        for bad in [
            [],
            sample * 2,
            [dict(sample[0], layers=[[1, 25], [27, 44]])],
            [dict(sample[0], gap_xy_mm=-0.1)],
            [dict(sample[0], same_net=False)],
        ]:
            with self.assertRaises(ValueError):
                webs.confirm(holes, bad, data["expanded"])

    def test_different_net_uses_both_cuts_only_on_shared_layers(self):
        from dataclasses import replace

        holes = [h("A", 0), h("B", 1000), replace(h("C", 2400), net="2")]
        result = webs.inspect(holes, {"B": (1000, 1, 5), "C": (1000, 3, 7)})
        self.assertAlmostEqual(result["foreign"]["3"]["gap_mm"], 400 * UNIT)
        self.assertAlmostEqual(result["foreign"]["6"]["gap_mm"], 600 * UNIT)
        self.assertAlmostEqual(result["foreign"]["8"]["gap_mm"], 800 * UNIT)
        self.assertEqual(result["foreign"]["4"]["ids"], ["B", "C"])
        self.assertNotIn("8", result["cuts"])
        self.assertNotIn("1", webs.inspect([holes[0], replace(holes[1], net="0")], {})["foreign"])

    def test_all_slot_neighbors_independent_of_broad_phase_limit(self):
        slot = h("S", 0, 0, 1200, extent=1400)
        other = h("E", 0, 5400)
        result = webs.slot_webs([slot, other], {"E": (1200, 1, 20)})
        self.assertEqual(result["S"]["neighbor"], "E")
        self.assertAlmostEqual(result["S"]["nominal_mm"], 3100 * UNIT)
        self.assertAlmostEqual(result["S"]["bound_mm"], 2800 * UNIT)

    def test_bind_overlay_to_diameters_and_net_scope(self):
        data = dict(
            hash="R12",
            drillInfo=[["A", "P"], ["B", "G"]],
            barrels=[[0, 0, 1, 44, 0.2], [0.6, 0, 1, 44, 0.2]],
            recess={"A": dict(direction=[1, 12, 13], diameter=0.4)},
        )
        valid = {str(z): dict(ids=["B", "A"], gap_mm=0.3 if z <= 12 else 0.4) for z in range(1, 45)}
        proof = dict(
            source="R12",
            release="BLOCKED",
            closest=valid,
            foreign=valid,
            cuts={str(z): valid[str(z)] for z in range(1, 13)},
            manufacturing_signoff=False,
            axial_gap_mm=None,
        )
        webs.attach(data, proof)
        self.assertEqual(data["webs"]["foreign"]["1"]["gap_mm"], 0.3)
        for bad in (
            dict(proof, closest={}),
            dict(proof, source="R11"),
            dict(proof, cuts=valid),
            dict(proof, manufacturing_signoff=True),
        ):
            with self.assertRaises(ValueError):
                webs.attach(data, bad)
        data["barrels"][0][4] = 0.3
        with self.assertRaises(ValueError):
            webs.attach(data, proof)
