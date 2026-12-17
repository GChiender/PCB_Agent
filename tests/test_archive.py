import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from cloud import archive


class PackTest(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.paths = []
        for f, data in [("a", b"abcdefghijk"), ("b", b"123456789"), ("c", b"")]:
            path = self.root / f
            path.write_bytes(data)
            self.paths.append((f, path))

    def test_roundtrip(self):
        def pack(run):
            out = self.root / run
            out.mkdir()

            def store(name, src, n, h):
                data = src.read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), h)
                self.assertEqual(len(data), n)
                (out / name).write_bytes(data)

            summary = archive.build(archive.inventory(self.paths), store, 8)
            self.assertEqual(summary["bytes"], 20)
            self.assertEqual(summary["parts"], 3)
            db = sqlite3.connect(out / "catalog.sqlite")
            self.addCleanup(db.close)
            for i, name in db.execute("SELECT id,path FROM files"):
                chunks = []
                for filename in db.execute(
                    "SELECT filename FROM spans JOIN parts ON parts.id=spans.part_id WHERE file_id=? ORDER BY offset",
                    (i,),
                ):
                    conn = sqlite3.connect(out / filename[0])
                    chunks.extend(
                        c[0]
                        for c in conn.execute(
                            "SELECT data FROM chunks WHERE file_id=? ORDER BY offset", (i,)
                        )
                    )
                    conn.close()
                self.assertEqual(b"".join(chunks), (self.root / name).read_bytes())
            return (out / "catalog.sqlite").read_bytes()

        self.assertEqual(pack("r1"), pack("r2"))

    def test_change_detected(self):
        rows = archive.inventory(self.paths)
        self.paths[1][1].write_bytes(b"X" * 9)
        uploaded = []
        with self.assertRaises(ValueError):
            archive.build(rows, lambda name, *a: uploaded.append(name), 8)
        self.assertNotIn("catalog.sqlite", uploaded)

    def test_publication_error(self):
        sent = []

        def fail(name, *a):
            sent.append(name)
            raise OSError("unverified")

        with self.assertRaises(OSError):
            archive.build(archive.inventory(self.paths), fail, 8)
        self.assertEqual(sent, ["part-0001.sqlite"])

    def test_outside_scope(self):
        for name in ("../user", "/tmp/test", "C:/Users", "a\\b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                archive.inventory([(name, self.paths[0][1])])

    def test_restore_press(self):
        import subprocess
        import sys
        import shutil

        base = Path(__file__).resolve().parents[1]
        key = "pcb-agent/output/press/press.kicad_pcb"
        src = base / "output/press/press.kicad_pcb"

        def keep(name, path, size, sha):
            shutil.copyfile(path, self.root / name)

        result = archive.build(archive.inventory([(key, src)]), keep, 8192)
        self.assertGreater(result["parts"], 1)
        out = self.root / "restored.kicad_pcb"
        cmd = [
            sys.executable,
            "-IB",
            base / "cloud/restore.py",
            self.root / "catalog.sqlite",
            "--file",
            key,
            "--out",
            out,
        ]
        r = subprocess.run(cmd, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(out.read_bytes(), src.read_bytes())
