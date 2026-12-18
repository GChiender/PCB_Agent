import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from ice44 import flow, reference as ref, search


class DecisionStudy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.scratch = Path(self.tmp.name)

    def call(self, action="check", **kwargs):
        return flow.execute(action, engine="python", **kwargs)

    def test_prompt_is_available_without_an_answer_or_study_materials(self):
        folder = self.scratch / "empty"
        folder.mkdir()
        shutil.copy(ref.HERE / "PROMPT.md", folder)
        with (
            patch("ice44.search.query", side_effect=AssertionError),
            patch("ice44.reference.frozen", side_effect=AssertionError),
        ):
            result = self.call("prompt", root=folder)
        self.assertEqual(result["text"].encode(), (folder / "PROMPT.md").read_bytes())
        self.assertNotIn("score", result)
        self.assertNotIn("IceCube", result["text"])
        self.assertEqual(result["steps"], ["start", "prompt"])
        (folder / "PROMPT.md").write_text("new problem")
        self.assertEqual(self.call("prompt", root=folder)["status"], "RETURN")
        for extra in [
            dict(term="look up"),
            dict(file=self.scratch / "notes"),
            dict(through=6),
            dict(out=self.scratch / "draft"),
        ]:
            with self.assertRaises(ValueError):
                self.call("prompt", **extra)

    def test_no_dispatch_to_production_or_self_approval(self):
        for word in [
            "publish",
            "approve",
            "sign",
            "release",
            "send",
            "fab",
            "ssh",
            "upload",
            "draw-r12",
            "",
        ]:
            with self.assertRaises(ValueError):
                self.call(word)
        with self.assertRaises(TypeError):
            self.call(signoff=True)
        for kwargs in [
            {"engine": "other"},
            {"engine": "python", "through": 0},
            {"engine": "python", "through": 13},
        ]:
            with self.assertRaises(ValueError):
                flow.execute("check", **kwargs)

    def test_wrong_frozen_input_or_missing_evidence_stops_before_retrieval(self):
        root = self.scratch / "trial"
        root.mkdir()
        for key in ("PROMPT.md", "attempt", "evidence", "proof.sha256"):
            p = ref.HERE / key
            if p.is_dir():
                shutil.copytree(p, root / key)
            else:
                shutil.copy(p, root)
        with patch("ice44.search.query", side_effect=AssertionError):
            (root / "attempt/answer.json").write_bytes(b"{}")
            data = self.call("find", root=root, term="09:55")
            self.assertEqual(data["status"], "RETURN")
            self.assertIn("freeze", data["steps"])
            self.assertNotIn("lookup", data["steps"])
            shutil.copy(ref.HERE / "attempt/answer.json", root / "attempt")
            (root / "evidence/whole.json").unlink()
            self.assertEqual(self.call(root=root)["status"], "RETURN")

    def test_revision_mismatch_missing_layer_or_approval_claim_fails(self):
        def get(name):
            return json.loads((ref.HERE / f"evidence/{name}.json").read_bytes())

        model = get("model12")
        result = get("whole")["R12"]
        for change in [
            dict(layers=model["layers"][:-1]),
            dict(electrical_signoff=True),
            dict(layers=model["layers"][::-1]),
            dict(release="OK"),
            dict(source="a" * 64),
        ]:
            with self.assertRaises(ValueError):
                flow.validate_revision(12, dict(model, **change), result)
        for change in [
            dict(total=0),
            dict(revision="S44-R11"),
            dict(editor_input="a" * 64),
            dict(clear=True),
            dict(rats=1),
            dict(release="OK"),
        ]:
            with self.assertRaises(ValueError):
                flow.validate_revision(12, model, dict(result, **change))

    def test_early_engineering_failure_cannot_be_converted_to_pass(self):
        r4 = self.call(through=4)
        self.assertEqual((r4["status"], r4["release"]), ("REWORK", "BLOCKED"))
        self.assertEqual(r4["history"][0]["short_pairs"], 6)
        self.assertEqual(r4["history"][0]["rats"], 0)
        self.assertNotIn("grade", r4["steps"])
        self.assertEqual(r4["history"][0]["decision"], "ISOLATE_SHORTS")
        self.assertNotIn("lookup", r4["steps"])
        self.assertEqual(self.call(through=11)["history"][-1]["decision"], "VERIFY_LAYER_RINGS")

    def test_complete_history_records_repairs_and_open_drill_evidence(self):
        r = self.call()
        self.assertEqual((r["status"], r["release"]), ("HOLD", "BLOCKED"))
        self.assertEqual([h["revision"] for h in r["history"]], list(range(4, 13)))
        self.assertEqual(
            [h["total"] for h in r["history"]], [6700, 6692, 6690, 6690, 6678, 632, 632, 621, 621]
        )
        self.assertEqual(r["drawing"], "PUBLIC_R2_REPLAY")
        self.assertEqual(r["full_board"], "EVIDENCE_ONLY")
        self.assertEqual(r["score"]["coverage"]["local_e5"], [11, 16, 24])
        self.assertFalse(r["signoff"])
        self.assertIn("engineer", r["missing"])
        self.assertIn("drill_depth", r["missing"])
        self.assertEqual(r["copper"]["excluded_contacts"], 36506)
        self.assertEqual(r["hole_reports"], 621)

    def test_warning_and_geometric_error_are_not_lost_between_shares(self):
        result = self.call()
        self.assertEqual((result["pin_map"]["errors"], result["pin_map"]["warnings"]), (0, 655))
        self.assertEqual(result["pin_map"]["matched_ids"], 655)
        self.assertFalse(result["outline"]["vertices_within_0_1_um"])
        self.assertEqual(result["coverage_keys"], 433789)
        for record in result["history"]:
            self.assertTrue(record["reason"])
            for key in record["evidence"]:
                self.assertTrue((ref.HERE / key).is_file())
        self.assertEqual(result["history"][-1]["issues"], {"pair hole": 621})

    def test_dropping_a_warning_denies_release_even_if_the_model_and_totals_match(self):
        from ice44 import verdict, ledger

        def tamper(p):
            d = ledger.read(p)
            if p.name == "pinmap.json":
                d["erc"]["matched_ids"] -= 1
            return d

        with patch.object(verdict, "read", side_effect=tamper):
            result = self.call()
        self.assertEqual(result["failed_at"], "grade")
        self.assertEqual(result["release"], "BLOCKED")
        self.assertEqual(result["status"], "RETURN")

    def test_exact_board_digest_and_pack_only_not_an_approval(self):
        fake = self.scratch / "R12.lht"
        fake.write_bytes(b"not that revision")
        self.assertEqual(self.call(file=fake)["status"], "RETURN")
        self.assertEqual(self.call(file=ref.HERE / "output/S44.lht")["status"], "RETURN")

    def test_draw_replays_only_in_fresh_destination(self):
        file = self.scratch / "practice.lht"
        self.assertEqual(self.call("draw", out=file)["status"], "PRACTICE")
        self.assertEqual(ref.digest(file), ref.digest(ref.HERE / "output/S44.lht"))
        file.write_bytes(b"keep my edit")
        self.assertEqual(self.call("draw", out=file)["status"], "RETURN")
        self.assertEqual(file.read_bytes(), b"keep my edit")

    def test_rankings_never_fill_in_an_object_or_release_decision(self):
        self.assertEqual(self.call("find", term="about 15:23")["status"], "NO_HIT")
        r = self.call("find", term="09:55")
        self.assertEqual((r["status"], r["result"][0]["id"]), ("REFERENCES", "ICE02"))
        self.assertNotIn("answer", r)
        bad = self.scratch / "bad.sqlite"
        search.build(bad)
        import sqlite3

        db = sqlite3.connect(bad)
        with db:
            db.execute("UPDATE registry SET sha='replaced'")
        db.close()
        self.assertEqual(self.call("find", term="09:55", file=bad)["status"], "RETURN")
        self.assertEqual(self.call("lookup", file=bad, term="U1.EG113")["status"], "RETURN")

    @unittest.skipUnless(importlib.util.find_spec("langgraph"), "LangGraph integration")
    def test_graph_matches_the_standalone_interpreter_on_accept_and_return(self):
        for action, kwargs in [
            ("prompt", {}),
            ("check", {}),
            ("check", dict(through=4)),
            ("check", dict(file=self.scratch / "missing")),
            ("find", dict(term="09:55")),
        ]:
            expected = self.call(action, **kwargs)
            actual = flow.execute(action, engine="langgraph", **kwargs)
            self.assertEqual(actual, dict(expected, engine="langgraph"))
