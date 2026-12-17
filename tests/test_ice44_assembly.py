import unittest
from ice44 import assembly as a


class Spans(unittest.TestCase):
    def test_suffix_can_be_overridden_by_reflection_in_this_revision(self):
        self.assertEqual(a.span("V008C018P_ANTI026_1-3", 3, 16), (1, 3))
        self.assertEqual(a.span("V008C018P_ANTI026_1-3", 3, 48), (42, 44))
        self.assertEqual(a.span("V008C018P_ANTI026_1-2", 2, 48), (43, 44))
        self.assertEqual(a.span("V008C018P_ANTI026_43TO44", 2, 16), (43, 44))
        self.assertEqual(a.span("V008C018P_ANTI028_1-26", 26, 16), (1, 26))
        self.assertEqual(a.span("V007C017P_ANTI025_NSM27-44", 18, 17), (27, 44))
        self.assertEqual(a.span("V010C020P_ANTI030", 44, 144), (1, 44))
        self.assertEqual(a.span("TVE20S50", 1, 16), None)
        for args in [
            ("V007C017P_ANTI025_NSM27-44", 26, 16),
            ("V008C018P_ANTI026_1-2", 2, 8),
            ("V008C018P_ANTI026_43TO44", 3, 16),
            ("V005C015_ANTI23", 1, 16),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                a.span(*args)

    def test_counts_alone_cannot_hide_inverted_via(self):
        self.assertTrue(a.attached((42, 44), [42, 44]))
        with self.assertRaises(ValueError):
            a.attached((1, 3), [42])

    def test_pose_of_asymmetric_pins(self):
        self.assertEqual(a.pose((100, 80), (4, 7), 90000, 0), (93, 84))
        self.assertEqual(a.pose((100, 80), (4, 7), 90000, 1), (93, 76))
        with self.assertRaises(ValueError):
            a.pose((100, 80), (4, 7), 90000, 2)

    def test_shared_centres_distinct_from_drill_jobs(self):
        self.assertEqual(
            a.merge_fixings({"ME10": (10, 12), "ME43": (11, 8)}, {"p": (10, 12.000254), "q": (11, 8)})[
                0
            ],
            {"p": "ME10", "q": "ME43"},
        )
        with self.assertRaises(ValueError):
            a.merge_fixings({"ME10": (10, 12)}, {"p": (10, 12.005)})
        with self.assertRaises(ValueError):
            a.merge_fixings({"ME10": (10, 12), "ME43": (11, 8)}, {"p": (10, 12), "q": (10, 12)})


class Registration(unittest.TestCase):
    def test_local_offset_before_mirror_and_turn(self):
        self.assertEqual(a.placement((100, 400), (20, 98, 90000, 4, 4, 20), 90000, 1), (-2, 400))
        self.assertEqual(a.placement((100, 400), (20, 98, 90000, 4, 4, 20), 90000, 0), (-2, 400))
        self.assertEqual(a.placement((100, 400), (20, 98, 0, 4, 4, 20), 90000, 1), (-18, 376))

    def test_each_hole_class_reconciles_separately(self):
        charts = [{"span": "TOP to BOTTOM", "quantity": 4}, {"span": "L43_GND to BOTTOM", "quantity": 2}]
        stack = ["TOP"] + [f"L{i:02}_GND" for i in range(2, 44)] + ["BOTTOM"]
        self.assertTrue(a.confirm(charts, stack, {(1, 44): 3, (43, 44): 2}, 1))
        with self.assertRaises(ValueError):
            a.confirm(charts, stack, {(1, 44): 2, (43, 44): 3}, 1)
