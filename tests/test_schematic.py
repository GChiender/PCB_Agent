import re
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from uuid import UUID

import schematic


def example():
    items = [
        ("J1", "header", "5V", ["VCC", "GND"]),
        ("D1", "led", "RED", ["GND", "ANODE"]),
        ("R1", "r", "1k", ["VCC", "ANODE"]),
        ("R2", "r", "10k", ["VCC", "GND"]),
    ]
    return dict(
        uuid=str(UUID(int=1)),
        name="example",
        width=42,
        height=26,
        parts=[
            dict(
                ref=ref,
                kind=kind,
                value=value,
                nets=nets,
                uuid=str(UUID(int=i)),
                footprint="BoardAgent:" + kind,
            )
            for i, (ref, kind, value, nets) in enumerate(items, 2)
        ],
    )


class SchematicTests(unittest.TestCase):
    def test_editable_symbols_match_board(self):
        spec = example()
        sch = schematic.render(spec)
        self.assertIn("(lib_symbols", sch)
        self.assertEqual(sch.count("(lib_id "), len(spec["parts"]))
        self.assertEqual(sch.count("(instances "), len(spec["parts"]))
        self.assertIn(f'(path "/{spec["uuid"]}"', sch)
        for part in spec["parts"]:
            self.assertIn(part["uuid"], sch)
            self.assertIn(f'(property "Footprint" "{part["footprint"]}"', sch)
            self.assertIn(f'(property "Reference" "{part["ref"]}"', sch)
        self.assertIn('(global_label "VCC"', sch)
        self.assertIn('(global_label "ANODE"', sch)
        self.assertIn('(global_label "GND"', sch)
        ids = re.findall(r'\(uuid "?([a-f0-9-]+)', sch)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(sch, schematic.render(spec))

    def test_series_elements_share_a_row_in_electrical_order(self):
        sch = schematic.render(example())
        positions = {}
        for x, y, ref in re.findall(
            r'\(lib_id [^)]*\).*?\(at ([\d.]+) ([\d.]+) 0\).*?'
            r'\(property "Reference" "([^"]+)"',
            sch,
            re.S,
        ):
            positions[ref] = float(x), float(y)
        self.assertIn("R1", positions)
        self.assertEqual(positions["R1"][1], positions["D1"][1])
        self.assertLess(positions["R1"][0], positions["D1"][0])
        self.assertNotEqual(positions["R1"][1], positions["R2"][1])
        self.assertEqual(sch.count('(global_label "ANODE"'), 1)
        self.assertIn("(junction (at ", sch)

    def test_library_covers_all_parts(self):
        spec = example()
        for kind, count in [
            ("dip", 8),
            ("dip", 14),
            ("dip", 16),
            ("header", 7),
            ("diode", 2),
            ("c", 2),
            ("switch", 2),
        ]:
            spec["parts"].append(dict(kind=kind, nets=["GND"] * count))
        lib = schematic.library(spec)
        self.assertEqual(lib.count("(pin passive"), 2 + 2 + 2 + 8 + 14 + 16 + 7 + 6)
        self.assertNotIn("BoardAgent:", lib)

    def test_kicad_recovers_pin_numbers_and_nets(self):
        # Distinct nets on every DIP pin expose top/bottom and side reversals.
        spec = example()
        for n, kind in [(8, "dip"), (14, "dip"), (16, "dip"), (7, "header")]:
            labels = [f"N{n}_{i}" for i in range(n)]
            for nets in [labels, labels[::-1]]:
                i = len(spec["parts"]) + 2
                spec["parts"].append(
                    dict(
                        kind=kind,
                        nets=nets,
                        ref=f"U{i}",
                        uuid=str(UUID(int=i)),
                        value=kind,
                        footprint="BoardAgent:" + kind,
                    )
                )
        for i, kind in enumerate(("switch", "c", "diode"), 20):
            spec["parts"].append(
                dict(
                    kind=kind,
                    nets=["VCC", "GND"],
                    ref=f"X{i}",
                    uuid=str(UUID(int=i)),
                    value=kind,
                    footprint="BoardAgent:" + kind,
                )
            )
        cli = Path(__file__).resolve().parents[1] / "tools" / "kicad-cli"
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "example.kicad_sch"
            src.write_text(schematic.render(spec))
            output = src.with_suffix(".xml")
            run = subprocess.run(
                [cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", output, src],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            nets = ET.parse(output).findall("./nets/net")
            actual = [
                (node.get("ref"), int(node.get("pin")), net.get("name"))
                for net in nets
                for node in net.findall("node")
            ]
        expected = [
            (part["ref"], i, net) for part in spec["parts"] for i, net in enumerate(part["nets"], 1)
        ]
        self.assertCountEqual(actual, expected)
