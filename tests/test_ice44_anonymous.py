"""Distinguish copper without a terminal from a port with a single label."""

from copy import deepcopy
import os
from pathlib import Path
import unittest

from ice44.tools import anonymous as review


class Components(unittest.TestCase):
    def test_all_objects_must_reach_the_one_pad_on_a_common_layer(self):
        parts = {"P2": [1, 1], "V3": [1, 26], "W4": [1, 1]}
        for edges, form in [([], "P"), ([["P2", "W4", 1]], "PW"), ([["P2", "V3", 1]], "PV")]:
            items = {k: v for k, v in parts.items() if k[0] in form}
            self.assertEqual(review.contact_form(items, edges), form)
        full = [["P2", "W4", 1], ["V3", "W4", 1]]
        self.assertEqual(review.contact_form(parts, full), "PVW")
        for bad in [full[:-1], full + [full[0]], full + [["V3", "P2", 9]], [["V3", "other", 1]]]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                review.contact_form(parts, bad)
        for bad in [dict(parts, P5=[1, 1]), {"A77": [3, 3]}, {"P2": [44, 1]}, {"P2": [0, 0]}]:
            with self.assertRaises(ValueError):
                review.contact_form(bad, [])

    def test_area_in_integer_nanometres_excludes_holes_and_is_winding_independent(self):
        shell = [[0, 0], [3000000, 0], [3000000, 2000000], [0, 2000000]]
        hole = [[1000000, 500000], [2000000, 500000], [2000000, 1500000], [1000000, 1500000]]
        self.assertEqual(review.area2([shell, hole]), 10_000_000_000_000)
        self.assertEqual(review.area2([shell[::-1], hole]), 10_000_000_000_000)
        for bad in [[], [hole, shell], [shell, shell], [shell[:2]], [shell, [[0, 0]] * 3]]:
            with self.assertRaises(ValueError):
                review.area2(bad)

    def test_area_preserves_full_circles_and_distinguishes_chords(self):
        from math import pi

        for sign in (-1, 1):
            edge = (0, 0, 0, 0, 0, 0, 3100, 2000, 3100, 2000, sign, 2100, 2000, 1000)
            self.assertAlmostEqual(review.curve_area([edge]), pi * 0.254**2)
            with self.assertRaises(ValueError):
                review.curve_area([edge[:-1] + (1500,)])

    def test_source_cutout_count_can_only_change_at_the_existing_milled_slot(self):
        self.assertFalse(review.cutout("A1234", 3, 1, 1))
        self.assertTrue(review.cutout("A1328295", 44, 0, 1))
        for change in [("A1234", 3, 0, 1), ("A1328295", 44, 0, 0), ("A1328295", 3, 0, 1)]:
            with self.assertRaises(ValueError):
                review.cutout(*change)

    def test_anonymous_names_can_select_many_objects_but_never_invent_one(self):
        mock = dict(
            terminals={"ANON_7": {"terminal": "J1.2", "objects": {"P23": [1, 1], "V2": [1, 3]}}},
            regions={"A22": {"wire": "ANON_33"}, "A24": {"wire": "ANON_33"}},
        )
        index = review.keys(mock)
        self.assertEqual(index["J1.2"], index["ANON_7"])
        self.assertEqual(index["V2"], index["P23"])
        self.assertEqual(index["A22"], ["A22"])
        self.assertEqual(index["ANON_33"], ["A22", "A24"])
        changed = deepcopy(mock)
        changed["terminals"]["ANON_8"] = changed["terminals"]["ANON_7"]
        with self.assertRaises(ValueError):
            review.keys(changed)


@unittest.skipUnless(os.environ.get("S44_ANONYMOUS"), "requires a full private packet")
class Observed(unittest.TestCase):
    def test_checked_records_bind_each_terminal_to_one_observed_warning_and_region(self):
        data = review.reopen(Path(os.environ["S44_ANONYMOUS"]))
        self.assertEqual(data["release"], "BLOCKED")
        self.assertFalse(data["signoff"])
        self.assertEqual(len(data["regions"]), 845)
        self.assertEqual(len(data["terminals"]), 655)
        ids = {t["erc"] for t in data["terminals"].values()}
        self.assertEqual(len(ids), 655)
        self.assertEqual(data["summary"]["forms"], {"P": 230, "PV": 328, "PVW": 28, "PW": 69})
        self.assertEqual(data["summary"]["corners"], 211587)
        self.assertEqual(data["summary"]["holes"], 544)
        sample = data["terminals"]["ANON_72407"]
        self.assertEqual(sample["terminal"], "U1.DL101")
        self.assertEqual(sample["pinmap_page"], 10)
        self.assertEqual(sample["objects"]["V1311552"], [1, 26])
        self.assertEqual(len(sample["segments"]), 2)
        self.assertEqual(data["regions"]["A1328295"]["layer"], 44)
        self.assertTrue(data["regions"]["A1328295"]["slot"])
        self.assertEqual(len(review.keys(data)["ANON_71765"]), 156)
