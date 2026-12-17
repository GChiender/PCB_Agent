"""Exercise only local files and a fake DSM session. No network calls."""

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from cloud import transport as t

REL = "2026-12-16/图像/PCB-Agent-1a2b3c4d5e6f7890/part-0001.sqlite"
BODY = b"SQLite format 3\0demo"
EXPECTED = len(BODY), hashlib.sha256(BODY).hexdigest()


class Challenge(RuntimeError):
    def __init__(self, code):
        self.code = code


class Transfer(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.file = Path(scratch.name) / "x.sqlite"
        self.file.write_bytes(BODY)
        self.module = Mock(ROOT="/home/example", HOST="192.0.2.1", APIError=Challenge)
        self.dsm = self.module.DSM.return_value
        self.dsm.physical = "/volume1/homes/test/example"
        self.dsm.root_ok = True
        self.dsm.check.side_effect = [None, EXPECTED]
        self.dsm.add.side_effect = lambda rel, src: self.assertEqual(src.read_bytes(), BODY)
        for p in (
            patch.object(t, "_client", return_value=self.module),
            patch("sys.stdin.isatty", return_value=True),
            patch("builtins.input", return_value="testuser"),
            patch("builtins.print"),
            patch("getpass.getpass", side_effect=["dummy", "123456"]),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_new_then_reuse(self):
        self.dsm.check.side_effect = [None, EXPECTED, EXPECTED]
        with t.NAS() as sink:
            self.assertEqual(sink.publish(REL, self.file, *EXPECTED), "added")
            self.assertEqual(sink.publish(REL, self.file, *EXPECTED), "reused")
        self.dsm.add.assert_called_once()
        self.assertEqual(self.dsm.check.call_count, 3)
        self.dsm.close.assert_called_once()

    def test_bad_path_rejected_before_transfer(self):
        with t.NAS() as sink:
            for path in (
                REL.replace("12-16", "02-30"),
                REL.replace("图像", "运控"),
                REL.replace("PCB-Agent", "x"),
                REL + "../catalog.sqlite",
                REL.replace("part-0001", "part-00010"),
                REL.replace(".sqlite", ".json"),
            ):
                with self.subTest(rel=path), self.assertRaises(ValueError):
                    sink.publish(path, self.file, *EXPECTED)
        self.dsm.check.assert_not_called()
        self.dsm.add.assert_not_called()

    def test_missing_real_directory(self):
        self.dsm.physical = None
        with self.assertRaises(PermissionError), t.NAS():
            self.fail("root not verified")
        self.dsm.close.assert_called_once()

    def test_challenge(self):
        self.dsm.login.side_effect = [Challenge(403), None]
        with t.NAS():
            self.dsm.login.assert_called_with("testuser", "dummy", "123456")

    def test_wrong_login_no_retry(self):
        self.dsm.login.side_effect = Challenge(400)
        with self.assertRaises(Challenge), t.NAS():
            self.fail("unexpected login")
        self.dsm.login.assert_called_once()
        self.dsm.close.assert_called_once()

    def test_probe_has_no_auth(self):
        self.assertTrue(t.probe()["tls_verified"])
        self.module.Pinned.return_value.connect.assert_called_once()
        self.module.Pinned.return_value.close.assert_called_once()
        self.module.DSM.assert_not_called()

    def test_conflict_no_write(self):
        self.dsm.check.side_effect = [(len(BODY), "0" * 64)]
        with t.NAS() as sink, self.assertRaises(FileExistsError):
            sink.publish(REL, self.file, *EXPECTED)
        self.dsm.add.assert_not_called()

    def test_postcheck_required(self):
        self.dsm.check.side_effect = [None, None]
        with t.NAS() as sink, self.assertRaises(IOError):
            sink.publish(REL, self.file, *EXPECTED)
        self.dsm.add.assert_called_once()

    def test_frozen_content(self):
        self.file.write_bytes(b"x" * len(BODY))
        with t.NAS() as sink, self.assertRaises(ValueError):
            sink.publish(REL, self.file, *EXPECTED)
        self.dsm.add.assert_not_called()

    def test_no_retry_after_uncertain_write(self):
        self.dsm.add.side_effect = TimeoutError()
        with t.NAS() as sink, self.assertRaises(TimeoutError):
            sink.publish(REL, self.file, *EXPECTED)
        self.dsm.add.assert_called_once()
        self.dsm.close.assert_called_once()

    def test_tls_before_login(self):
        self.dsm.conn.connect.side_effect = PermissionError()
        with self.assertRaises(PermissionError), t.NAS():
            self.fail("unexpected login")
        self.dsm.login.assert_not_called()

    def test_source_path_replacement(self):
        def switch_path(rel):
            self.file.unlink()
            self.file.write_bytes(b"replacement")
            return None

        responses = iter([switch_path, lambda _rel: EXPECTED])
        self.dsm.check.side_effect = lambda rel: next(responses)(rel)
        with t.NAS() as sink:
            self.assertEqual(sink.publish(REL, self.file, *EXPECTED), "added")
        self.assertEqual(self.file.read_bytes(), b"replacement")


class Integrity(unittest.TestCase):
    def test_refuse_changed_client_before_loading(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "replaced.py"
            path.write_text('raise AssertionError("executed unverified code")')
            with patch.object(t, "_CLIENT_PATH", path), self.assertRaises(PermissionError):
                t.probe()

    def test_refuse_non_interactive_login(self):
        with patch("sys.stdin.isatty", return_value=False), patch.object(t, "_client") as module:
            with self.assertRaises(RuntimeError), t.NAS():
                self.fail("should reject non-TTY")
            module.assert_not_called()
