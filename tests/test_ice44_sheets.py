from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from ice44 import sheets


def exercise():
    for i in range(16):
        for bank in range(4):
            for k in ("TD", "RD"):
                for lane in range(8):
                    for pn in "PN":
                        c = 4 * i + bank
                        a = 2 * lane + int(pn == "N") + 1 + (16 if k == "RD" else 0)
                        label = f"TSC{c:02}_{k}{lane}{pn}"
                        yield dict(
                            label=label,
                            function=f"TSC{c}_{k}{lane}{pn}",
                            asic=f"U1.X{chr(65 + c // 16)}{(c % 16) * 32 + a}",
                            contact=f"J{17 + i}." + chr(65 + bank) + str(a),
                            asic_page=119 + i // 2,
                            contact_page=164 + i // 2,
                            harness=f"R4118-F080{i // 2 + 1}-02",
                            swapped_label=0,
                            layer=5 if k == "TD" else 16,
                            final_mm=33.0,
                            mate=label[:-1] + ("N" if pn == "P" else "P"),
                        )


class EditableLinks(unittest.TestCase):
    def test_2048_unique_routes_and_4096_pins(self):
        data = list(exercise())
        groups = sheets.arrange(data)
        self.assertEqual(len(groups), 16)
        self.assertEqual(groups["J18"]["TD"][0]["label"], "TSC04_TD0P")
        self.assertEqual(groups["J31"]["RD"][-1]["label"], "TSC59_RD7N")
        self.assertEqual(len(sheets.expected(groups)), 2048)
        for overwrite in [
            dict(label=data[1]["label"]),
            dict(asic=data[1]["asic"]),
            dict(contact="J18.A1"),
            dict(mate="WRONG"),
            dict(function="TSC0_RD0P"),
            dict(asic_page=126),
            dict(layer=16),
            dict(harness="../../xx"),
            dict(swapped_label=1),
            dict(final_mm=float("nan")),
        ]:
            with self.subTest(overwrite=overwrite), self.assertRaises(ValueError):
                sheets.arrange([{**data[0], **overwrite}] + data[1:])
        with self.assertRaises(ValueError):
            sheets.arrange(data[:-1])

    def test_no_overwrite_or_unregistered_input(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            with self.assertRaises(ValueError):
                sheets.generate(base / "absent", base / "new")
            self.assertFalse((base / "new").exists())
            with self.assertRaises(FileExistsError):
                sheets.emit(sheets.arrange(list(exercise())), base)

    def test_export_rejects_wrong_function_pin_direction_subset_and_extra_node(self):
        expected = {
            "/J17/TSC00_TD0P": {("U1", "EG113", "TSC0_TD1P", "output"), ("J17", "A2", "TX", "passive")}
        }
        xml = """<export><components><comp ref="U1"/><comp ref="J17"/></components><nets>
        <net name="/J17/TSC00_TD0P"><node ref="J17" pin="A2" pinfunction="TX" pintype="passive"/>
        <node ref="U1" pin="EG113" pinfunction="TSC0_TD1P" pintype="output"/></net></nets></export>"""
        self.assertEqual(sheets.check_xml(xml, expected), 2)
        for src, dst in [
            ("EG113", "EG114"),
            ("output", "input"),
            ("TD1P", "TD1N"),
            ("J17", "J18"),
            ("</net>", '<node ref="J17" pin="A2" pinfunction="TX" pintype="passive"/></net>'),
            ("</components>", '<comp ref="U2"/></components>'),
            ("TD0P", "TD0N"),
        ]:
            with self.subTest(src=src), self.assertRaises(ValueError):
                sheets.check_xml(xml.replace(src, dst), expected)

    def test_hierarchy_content_deterministic_across_input_order(self):
        data = list(exercise())
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            a = sheets.emit(sheets.arrange(data), base / "a")
            b = sheets.emit(sheets.arrange(data[::-1]), base / "b")
            self.assertEqual(a, b)
            self.assertEqual(sum(k.endswith(".kicad_sch") for k in a), 17)
            self.assertIn("S44.kicad_pro", a)
            self.assertIn("sym-lib-table", a)
            self.assertIn("S44.kicad_sym", a)
            page = (base / "a/J17.kicad_sch").read_text()
            self.assertEqual(page.count("(wire "), 128)
            self.assertEqual(page.count("(label "), 128)
            self.assertIn("TSC00_TD0P", page)


class CrossReading(unittest.TestCase):
    def test_duplicate_wrong_net_and_ignored_objects(self):
        text = """tEDAx v1
begin netlist v1 -
 conn TSC00_TD0P J17 A2
 conn SG X12 2
 conn TSC00_TD0P U1 EG113
end netlist
"""
        want = {
            "/J17/TSC00_TD0P": {("U1", "EG113", "TSC0_TD1P", "output"), ("J17", "A2", "TX", "passive")}
        }
        self.assertEqual(sheets.check_tdx(text, want), 2)
        for bad in [
            text.replace(" J17 A2", " J17 A3"),
            text.replace(" U1 EG113", " J17 A2"),
            text.replace("TSC00_TD0P", "TSC00_TD0N"),
            text.replace(" SG X12 2", " SG J17 A2"),
            text.replace("end netlist", " conn TSC00_TD0P J17 A2\nend netlist"),
        ]:
            with self.assertRaises(ValueError):
                sheets.check_tdx(bad, want)

    def test_erc_requires_all_reports(self):
        erc = dict(
            sheets=[dict(path="/", violations=[])]
            + [dict(path=f"/J{i}/", violations=[]) for i in range(17, 33)],
            included_severities=["error", "warning", "exclusion"],
        )
        self.assertEqual(sheets.inspect(erc), {})
        erc["sheets"][1]["violations"] = [{"type": "pin_not_connected", "severity": "error"}]
        self.assertEqual(sheets.inspect(erc), {"pin_not_connected": 1})
        erc["included_severities"] = ["error"]
        with self.assertRaises(ValueError):
            sheets.inspect(erc)
