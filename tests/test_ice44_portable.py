import json
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from ice44 import portable, reference as ref


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attrs):
        if tag in ("a", "img"):
            self.paths.append(dict(attrs)["href" if tag == "a" else "src"])


class OfflineReview(TestCase):
    def test_every_resource_in_the_packet_is_linked_and_revision_bound(self):
        files = portable.files()
        reader = Links()
        html = portable.start(files)
        reader.feed(html)
        self.assertEqual(set(reader.paths), set(files) | {"SHA256SUMS"})
        self.assertNotIn("<script", html)
        self.assertIn("R8", html)
        self.assertIn("621", html)
        self.assertIn("禁止投产", html)
        self.assertEqual(
            files["r12/S44-R12.lht"],
            json.loads((ref.HERE / "evidence/model12.json").read_bytes())["source"],
        )
        for suffix in (".brd", ".stp", ".xls", ".exe", ".py"):
            self.assertFalse(any(k.endswith(suffix) for k in files))

    def test_validated_standalone_archive_rejects_changes_and_extra_files(self):
        with TemporaryDirectory() as directory:
            top = Path(directory)
            src = top / "source"
            src.mkdir()
            a = src / "drawing"
            a.write_bytes(b"board")
            (src / "unrelated").write_bytes(b"ignored")
            incoming = {"drawing": ref.digest(a)}
            dest = top / "delivery"
            result = portable.assemble(src, dest, incoming, "offline")
            with ZipFile(dest / "IceCube-S44-review.zip") as z:
                self.assertEqual(sorted(z.namelist()), ["SHA256SUMS", "Start.html", "drawing"])
                self.assertEqual(z.read("drawing"), b"board")
                self.assertIn(ref.digest(a), z.read("SHA256SUMS").decode())
            self.assertEqual(result["sha256"], ref.digest(dest / "IceCube-S44-review.zip"))
            with self.assertRaises(FileExistsError):
                portable.assemble(src, dest, incoming, "offline")
            a.write_bytes(b"other")
            with self.assertRaises(ValueError):
                portable.assemble(src, top / "bad", incoming, "offline")
            self.assertFalse((top / "bad").exists())
            with self.assertRaises(ValueError):
                portable.assemble(src, top / "unsafe", {"../file": "f" * 64}, "offline")
