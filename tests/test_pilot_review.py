"""Independent checks consume no remote scripts, JSON claims or prior DRC reports."""

from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class PilotReview(unittest.TestCase):
    def test_netlist_is_checked_against_fixed_pins_and_values(self):
        from windows.pilot_review import check_netlist

        xml = (ROOT / "output/press/netlist.xml").read_bytes()
        self.assertTrue(check_netlist(xml)["pins_match"])
        self.assertFalse(check_netlist(xml.replace(b'ref="D2" pin="2"', b'ref="D2" pin="1"'))["pins_match"])
        self.assertFalse(check_netlist(xml.replace(b">680<", b">0<"))["values_match"])

    def test_reject_symlink_and_do_not_replace_reports(self):
        from windows.pilot_review import review

        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            board, reports = root / "board", root / "reports"
            board.mkdir()
            for src in (ROOT / "output/press").iterdir():
                if src.is_file():
                    shutil.copyfile(src, board / src.name.replace("press.", "winpilot."))
            sym = board / "BoardAgent.kicad_sym"
            sym.unlink()
            sym.symlink_to(ROOT / "output/press/BoardAgent.kicad_sym")
            with self.assertRaisesRegex(ValueError, "BoardAgent.kicad_sym"):
                review(board, reports)
            with self.assertRaises(FileExistsError):
                review(board, reports)

    def test_holes_planes_and_copper_are_independent(self):
        from windows.pilot_review import geometry_ok

        g = dict(
            layers=["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"],
            outline_mm=[50, 32],
            holes_mm=[[85, 65, 3.2], [125, 87, 3.2]],
            planes={"In1.Cu": "GND", "In2.Cu": "VCC"},
            filled=["In1.Cu", "In2.Cu"],
            pins_match=True,
            tracks=10,
        )
        self.assertTrue(geometry_ok(g))
        for k, v in [
            ("layers", ["F.Cu", "B.Cu"]),
            ("holes_mm", [[85, 65, 3.2]]),
            ("planes", {"In1.Cu": "VCC", "In2.Cu": "GND"}),
            ("filled", []),
            ("tracks", 0),
            ("pins_match", False),
            ("outline_mm", [45, 30]),
        ]:
            with self.subTest(k=k):
                self.assertFalse(geometry_ok(dict(g, **{k: v})))

    def test_fresh_project_and_open_trace(self):
        import subprocess
        from windows.pilot_review import review

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            board, reports = root / "source", root / "reports"
            subprocess.run(
                [
                    sys.executable,
                    "-IB",
                    ROOT / "windows/pilot_draw.py",
                    ROOT / "windows/pilot-request.json",
                    board,
                ],
                check=True,
                cwd=root,
                capture_output=True,
            )

            def files():
                return {p.name: p.read_bytes() for p in board.iterdir()}

            before = files()
            result = review(board, reports)
            self.assertTrue(result["passed"])
            self.assertEqual(files(), before)
            self.assertTrue((reports / "layers.pdf").read_bytes().startswith(b"%PDF-"))
            self.assertTrue((reports / "preview.png").read_bytes().startswith(b"\x89PNG"))
            pcb = board / "winpilot.kicad_pcb"
            pcb.write_text(
                "\n".join(
                    line
                    for line in pcb.read_text().splitlines()
                    if not (line.startswith("(segment ") and '(layer "B.Cu")' in line)
                )
            )
            # A stale passing report in the returned folder must have no effect.
            shutil.copyfile(reports / "drc.json", board / "drc.json")
            result = review(board, root / "open")
            self.assertFalse(result["passed"])
            self.assertEqual(result["unconnected"], 1)
            self.assertEqual(result["refill_issues"], 1)
            table = board / "fp-lib-table"
            table.write_text(
                table.read_text().replace('"${KICAD9_FOOTPRINT_DIR}/LED_THT.pretty"', "/tmp/foreign")
            )
            with self.assertRaisesRegex(ValueError, "库表"):
                review(board, root / "invalid")
