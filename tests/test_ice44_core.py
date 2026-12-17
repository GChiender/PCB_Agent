import unittest
from dataclasses import replace
from ice44 import core


class TestCore(unittest.TestCase):
    def test_pair_only_the_endpoint_on_the_same_side_of_a_symbol(self):
        entries = [
            ("AU107", 138, 46),
            ("VDDC_1", 151, 45),
            ("AV108", 138, 51),
            ("VDDC_2", 151, 50),
            ("VDDC_101", 181, 45),
            ("BD90", 208, 46),
        ]
        self.assertEqual(core.supply(entries, {1, 2, 101}), {1: "AU107", 2: "AV108", 101: "BD90"})
        for changed in (
            entries[:-1],
            entries + [("AU106", 139, 46)],
            entries + [entries[1]],
            entries[:-1] + [("AU107", 208, 46)],
            entries[:-1] + [("BD90", 200, 46)],
        ):
            with self.assertRaises(ValueError):
                core.supply(changed, {1, 2, 101})

    def test_pwm_belongs_to_pin_and_is_not_sequential(self):
        tokens = [
            ("PWM16", 575, 364),
            ("55", 595.68, 365),
            ("3", 595.68, 361),
            (core.RAIL + "_PWM16", 600, 364),
        ]
        self.assertEqual(core.output(tokens, 16), "55")
        for broken in [
            tokens[:-1],
            tokens + tokens[1:2],
            tokens[:1] + [("14", 595.68, 365)] + tokens[2:],
        ]:
            with self.assertRaises(ValueError):
                core.output(broken, 16)

    def branch(self, key, first, last):
        return core.Branch(key, "14", "PR1", "PU2", "PL3", "PC4", "PR5", first, last)

    def test_follow_pins_not_net_suffixes_or_sorted_phase_numbers(self):
        a = self.branch("1A", "start", "net2")
        b = replace(a, key="2A", input_link="net2", output_link="net1")
        c = replace(a, key="1B", input_link="net1", output_link="stop")
        self.assertEqual(core.order([c, a, b], "start", "stop"), ["1A", "2A", "1B"])
        for sequence in (
            [a, b],
            [a, b, c, c],
            [a, replace(b, output_link="start"), c],
            [a, replace(b, output_link="stop"), c],
            [a, replace(b, key="1A"), c],
        ):
            with self.assertRaises(ValueError):
                core.order(sequence, "start", "stop")

    def test_assembly_exclusion_needs_the_tag_in_the_corresponding_row(self):
        words = [
            ("PC1488", 491, 118),
            ("PR2343", 489, 170),
            ("NO_ASSY=TRUE", 480, 114),
            ("NO_ASSY=TRUE", 480, 159),
        ]
        self.assertEqual(core.unstuffed(words, 100), ("PC1488", "PR2343"))
        for changed in (
            words[:-1],
            words + [words[2]],
            words[:2] + [("NO_ASSY=TRUE", 480, 129)] + words[3:],
        ):
            with self.assertRaises(ValueError):
                core.unstuffed(changed, 100)

    def test_merged_pwm_and_extra_sw_leg_are_faults(self):
        rows = [self.branch("1A", "VDD_CORE_S_LC1A", "VDD_CORE_S_1A3A")]
        nets = core.endpoints(rows)
        self.assertEqual(nets[core.RAIL + "_PWM1"], {"PU2978.14", "PR1.1"})
        self.assertEqual(
            nets[core.RAIL + "_PHASE1A_SW"], {*(f"PU2.{i}" for i in range(10, 18)), "PL3.1", "PC4.1"}
        )
        self.assertIn("PL3.4", nets[core.RAIL])
        self.assertEqual(nets["VDD_CORE_S_1A3A"], {"PL3.3"})
        self.assertIn("PR5.2", nets["SG"])
        self.assertNotIn("PU2.28", nets[core.RAIL + "_PWM1"])
        core.match(nets, nets)
        for edits in (
            {"SG": set()},
            {core.RAIL + "_PHASE1A_SW": nets[core.RAIL + "_PHASE1A_SW"] | {"PU2.18"}},
            {core.RAIL + "_PWM1": {"PU2978.14", "PR1.2"}},
        ):
            with self.assertRaises(ValueError):
                core.match(nets, {**nets, **edits})

    def test_a_shared_shape_is_not_a_via_in_pad(self):
        layers = {"P1": 2, "P2": 2, "P3": 2, "A2": 2, "W3": 2, "V4": 2, "V5": 2}
        xy = {"P1": (0.0, 0.0), "V4": (2.0, 0.0), "V5": (1.0, 0.0)}
        edges = [
            ("V4", "P2", 1),
            ("P3", "V5", 1),
            ("P1", "W3", 44),
            ("W3", "A2", 44),
            ("A2", "V4", 44),
            ("V5", "A2", 44),
        ]

        def sample(rows):
            return core.bypass(rows, layers, xy, {"P2": "U1.A1", "P3": "U1.A2"}, ["P1"])["P1"]

        row = sample(edges)
        self.assertEqual(row["alternatives"], 2)
        self.assertEqual(row["path"], ["P1", "W3", "A2", "V5", "P3"])
        self.assertAlmostEqual(row["offset_mm"], 1)
        self.assertFalse(row["direct"])
        row = sample([*edges, ("P1", "V4", 44)])
        self.assertEqual(row["path"], ["P1", "V4", "P2"])
        self.assertTrue(row["direct"])
        with self.assertRaises(ValueError):
            sample(edges[2:])
        with self.assertRaises(ValueError):
            sample([*edges, ("P1", "V4", 3)])
        layers["V4"] = 4
        with self.assertRaises(ValueError):
            sample(edges)

    def test_no_assy_is_an_independent_exclusion(self):
        b = self.branch("1A", "start", "stop")
        group = {
            "PU2": ("G222-10507-01",) * 2,
            "PL3": ("G310-00111-01",) * 2,
            "PR1": ("G155-100R0-J0",) * 2,
        }
        core.assembly(b, group)
        for wrong in (
            {"PC4": ("a", "b")},
            {"PR5": ("a", "")},
            {"PR1": ("x", "x")},
            {"PU2": ("G222-10507-01", "")},
        ):
            with self.assertRaises(ValueError):
                core.assembly(b, {**group, **wrong})

    def test_native_pins_must_be_exact_unique_and_bound_to_the_right_wire(self):
        projected = {"VDD_CORE_S_LC1A": {"PL3045.2", "PL3052.2"}}
        lines = ["conn VDD_CORE_S_LC1A PL3045 2", "conn VDD_CORE_S_LC1A PL3052 2"]
        core.native(projected, lines)
        for damaged in [
            lines[:1],
            lines + lines[:1],
            lines + ["conn SG PL3052 2"],
            lines + ["conn VDD_CORE_S_LC1A PL3053 2"],
        ]:
            with self.assertRaises(ValueError):
                core.native(projected, damaged)

    def test_chain_order_and_phase_swap_negative_control(self):
        walk = [f"{i}{side}" for side in "AB" for start in [1, 2] for i in range(start, 17, 2)]
        self.assertEqual(core.validate_chain(walk), ["15A–2A", "16A–1B", "15B–2B"])
        for broken in [
            sorted(walk),
            walk[:-1],
            walk[16:] + walk[:16],
            [*walk[:6], walk[7], walk[6], *walk[8:]],
        ]:
            with self.assertRaises(ValueError):
                core.validate_chain(broken)

    def test_all_ball_contacts_are_distinct_and_published_on_one_supply(self):
        names = {1: "AU107", 2: "AV102"}
        caps = {"C9": 2, "PC8": 1}
        full = {"U1.AU107", "U1.AV102", "PL8.4", "C9.2", "PC8.1", "PR3.1"}
        core.check_output(names, caps, {"PL8"}, {"PR3"}, full, {"C9.1", "PC8.2"})
        for bad in [
            full | {"PL3.4"},
            full - {"PR3.1"},
            full ^ {"C9.2", "C9.1"},
            full ^ {"U1.AV102", "U1.AV103"},
        ]:
            with self.assertRaises(ValueError):
                core.check_output(names, caps, {"PL8"}, {"PR3"}, bad, {"C9.1", "PC8.2"})
        with self.assertRaises(ValueError):
            core.check_output(names, caps, {"PL8"}, {"PR3"}, full, {"C9.2", "PC8.2"})
