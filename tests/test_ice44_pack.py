from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from ice44 import pack


class PracticeArchives(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.sub = self.base / "r6"
        self.sub.mkdir()
        self.src = self.sub / "text.bin"
        self.payload = (b"test layout\x00" * 175000) + b"\n"
        self.src.write_bytes(self.payload)
        (self.base / "empty.log").write_text("")
        (self.base / "not-included").write_text("private")
        self.zip = self.base / "trial.zip"
        self.plan = {"r6/text.bin": sha256(self.payload).hexdigest(), "empty.log": None}

    def test_deterministic_stream_and_confirm_recovered_file(self):
        m = pack.build(self.base, self.plan, self.zip)
        second = pack.build(self.base, dict(reversed(list(self.plan.items()))), self.base / "again.zip")
        self.assertEqual(m, second)
        self.assertEqual(list(m["entries"]), ["empty.log", "r6/text.bin"])
        self.assertEqual(m["raw"], len(self.payload))
        saved = self.base / "recovered"
        self.assertEqual(pack.verify(self.zip, m, {"r6/text.bin": saved}), 2)
        self.assertEqual(saved.read_bytes(), self.payload)
        with self.assertRaises(FileExistsError):
            pack.verify(self.zip, m, {"r6/text.bin": saved})
        with self.assertRaises(ValueError):
            pack.verify(self.zip, m, {"nonexistent": self.base / "unused"})
        with self.assertRaises(FileExistsError):
            pack.build(self.base, self.plan, self.zip)

    def test_no_implicit_wildcards_links_or_walk_up(self):
        (self.base / "link").symlink_to(self.sub)
        (self.sub / "token").symlink_to(self.src)
        for i, key in enumerate(
            [
                "",
                "../text.bin",
                "r6/../empty.log",
                "r6//text.bin",
                "/etc/hosts",
                r"r6\text.bin",
                "link/text.bin",
                "r6/token",
                "r6/.",
                "r6/./text.bin",
                "C:name",
            ]
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                pack.build(self.base, {key: None}, self.base / f"{i}.zip")
        self.assertFalse(list(self.base.glob("*.zip")))

    def test_missing_and_replaced_evidence_stops_packaging(self):
        self.src.write_bytes(b"altered")
        with self.assertRaises(ValueError):
            pack.build(self.base, self.plan, self.zip)
        self.assertFalse(self.zip.exists())
        self.src.unlink()
        with self.assertRaises(ValueError):
            pack.build(self.base, self.plan, self.zip)
        self.assertFalse(self.zip.exists())

    def test_verify_inner_and_outer_digests_and_member_set(self):
        m = pack.build(self.base, self.plan, self.zip)
        m["entries"]["empty.log"]["sha256"] = "f" * 64
        with self.assertRaises(ValueError):
            pack.verify(self.zip, m)
        with ZipFile(self.zip, "a") as f:
            f.writestr("unexpected", b"now")
        with self.assertRaises(ValueError):
            pack.verify(self.zip, m)
        m.update(sha256=sha256(self.zip.read_bytes()).hexdigest(), bytes=self.zip.stat().st_size)
        with self.assertRaises(ValueError):
            pack.verify(self.zip, m)
