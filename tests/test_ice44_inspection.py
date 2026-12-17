import unittest
from ice44 import inspection as ix


class ViaCatalog(unittest.TestCase):
    def test_via_identity_is_bound_to_coordinates_layers_and_order(self):
        rows = [
            ["V1", "90", "abc", "10000", "20000", "1", "26", "500", "1500", "5,7"],
            ["V2", "91", "xyz", "5000", "6000", "27", "44", "1000", "2000", ""],
        ]
        known = [(2.54, 5.08, 1, 26, 0.127, 0.381), (1.27, 1.524, 27, 44, 0.254, 0.508)]
        nets = {"90": "SG", "91": "VCC"}
        found = ix.catalog(known, rows, nets)
        self.assertEqual(found, [["V1", "SG", "abc", [5, 7]], ["V2", "VCC", "xyz", []]])
        for bad in (
            rows[::-1],
            rows[:1],
            [rows[0], ["V1", *rows[1][1:]]],
            [[*rows[0][:-1], "27"], rows[1]],
        ):
            with self.assertRaises(ValueError):
                ix.catalog(known, bad, nets)

    def test_projection_pair_has_to_be_on_disjoint_layers(self):
        lookup = {"V1": (1, 26), "V2": (27, 44)}
        pair = dict(a="V1", b="V2", layers=[[1, 26], [27, 44]], shared_layer=False)
        self.assertEqual(ix.projected(lookup, [pair]), {"V1": ["V2"], "V2": ["V1"]})
        for wrong in (
            [pair, pair],
            [dict(pair, layers=[[1, 2], [27, 44]])],
            [dict(pair, shared_layer=True)],
        ):
            with self.assertRaises(ValueError):
                ix.projected(lookup, wrong)
        with self.assertRaises(ValueError):
            ix.projected({"V1": (1, 27), "V2": (27, 44)}, [dict(pair, layers=[[1, 27], [27, 44]])])

    def test_net_and_return_drills_are_distinct(self):
        route = dict(
            label="TSC00_TD0P", via_a=1, via_b=2, sg_a=3, sg_b=4, asic="U1.EG113", contact="J17.A2"
        )
        record = dict(net=route["label"], a=route["asic"], b=route["contact"])
        known = {"V1": record["net"], "V2": record["net"], "V3": "SG", "V4": "SG"}
        self.assertEqual(ix.launches(record, route, known), ["V1", "V2", "V3", "V4"])
        for bad in [dict(route, sg_a=4), dict(route, via_b=4), dict(route, contact="J17.A3")]:
            with self.assertRaises(ValueError):
                ix.launches(record, bad, known)
