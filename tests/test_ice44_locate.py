import unittest
from ice44 import locate


class Location(unittest.TestCase):
    def test_match_by_id_with_explicit_coordinate_transform(self):
        text = """li:objects { ha:padstack_ref.7 { proto=0; x=111mm; y=300mm; ha:attributes { s44_pin=P20; term=1; } }
ha:padstack_ref.92 { proto=1; x=16mm; y=14mm; ha:attributes { s44_id=V3; s44_net=SG; } }
ha:Cu05_L05_SIG2 { lid=4; group=8; color={#C45138}; ha:combining { } li:objects {
ha:line.90 { x1=12mm; y1=13mm; x2=16mm; y2=14mm; thickness=0.0762mm; ha:attributes { s44_net=TRACE; s44_source=BRD; } }
ha:polygon.91 { clearance=0; li:geometry { ta:contour { { 11mm; 11mm } } } ha:flags { } ha:attributes { s44_net=SG; s44_region=R123; } }
ha:Outline { lid=45; li:objects {
ha:line.94 { x1=0mm; y1=0mm; x2=0mm; y2=1mm; thickness=0.1mm; ha:attributes { s44=profile; } }
"""
        parts = {"V3": ("SG", 1, 26, None), "P20": ("G", 44, 44, "U1.H2"), "A123": ("SG", 5, 5, None)}
        found, thin = locate.decode(text.splitlines(), {7, 90, 91, 92}, parts)
        self.assertEqual(thin, {90})
        self.assertEqual(found[7]["at"], [300, 111])
        self.assertEqual(found[7]["pin"], "U1.H2")
        self.assertEqual(found[91]["key"], "A123")
        self.assertEqual(found[92]["span"], [1, 26])
        self.assertEqual(found[90]["ends"], [[13, 12], [14, 16]])
        self.assertEqual(found[90]["width"], 0.0762)
        self.assertEqual(found[90]["span"], [5, 5])
        self.assertEqual(locate.target([found[91], found[92]]), ([14, 16], 5))
        for bad, keys in [
            (text, {43}),
            (text.replace("s44_net=SG", "s44_net=V"), {91}),
            (text + text, {90}),
        ]:
            with self.assertRaises(ValueError):
                locate.decode(bad.splitlines(), keys, parts)

    def test_hole_matches_need_real_layer_intervals(self):
        a = dict(key="V1", span=[1, 26], at=[1, 1])
        b = dict(key="V2", span=[27, 44], at=[1, 1])
        r = dict(a="V1", b="V2", layers=[a["span"], b["span"]], shared_layer=False)
        self.assertEqual(locate.holes([[b, a]], [r]), 1)
        for wrong in [[], [[b, a], [a, b]], [[b, dict(a, span=[1, 27])]], [[b, a, a]]]:
            with self.assertRaises(ValueError):
                locate.holes(wrong, [r])

    def test_logging_cannot_change_payload(self):
        text = "DRC: 12/12 invalid_text_chars -1/-1\n1: thin copper: copper object too thin\nwithin (x) mil\nshort summary\n\n"
        new = text.replace("1: thin", "S44_OBJECTS 1 0:121\n1: thin")
        self.assertEqual(locate.same_output(text, new), [(1, "thin copper", ((121,), ()))])
        for bad in [text, new.replace("thin copper", "overlapping holes"), new[:-3]]:
            with self.assertRaises(ValueError):
                locate.same_output(text, bad)

    def test_separate_observer_build_cannot_swap_objects_or_measurements(self):
        from ice44 import third

        plain = "DRC: 12/12 invalid_text_chars -1/-1\n1: pair hole: overlapping holes\nwithin (x) mil\npadstack holes overlap\n\n"
        original = plain.replace("1: pair", "S44_OBJECTS 1 0:208 1:301\n1: pair")
        second = "DRC: 1/12 hole_overlap 2/55918 Violations: 0\n" + original
        self.assertEqual(third.agree(plain, original, second), 1)
        for changed in [
            second.replace("208", "209"),
            second.replace("within (x)", "within (y)"),
            second.replace("0:208 1:301", "0:301 1:208"),
            plain,
        ]:
            with self.assertRaises(ValueError):
                third.agree(plain, original, changed)

    def test_logged_single_run_has_its_own_object_coverage(self):
        text = "DRC: 12/12 invalid_text_chars -1/-1\nS44_OBJECTS 1 0:2000001\n1: thin copper: copper object too thin\nwithin (x) mil\nshort summary\n\n"
        self.assertEqual(locate.single_output(text), [(1, "thin copper", ((2000001,), ()))])
        with self.assertRaises(ValueError):
            locate.single_output(text.replace("1: thin", "2: thin"))
        src = """ha:Cu01_L01_SIG2 { lid=0; group=8; li:objects {
ha:line.2000001 { x1=12mm; y1=13mm; x2=16mm; y2=14mm; thickness=0.1524mm; ha:attributes { s44_net=SG; s44_source=E99; } }
"""
        self.assertEqual(locate.decode(src.splitlines(), {2000001}, {})[0][2000001]["origin"], "E99")
        with self.assertRaises(ValueError):
            locate.decode(src.replace("s44_net=SG", "s44_net=TX").splitlines(), {2000001}, {})

    def test_separate_contact_models_recognized(self):
        from ice44 import trace

        self.assertEqual(trace.version(trace.record(7, True)["graph"]), (7, True))
        self.assertEqual(trace.version(trace.record(7)["graph"]), (7, False))
        self.assertEqual(trace.version(trace.record(6)["graph"]), (6, False))
        with self.assertRaises(ValueError):
            trace.version("0" * 64)

    def test_new_pcie_source_must_be_marked_separately(self):
        src = """ha:Cu05_L05_SIG2 { lid=0; group=8; li:objects {
ha:line.50 { x1=12mm; y1=13mm; x2=16mm; y2=14mm; thickness=0.1397mm; ha:attributes { s44_net=C_TH6_PCIE_TXP_0; s44_source=PCIE8; } }
"""
        self.assertEqual(locate.decode(src.splitlines(), {50}, {})[0][50]["origin"], "PCIE8")
        for text in [src.replace("C_TH6_PCIE_TXP_0", "SG"), src.replace("Cu05_", "Cu06_")]:
            with self.assertRaises(ValueError):
                locate.decode(text.splitlines(), {50}, {})

    def test_control_and_feed_reports_bound_to_revision(self):
        from ice44 import islands

        feed = list(islands.feeds())[0]
        src = ["ha:Cu01_TOP {", feed]
        self.assertEqual(locate.decode(src, {2000002}, {}, 11)[0][2000002]["origin"], "FEED11")
        for n in (6, 7, 8, 9, 10):
            with self.assertRaises(ValueError):
                locate.decode(src, {2000002}, {}, n)
        with self.assertRaises(ValueError):
            locate.decode([src[0], feed.replace("0.381mm", "0.38mm")], {2000002}, {}, 11)
        row = "ha:line.132692 { x1=1mm; y1=2mm; x2=2mm; y2=3mm; thickness=0.1143mm; ha:attributes { s44_net=TH6_IPROC_G_MDC_7; s44_source=BALANCE10; } }"
        self.assertEqual(
            locate.decode(["ha:Cu28_SIG {", row], {132692}, {}, 10)[0][132692]["origin"], "BALANCE10"
        )
        with self.assertRaises(ValueError):
            locate.decode(["ha:Cu28_SIG {", row], {132692}, {}, 9)
