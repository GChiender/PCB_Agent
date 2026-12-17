from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ice44 import reconstruct


class Rebuild(unittest.TestCase):
    def settings(self, root):
        return reconstruct.Inputs(
            *(
                root / name
                for name in ("ref", "reader", "talk", "eda", "objects", "masks", "kicad", "geo")
            )
        )

    def test_from_sources_to_final_proof(self):
        cfg = self.settings(Path("/data with spaces"))
        steps = list(reconstruct.steps(cfg))
        names = [s[2] for s in steps]
        self.assertEqual((names[0], names[-1]), ("ice44.compare", "ice44.repeat"))
        self.assertEqual(steps[0][-3], str(cfg.ref))
        self.assertIn(
            ("ice44.stitch", "editor", "check", "r12", str(cfg.eda), "--revision", "12"),
            [s[2:] for s in steps],
        )
        self.assertEqual(len([s for s in steps if s[2:4] == ("ice44.masks", "check")]), 2)
        self.assertLess(names.index("ice44.ringcheck"), names.index("ice44.core"))
        for name in ("tandem", "webs", "body", "density", "solidview", "pcie", "compare"):
            self.assertEqual(steps[names.index("ice44." + name)][0], str(cfg.geo))
        self.assertLess(names.index("ice44.core"), names.index("ice44.powerdraw"))
        self.assertFalse(any(".whole" in t for t in names))
        self.assertTrue(all(s[1] == "-m" and s[2].startswith("ice44.") for s in steps))

    def test_existing_or_public_output_rejected_before_execution(self):
        with TemporaryDirectory() as name:
            root = Path(name)
            for dest in [root, reconstruct.ref.HERE / "should-stay-empty"]:
                with self.assertRaisesRegex(ValueError, "new private"):
                    reconstruct.run(self.settings(root), dest)
            self.assertFalse(list(root.iterdir()))

    def test_missing_inputs_cannot_leave_partial_output(self):
        with TemporaryDirectory() as name:
            root = Path(name)
            with self.assertRaisesRegex(ValueError, "invalid file"):
                reconstruct.run(self.settings(root), root / "fresh")
            self.assertFalse(list(root.iterdir()))

    def test_archived_parser_matches_code_and_license_without_git_metadata(self):
        import hashlib
        from ice44 import compare, reference

        with TemporaryDirectory() as name:
            root = Path(name)
            (root / "src").mkdir()
            files = [root / "LICENSE", root / "src/a.cc"]
            for p in files:
                p.write_text(p.name)
            expected = hashlib.sha256(
                "".join(f"{reference.digest(p)}  {p.relative_to(root)}\n" for p in files).encode()
            ).hexdigest()
            self.assertEqual(compare.reader_digest(root), expected)
            (root / "src/extra").write_text("new")
            self.assertNotEqual(compare.reader_digest(root), expected)
            (root / "src/extra").unlink()
            files[0].write_text("other")
            self.assertNotEqual(compare.reader_digest(root), expected)
            (root / "src/link").symlink_to(root / "src")
            with self.assertRaises(ValueError):
                compare.reader_digest(root)
