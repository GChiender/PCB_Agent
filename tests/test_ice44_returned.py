"""The returned master was drawn on Windows, then re-opened and checked twice on Linux."""

from pathlib import Path
import os
from tempfile import TemporaryDirectory
import unittest

from ice44 import reference as ref
from ice44.tools import returned


class RecheckedReturn(unittest.TestCase):
    def test_allow_just_one_stat_timestamp_and_nothing_else(self):
        trail = b"\t\tdate={2026-12-18 01:47:27 UTC}\n\t\tbuilt=0\n"
        other = trail.replace(b"01:47", b"13:35")
        self.assertEqual(returned.normalized(trail), returned.normalized(other))
        self.assertNotEqual(returned.normalized(trail), returned.normalized(other.replace(b"=0", b"=1")))
        for invalid in (trail + trail, trail[5:], b"", trail.replace(b"01:47", b"25:76")):
            with self.assertRaises(ValueError):
                returned.normalized(invalid)

    def test_new_executions_preserve_the_ordered_findings_and_all_positions(self):
        data = returned.saved()
        self.assertEqual(data["windows_editor"], "NOT_RUN")
        self.assertEqual(data["where"], "Linux")
        self.assertEqual(data["source"], returned.fact("win_station")["model"])
        self.assertEqual(data["terminal_checks"], 78)
        self.assertEqual(data["status"], "HOLD")
        self.assertIs(data["signoff"], False)
        self.assertEqual(data["release"], "BLOCKED")
        loc = returned.fact("locations12")
        self.assertEqual(data["positions"], loc["index"])
        self.assertEqual((data["findings"], data["objects"]), (621, 1242))
        logs = {loc["plain"], loc["tagged"], returned.fact("third12")["rebuilt"]["log_sha256"]}
        for key in ("plain", "tagged"):
            run = data[key]
            self.assertEqual(run, dict(returned.fact("whole")["R12"], log_sha256=run["log_sha256"]))
            logs.add(run["log_sha256"])
        self.assertEqual(len(logs), 5)
        self.assertEqual(set(data["archive"]["entries"]), set(returned.MEMBERS))
        self.assertFalse(any("ssh" in k or "private" in k for k in returned.MEMBERS))

    @unittest.skipUnless(os.getenv("S44_PORTABLE"), "actual returned archives")
    def test_check_all_saved_bytes_and_reject_changed_packet(self):
        folder = Path(os.environ["S44_PORTABLE"])
        data = returned.saved()
        self.assertEqual(returned.verify(folder / returned.NAME), len(returned.MEMBERS))
        self.assertEqual(ref.digest(folder / "Windows/S44-R12.lht"), data["source"])
        with TemporaryDirectory() as name:
            path = Path(name) / returned.NAME
            path.write_bytes(b"forged")
            with self.assertRaises(ValueError):
                returned.verify(path)
