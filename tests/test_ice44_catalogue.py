"""A searchable GitHub or Obsidian document must preserve the whole paired decision."""

from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from ice44.cases import catalogue, review, tree


class DecisionsInText(unittest.TestCase):
    def test_every_case_including_every_failure_is_searchable_without_html(self):
        bank = tree.load()
        failures = review.misses(bank)
        for vault in (True, False):
            text = catalogue.markdown(vault)
            self.assertEqual(len(re.findall(r"^### C\d{3}$", text, re.M)), 100)
            sections = re.split(r"^### (C\d{3})\n", text, flags=re.M)
            self.assertEqual(set(sections[1::2]), set(bank))
            for key, part in zip(sections[1::2], sections[2::2], strict=True):
                case = bank[key]
                for field in ("title", "right", "wrong", "cause", "repair", "test", "limit", "evidence"):
                    self.assertIn(case[field], part, key)
                self.assertIn("index.html#" + key + ")", part)
                for r in case["refs"]:
                    self.assertIn(r["label"] + "](", part)
                for linked in case["related"]:
                    self.assertIn("[[#" + linked if vault else "(#" + linked.lower() + ")", part)
                if key in failures:
                    for prop in ("question", "retry", "cause", "solution"):
                        self.assertIn(failures[key][prop], part)
            if vault:
                self.assertIn("[[08-IceCube交换主板", text)
                self.assertIn(tree.HERE.as_uri(), text)
            else:
                self.assertNotIn("file://", text)
                self.assertEqual((tree.HERE / "CATALOG.md").read_bytes(), text.encode())

    def test_all_local_sources_and_internal_fragments_exist(self):
        text = catalogue.markdown(False)
        headings = set(h.lower() for h in re.findall(r"^##+ (.+)$", text, re.M))
        for uri in re.findall(r"\]\(([^)]+)\)", text):
            if uri.startswith("#"):
                self.assertIn(uri[1:], headings)
            elif not uri.startswith("https://"):
                p = (tree.HERE / uri.split("#")[0]).resolve()
                self.assertTrue(p.is_relative_to(tree.HERE.parent))
                self.assertTrue(p.is_file(), uri)

    def test_render_does_not_overwrite_review_notes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "09-笔记.md"
            catalogue.write(path, True)
            self.assertEqual(path.read_text(), catalogue.markdown(True))
            path.write_bytes(b"operator note")
            with self.assertRaises(FileExistsError):
                catalogue.write(path, True)
            self.assertEqual(path.read_bytes(), b"operator note")

    def test_full_booklet_includes_every_local_markdown_destination(self):
        from ice44.cases import booklet

        members = booklet.members()
        self.assertIn("cases/CATALOG.md", members)
        self.assertIn("guide.md", members)
        for member in members:
            if not member.endswith(".md"):
                continue
            file = tree.HERE.parent / member
            for uri in re.findall(r"\]\(([^)]+)\)", file.read_text()):
                if uri.startswith(("https://", "#")):
                    continue
                dest = (file.parent / uri.split("#")[0]).resolve().relative_to(tree.HERE.parent)
                self.assertIn(dest.as_posix(), members, uri)

    def test_tsc05_repair_preserves_before_after_neighbours_and_original_failed_choice(self):
        from ice44 import ledger, reference as ref

        base = tree.HERE.parent / "evidence"
        record = ledger.read(base / "rework35.json")
        before = ledger.read(base / "gaps5.json")
        reference = ledger.read(base / "repair.json")
        after = ledger.read(base / "gaps6.json")
        trial = record["corrected"]
        case = tree.load()["C035"]
        history = tree.replay(tree.load())["history"]
        self.assertEqual(record["before"]["source"], history[1]["source"])
        self.assertEqual(record["before"]["digest"], before["pairs"])
        self.assertEqual(record["error"]["cause"], case["cause"])
        self.assertEqual(record["error"]["repair"], case["repair"])
        self.assertEqual(record["error"]["failed_branch"], "control")
        self.assertEqual(record["error"]["status"], "REWORK")
        self.assertEqual(trial["status"], "REVIEW")
        self.assertEqual(trial["action"], case["right"])
        self.assertEqual(trial["matched_sha256"], reference["evidence"])
        self.assertEqual(record["reroute_files"]["new/repair.json"], ref.digest(base / "repair.json"))
        for k, h in trial["matched_sha256"].items():
            self.assertEqual(record["reroute_files"]["new/" + k], h)
        self.assertEqual(trial["other_pairs"], 1023)
        self.assertLess(trial["pre_mm"], before["threshold_mm"])
        self.assertGreater(trial["post_mm"], trial["minimum_mm"])
        self.assertGreater(trial["minimum_mm"], after["threshold_mm"])
        self.assertEqual(trial["other_reports"], after["per_pair_per_layer"]["below"])
        self.assertEqual(record["ui_replay"]["branch_history"], ["REWORK", "REWORK", "REVIEW"])
        self.assertEqual(record["ui_replay"]["observation"], "self-reported")
        self.assertEqual(record["remaining"], history[-1]["total"])
        self.assertEqual(record["release"], "BLOCKED")
        self.assertEqual(record["status"], "HOLD")
        self.assertFalse(record["signoff"])
