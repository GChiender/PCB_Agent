import unittest
from ice44 import pinmap as mapping


ONE = [
    (1, "U1", "BGA", "U1.B1", 1, "CLK"),
    (1, "U1", "BGA", "U1.A1", 2, ""),
    (3, "J1", "HDR", "J1.1", 1, "CLK"),
]
EXAMPLE = b"""<export><components><comp ref="U1"/><comp ref="J1"/></components><nets>
<net name="ANON_2"><node ref="U1" pin="A1" pintype="passive"/></net>
<net name="CLK"><node ref="U1" pin="B1" pintype="passive"/><node ref="J1" pin="1" pintype="passive"/></net>
</nets></export>"""


class PinMap(unittest.TestCase):
    def test_anonymous_pins_are_not_common_ground(self):
        data = mapping.from_rows(ONE + [(5, "", "FID", "?.1", 3, ""), (7, "", "FID", "?.1", 5, "")])
        joined = mapping.expected(data)
        self.assertEqual(joined["ANON_3"], {("ANONPART5", "1")})
        self.assertEqual(joined["ANON_5"], {("ANONPART7", "1")})
        self.assertEqual(joined["CLK"], {("U1", "B1"), ("J1", "1")})
        for row in (
            ONE[0],
            (3, "J1", "HDR", "J1.2", 2, ""),
            (1, "Q1", "BGA", "U1.A1", 4, "SG"),
            (3, "J1", "HDR", "J1.2", 0, ""),
        ):
            with self.assertRaises(ValueError):
                mapping.from_rows(ONE + [row])

    def test_export_must_preserve_each_pin(self):
        expected = mapping.expected(mapping.from_rows(ONE))
        self.assertEqual(mapping.verify_xml(EXAMPLE, expected), 3)
        for broken in [
            EXAMPLE.replace(b'pin="A1"', b'pin="B1"'),
            EXAMPLE.replace(b"CLK", b"ANON_2"),
            EXAMPLE.replace(b"passive", b"power_in"),
            EXAMPLE.replace(b'<comp ref="J1"/>', b""),
        ]:
            with self.assertRaises(ValueError):
                mapping.verify_xml(broken, expected)

    def test_columns_keep_units_separate_on_dense_ball_map(self):
        rows = [(1, "U1", "BGA", "U1.A" + str(i), 1, "SG") for i in range(1, 11254)]
        design = mapping.from_rows(rows)
        pages = mapping.paginate(design)
        seq = [card for sheet in pages for card in sheet]
        self.assertGreater(len(pages), 10)
        self.assertEqual([card.unit for card in seq], list(range(1, len(seq) + 1)))
        self.assertEqual([n for card in seq for n in card.pins], ["A" + str(i) for i in range(1, 11254)])
        self.assertTrue(all(c.y + 3 * (len(c.pins) - 1) <= 424 and c.x <= 600 for c in seq))

    def test_native_board_must_include_every_connection(self):
        spec = mapping.expected(mapping.from_rows(ONE))
        content = "tEDAx v1\nbegin netlist v1 -\n conn ANON_2 U1 A1\n conn CLK U1 B1\n conn CLK J1 1\nend netlist\n"
        self.assertEqual(mapping.check_tdx(content, spec), 3)
        for broken in [
            content.replace("ANON_2", "CLK"),
            content.replace("end netlist", " conn SG R1 1\nend netlist"),
            content.replace(" conn CLK U1 B1", ""),
        ]:
            with self.assertRaises(ValueError):
                mapping.check_tdx(broken, spec)

    def test_wiring_is_editable_and_unclassified(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        import re

        with TemporaryDirectory() as d:
            target = Path(d) / "map"
            result = mapping.emit(mapping.from_rows(ONE), target)
            page = (target / "Map01.kicad_sch").read_text()
            self.assertEqual(result["pages"], 2)
            self.assertIn("(pin passive line", page)
            self.assertEqual(page.count("(wire "), 3)
            self.assertEqual(page.count('(global_label "CLK"'), 2)
            self.assertIn('(global_label "ANON_2"', page)
            self.assertIn("NO FUNCTIONAL SIGNOFF", page)
            self.assertEqual(page.count(" (on_board yes)"), 0)
            self.assertEqual(len(set(re.findall(r'\(uuid "([^"]+)"', page))), page.count('(uuid "'))
            with self.assertRaises(FileExistsError):
                mapping.emit(mapping.from_rows(ONE), target)

    def test_erc_warning_set_must_match_anonymous_terminals(self):
        v = dict(
            type="global_label_dangling",
            severity="warning",
            items=[{"uuid": mapping.uid("map/U1/1/net/A1")}],
        )

        def log(items):
            return dict(
                included_severities=["error", "warning", "exclusion"],
                sheets=[dict(path="/", violations=items), dict(path="/Map01/", violations=[])],
            )

        parts = mapping.from_rows(ONE)
        self.assertEqual(mapping.check_erc(log([v]), parts), 1)
        for wrong in [[], [v, v], [dict(v, severity="error")], [dict(v, items=[dict(uuid="x")])]]:
            with self.assertRaises(ValueError):
                mapping.check_erc(log(wrong), parts)

    def test_pdf_proof_must_resolve_both_columns(self):
        words = [("A1", 104.3, 90, 101, 107), ("ANON_2", 162, 93, 148.7, 175)]
        fields = mapping.fields(words)
        self.assertTrue(mapping.legend(fields, 19, 26, "A1", "ANON_2"))
        for args in [(19, 23, "A1", "ANON_2"), (19, 26, "A2", "ANON_2"), (19, 26, "A1", "CLK")]:
            with self.assertRaises(ValueError):
                mapping.legend(fields, *args)
