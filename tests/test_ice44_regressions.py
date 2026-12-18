"""Negative cases found in independent review. Work only on throwaway copies."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ice44 import reference as ref, search, whole, third
from test_ice44_whole import BASE


class NativeReplay(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.record = json.loads((ref.HERE / "evidence/model12.json").read_bytes())
        self.saved = self.path / "rats.lht"
        self.saved.write_bytes(b"ha:pcb-rnd-board-v8 {\n}\n")
        self.log = self.path / "whole.log"
        self.log.write_text(BASE)
        # Focus on the association after verify() has accepted the editor input.
        guard = patch.object(whole, "verify", return_value=(self.path / "input", self.record))
        guard.start()
        self.addCleanup(guard.stop)

    def evaluate(self, **kw):
        return whole.evaluate(self.path, 12, self.path, **kw)

    def test_header_is_not_an_earlier_board_or_a_new_editor_return(self):
        self.saved.write_bytes(b"ha:pcb-rnd-board-v8 {\n")
        with self.assertRaises(ValueError):
            self.evaluate()
        with patch.object(whole, "execute"), self.assertRaises(ValueError):
            self.evaluate(eda=Path("mock-eda"))

    def test_replay_checks_unchanged_rats_even_when_both_versions_have_621_reports(self):
        entries = json.loads((ref.HERE / "evidence/whole.json").read_bytes())
        older, newer = entries["R11"], entries["R12"]
        self.assertEqual(older["total"], newer["total"])
        self.assertNotEqual(older["rats_sha256"], newer["rats_sha256"])
        (self.path / "findings.json").write_text(json.dumps(older))
        original = ref.digest
        with patch.object(
            ref, "digest", lambda p: older["rats_sha256"] if p == self.saved else original(p)
        ):
            with self.assertRaises(ValueError):
                self.evaluate()

    def test_replay_binds_log_to_drawing_and_to_actual_measurements(self):
        expected = dict(
            whole.parse(BASE, 0),
            revision=self.record["revision"],
            source=self.record["source"],
            editor_input=self.record["roundtrip"]["evidence"]["roundtrip.lht"],
            progress_nets=0,
            rules_mm=whole.guided.RULES,
            rats_sha256=ref.digest(self.saved),
            log_sha256=ref.digest(self.log),
        )
        existing = whole.ledger.read

        def load(p):
            return {"R12": expected} if p.name == "whole.json" else existing(p)

        stamp = self.path / "findings.json"
        with patch.object(whole.ledger, "read", load):
            stamp.write_text(json.dumps(expected))
            self.assertEqual(self.evaluate(), expected)
            for delta in (
                {"revision": "S44-R11"},
                {"total": 0},
                {"source": "a" * 64},
                {"release": "PASS"},
            ):
                stamp.write_text(json.dumps(dict(expected, **delta)))
                with self.subTest(delta=delta), self.assertRaises(ValueError):
                    self.evaluate()
            stamp.write_text(json.dumps(expected))
            self.log.write_text(BASE.replace("540/55918", "541/55918"))
            with self.assertRaises(ValueError):
                self.evaluate()
            stamp.unlink()
            with self.assertRaises((OSError, ValueError)):
                self.evaluate()
            # A genuinely new invocation may emit progress at different instants.
            with patch.object(whole, "execute"):
                new = self.evaluate(eda=Path("mock-eda"))
            self.assertEqual(new, dict(expected, log_sha256=ref.digest(self.log)))

    def test_copy_of_tagged_log_is_not_an_independent_check(self):
        plain = "DRC: 12/12 invalid_text_chars -1/-1\n1: pair hole: overlapping holes\nwithin (x) mil\npadstack holes overlap\n\n"
        tagged = plain.replace("1: pair", "S44_OBJECTS 1 0:208 1:301\n1: pair")
        with self.assertRaises(ValueError):
            third.agree(plain, tagged, tagged)


class ReviewedNotes(unittest.TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base = Path(t.name) / "ice44"
        shutil.copytree(ref.HERE, self.base, ignore=shutil.ignore_patterns("__pycache__"))
        for ctx in (
            patch.object(ref, "HERE", self.base),
            patch.object(search, "SOURCE", self.base / "notes.json"),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_direct_build_and_query_refuse_changed_card_with_same_id(self):
        path = self.base.parent / "fresh.sqlite"
        data = json.loads(search.SOURCE.read_bytes())
        data[0]["evidence"] = "unverified text"
        search.SOURCE.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            search.build(path)
        self.assertFalse(path.exists())
        with self.assertRaises(ValueError):
            search.query("ICE01")

    def test_study_index_cannot_hide_a_changed_measurement_or_session(self):
        index = self.base.parent / "prior.sqlite"
        search.build(index)
        for key in ("whole", "session"):
            p = self.base / "evidence" / (key + ".json")
            data = p.read_bytes()
            p.write_bytes(data + b"\n")
            with self.subTest(key=key), self.assertRaises(ValueError):
                search.query("ICE01", index)
            p.write_bytes(data)
        self.assertEqual(search.query("ICE01", index)[0]["id"], "ICE01")
