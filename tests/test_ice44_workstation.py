"""Check an independent Windows handoff against Linux and the registered R12."""

from copy import deepcopy
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ice44 import station, reference as ref, ledger, pack


class Workstation(unittest.TestCase):
    def setUp(self):
        from ice44.tools import audit_station

        self.inbox = audit_station
        self.linux = station.masks.facts("station")["langgraph"]
        self.example = dict(
            self.linux,
            host="Windows",
            engine="python",
            python="3.14.6",
            pcb_rnd="NOT_RUN",
            steps=["start", "board", "diagrams", "erc", "finish"],
        )

    def test_a_platform_label_alone_or_a_reused_linux_receipt_cannot_pass(self):
        run = self.inbox.receipt
        self.assertEqual(run(self.example), 78)
        mutations = [
            {"host": "Linux"},
            {"engine": "langgraph"},
            {"pcb_rnd": "CHECKED"},
            {"whole_drc": "PASS"},
            {"steps": self.linux["steps"]},
            {"status": "RETURN"},
            {"release": "PRODUCTION"},
            {"signoff": True},
            {"layers": 32},
            {"project_files": 77},
            {"reports": {}},
            {"input": "0" * 64},
            {"kicad": "NOT_RUN"},
            {"training": "BLIND"},
            {"action": "check"},
        ]
        for delta in mutations:
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                run(dict(self.example, **delta))
        wrong = deepcopy(self.example)
        wrong["reports"]["PinMap"]["warnings"] = 0
        with self.assertRaises(ValueError):
            run(wrong)
        mixed = deepcopy(self.example)
        mixed["versions"]["R12"] = self.linux["versions"]["R11"]
        with self.assertRaises(ValueError):
            run(mixed)

    def test_packet_with_an_unlisted_file_and_fresh_digest_is_refused(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "unrelated.py").write_text("print('unrelated')")
            path = folder / self.inbox.WINDOWS
            mal = pack.build(folder, {"unrelated.py": None}, path)
            with self.assertRaises(ValueError):
                self.inbox.scope(path.name, mal, {"untrusted": None})
            with self.assertRaises(ValueError):
                self.inbox.scope("unknown", mal, {})

    def test_projects_have_the_right_original_editor_files_and_sanitized_netlists(self):
        a = self.inbox
        stored = station.masks.facts("win_station")
        self.assertEqual(a.receipt(stored["receipt"]), 78)
        self.assertEqual(stored["release"], "BLOCKED")
        self.assertFalse(stored["signoff"])
        self.assertEqual(stored["input_files"], 19)
        self.assertEqual(stored["tool_files"], len(station.masks.facts("runner")["entries"]))
        self.assertEqual(stored["native_files"], 2078)
        self.assertEqual(stored["retrieved"], 92)
        self.assertEqual(stored["model"], self.linux["versions"]["R12"])
        self.assertEqual(stored["reports"]["zero_errors"], 4)
        self.assertEqual(stored["reports"]["pinmap_warnings"], 655)
        self.assertEqual(stored["reports"]["pages"], 66)
        self.assertEqual(stored["reports"]["same_text_after_locale"], 66)
        self.assertEqual(stored["reports"]["same_raster"], 62)
        self.assertEqual(stored["reports"]["different_pixels"], 13)
        self.assertEqual(stored["reports"]["largest_gray_difference"], 1)
        self.assertEqual(stored["reports"]["same_drawing_commands"], 5)
        self.assertEqual(stored["paths_removed"], 8)
        self.assertEqual(stored["codex"]["role"], "ADVISORY_ONLY")
        self.assertEqual(stored["codex"]["before"], "REDRAW_AFTER_VERIFY")
        self.assertIn(stored["codex"]["after"], ["HOLD", "RETURN"])
        self.assertTrue(stored["codex"]["roundtrip"])
        self.assertFalse(stored["codex"]["signoff"])
        self.assertEqual(set(stored["svg"]), {"05", "28"})
        for z, n in [("05", 86941), ("28", 6986)]:
            row = stored["svg"][z]
            self.assertEqual(row["linux"], row["windows"])
            self.assertEqual(row["paths"], n)
            self.assertEqual(row["kicad"], "9.0.9")
        result = a.registered()
        self.assertEqual(len(result[a.WINDOWS]["entries"]), 93)
        self.assertEqual(len(result[a.SECTIONS]["entries"]), 6)
        changed = deepcopy(result[a.WINDOWS])
        changed["entries"]["Core/Core.kicad_sch"]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            a.scope(a.WINDOWS, changed, stored)

    def test_netlist_only_references_the_registered_sheets_and_symbol_library(self):
        verify = self.inbox.check_libraries
        good = b"<export><source>PLL.kicad_sch</source><source>PLL.kicad_sch</source><uri>PLL.kicad_sym</uri></export>"
        verify("PLL", good)
        for changed in (b"../PLL", b"/work/PLL", b"Core", b"E:\\path\\PLL", b"https://remote/PLL"):
            for count in (1, 3):
                with self.assertRaises(ValueError):
                    verify("PLL", good.replace(b"PLL", changed, count))
            with self.assertRaises(ValueError):
                verify("PLL", good.replace(b"PLL.kicad_sym", changed + b".kicad_sym"))

    def test_content_and_registry_are_bound_even_without_extracting(self):
        a = self.inbox
        for archive, key, metadata in [
            (a.SECTIONS, "ki_sections", "sections.json"),
            (a.WINDOWS, "win_station", "run.json"),
        ]:
            with self.subTest(archive=archive), self.assertRaises(ValueError):
                data = deepcopy(station.masks.facts(key))
                data["packet"]["entries"][metadata]["sha256"] = "0" * 64
                if archive == a.WINDOWS:
                    data["receipt_sha256"] = "0" * 64
                a.scope(archive, data["packet"], data)

        for field, value in [("model", "e" * 64), ("retrieved", 93), ("input_files", 18)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                record = station.masks.facts("win_station")
                a.scope(a.WINDOWS, record["packet"], dict(record, **{field: value}))
        with self.assertRaises(ValueError):
            altered = deepcopy(self.example)
            altered["reports"]["PLL"]["errors"] = False
            a.receipt(altered)
        with self.assertRaises(ValueError):
            changed = deepcopy(station.masks.facts("ki_sections"))
            changed["layout"]["signoff"] = 0
            a.scope(a.SECTIONS, changed["packet"], changed)

    @unittest.skipUnless(os.getenv("S44_PORTABLE"), "requires both complete private archives")
    def test_recover_and_reopen_in_a_new_directory_only(self):
        base = Path(os.environ["S44_PORTABLE"])
        with TemporaryDirectory() as t:
            path = Path(t) / "review"
            report = self.inbox.audit(base, path)
            self.assertEqual(report["status"], "HOLD")
            self.assertEqual(report["release"], "BLOCKED")
            self.assertEqual(report["projects"], 78)
            self.assertEqual(report["interface"], 8735)
            self.assertEqual(report["source"], self.example["versions"]["R12"])
            self.assertEqual(ref.digest(path / "Windows/S44-R12.lht"), report["source"])
            self.assertEqual(
                ledger.read(path / "Windows/run.json"), station.masks.facts("win_station")["receipt"]
            )
            with self.assertRaises(FileExistsError):
                self.inbox.audit(base, path)
