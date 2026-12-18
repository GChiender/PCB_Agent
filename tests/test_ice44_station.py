"""After hand-in, replot on another workstation without copying a completed board."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import struct
import unittest

from ice44 import station


def polygon(*groups):
    payload = struct.pack("<BII", 1, 3, len(groups))
    for points in groups:
        payload += struct.pack("<I", len(points)) + b"".join(struct.pack("<dd", *p) for p in points)
    return payload


class Geometry(unittest.TestCase):
    def test_only_raw_data_and_verified_corrections_in_the_training_bundle(self):
        keys = station.sources()
        self.assertIn("faces5/surfaces.tsv", keys)
        self.assertIn("check/tables/pins.tsv", keys)
        self.assertIn("fix/trunks.json", keys)
        self.assertIn("r11/points.json", keys)
        self.assertTrue(all(Path(k).suffix in (".tsv", ".json") for k in keys))
        self.assertTrue(all(len(h) == 64 for h in keys.values()))

    def test_outer_and_hole_have_opposite_winding_and_projected_axes(self):
        outside = [(1, 2), (7, 2), (7, 8), (1, 8), (1, 2)]
        window = [(2, 3), (2, 5), (6, 5), (6, 3), (2, 3)]
        loops = list(station.rings(polygon(outside, window)))
        self.assertEqual(loops, [[(y, x) for x, y in group[:-1][::-1]] for group in (outside, window)])
        with self.assertRaises(ValueError):
            list(station.rings(polygon(outside) + b"trailing"))
        for bad in [outside[:-1], [(1, 1)] * 4, [(1, 2), (2, 3), (float("nan"), 8), (1, 2)]]:
            with self.assertRaises(ValueError):
                list(station.rings(polygon(bad)))
        for raw in [b"", b"NOTWKB...", polygon(outside)[:-1], polygon()]:
            with self.assertRaises(ValueError):
                list(station.rings(raw))

    def test_each_predecessor_hash_is_checked_before_reporting_completion(self):
        data = ["A\n", "B\n"]
        want = sha256(b"A\nB\n").hexdigest()
        state = {}
        self.assertEqual(list(station.observed(data, 6, want, state)), data)
        self.assertEqual(state, {"R6": want})
        with self.assertRaises(ValueError):
            list(station.observed(list(reversed(data)), 7, want, state))
        self.assertNotIn("R7", state)
        with self.assertRaises(ValueError):
            list(station.observed(["A\r\n", "B\r\n"], 6, want, {}))

    def test_bad_bundle_or_prior_run_must_not_become_a_new_working_tree(self):
        with TemporaryDirectory() as root:
            base = Path(root)
            path = base / "truncated.zip"
            path.write_bytes(b"PK")
            fresh = base / "new"
            with self.assertRaises(ValueError):
                station.draw(path, fresh)
            self.assertFalse(fresh.exists())
            folder = base / "old"
            folder.mkdir()
            board = folder / "S44-R12.lht"
            board.write_text("current local edits")
            with self.assertRaises(FileExistsError):
                station.draw(path, folder)
            self.assertEqual(board.read_text(), "current local edits")

    def test_tool_option_cannot_claim_success_if_it_is_missing(self):
        from unittest.mock import patch

        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            bundle = p / "local.zip"
            bundle.write_bytes(b"x")
            key = sha256(b"x").hexdigest()
            with patch.object(station, "manifest", return_value={"sha256": key, "bytes": 1}):
                with self.assertRaises((FileNotFoundError, ValueError)):
                    station.draw(bundle, p / "fresh", kicad=p / "missing")
                self.assertFalse((p / "fresh").exists())

    def test_a_board_failure_stops_before_drawing_schematics(self):
        from unittest.mock import patch

        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            bundle = p / "local.zip"
            bundle.write_bytes(b"x")
            key = sha256(b"x").hexdigest()
            with (
                patch.object(station, "manifest", return_value={"sha256": key, "bytes": 1}),
                patch.object(station, "unpack"),
                patch.object(station, "route", side_effect=ValueError("changed R7")),
                patch.object(station, "plot") as emit,
            ):
                result = station.draw(bundle, p / "fresh", engine="python")
            self.assertEqual(result["status"], "RETURN")
            self.assertEqual(result["release"], "BLOCKED")
            self.assertEqual(result["failed_at"], "board")
            self.assertFalse(result["signoff"])
            self.assertFalse(emit.called)
            self.assertEqual(station.ledger.read(p / "fresh" / "run.json"), result)

    @unittest.skipUnless(os.getenv("S44_STATION"), "registered outputs on a private second workstation")
    def test_returned_files_and_declared_steps(self):
        base = Path(os.environ["S44_STATION"])
        report = station.ledger.read(base / "run.json")
        self.assertEqual(report["status"], "HOLD")
        self.assertEqual(report["whole_drc"], "HISTORICAL_MATCH_ONLY")
        self.assertFalse(report["signoff"])
        self.assertEqual(report["release"], "BLOCKED")
        self.assertEqual(report["steps"], ["start", "board", "diagrams", "erc", "editor", "finish"])
        self.assertEqual(set(report["versions"]), {"R" + str(i) for i in range(6, 13)})
        for k in range(6, 13):
            self.assertEqual(
                report["versions"]["R" + str(k)], station.masks.facts("model" + str(k))["source"]
            )
        self.assertEqual(report["pcb_rnd"], "CHECKED")
        self.assertEqual(report["kicad"], "9.0.9")
        self.assertEqual(sum(t["sheets"] for t in report["reports"].values()), 66)
        self.assertEqual(sum(t["terminals"] for t in report["reports"].values()), 39724)
        self.assertEqual(sum(t["warnings"] for t in report["reports"].values()), 655)
        self.assertEqual(sum(t["errors"] for t in report["reports"].values()), 0)
        self.assertEqual(station.verify_products(base, True), 78)
