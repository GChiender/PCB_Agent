"""Exercise wrong, correct, and missing observations on the same decision graph."""

from contextlib import closing
from copy import deepcopy
from importlib.util import find_spec
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import unittest

from ice44 import reference as ref, search
from ice44.cases import tree


class Decisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank = tree.load()

    def test_source_coverage_keeps_wrong_inferences_separate_from_real_failures(self):
        self.assertGreaterEqual(len(self.bank), 89)
        self.assertEqual(
            {c["card"] for c in self.bank.values() if c["card"]}, {n["id"] for n in search.notes()}
        )
        self.assertEqual(self.bank["C035"]["kind"], "observed")
        self.assertEqual(self.bank["C077"]["kind"], "control")
        self.assertEqual(self.bank["C003"]["kind"], "inference")
        for case in self.bank.values():
            self.assertTrue(case["refs"])
            self.assertTrue(case["related"])
            self.assertIn(case["kind"], {"observed", "inference", "control"})
            for k in ("wrong", "right", "cause", "repair", "test", "limit", "evidence", "tags"):
                self.assertGreaterEqual(len(case[k]), 6, (case["id"], k))
            self.assertNotEqual(case["wrong"], case["right"])
        self.assertIn("ME99.3", str(self.bank["C035"]))

    def test_unpaired_branches_missing_or_untrusted_proof_fail(self):
        for key, changed in [
            ("wrong", ""),
            ("test", ""),
            ("repair", ""),
            ("right", self.bank["C035"]["wrong"]),
            ("kind", "accepted"),
            ("refs", []),
            ("related", ["C999"]),
            ("related", ["C035"]),
            ("id", "C034"),
            ("refs", [dict(label="secret", url="file:///outside", kind="lab")]),
        ]:
            rows = deepcopy(list(self.bank.values()))
            next(row for row in rows if row["id"] == "C035")[key] = changed
            with self.subTest(key=key), self.assertRaises(ValueError):
                tree.validate(rows)

    def test_all_branch_paths_retain_wrong_step_after_fixes_and_never_release(self):
        for key, c in self.bank.items():
            for choice, retest, want in [
                ("wrong", None, "REWORK"),
                ("wrong", "failed", "REWORK"),
                ("wrong", "matched", "REVIEW"),
                ("right", None, "REVIEW"),
                ("unknown", None, "HOLD"),
            ]:
                result = tree.decide(self.bank, key, choice, retest, "python")
                self.assertEqual(result["status"], want)
                self.assertEqual(result["release"], "BLOCKED")
                self.assertIs(result["signoff"], False)
                self.assertEqual(result["scenario"], c)
                self.assertEqual(result["steps"][:2], ["start", "observe"])
                self.assertEqual(result["steps"][-1], "stop")
                self.assertEqual(result["branch"], choice)
                self.assertEqual("repair" in result["steps"], choice == "wrong")
                if retest == "matched":
                    self.assertLess(result["steps"].index("repair"), result["steps"].index("correct"))
                    self.assertEqual(result["claim"], "PRACTICE_ONLY")
                if choice == "unknown":
                    self.assertNotIn("correct", result["steps"])
                    self.assertIn("missing", result["steps"])
        for key, choice, retest in [
            ("C000", "right", None),
            ("C035", "approve", None),
            ("C035", "right", "failed"),
            ("C035", "unknown", "matched"),
            ("C035", "wrong", "release"),
        ]:
            with self.assertRaises(ValueError):
                tree.decide(self.bank, key, choice, retest, "python")

    def test_search_matches_both_sides_and_actions_and_does_not_guess_an_unknown_id(self):
        with closing(tree.memory(self.bank)) as db:
            for q, want in [
                ("ME99.3", "C035"),
                ("V1077872", "C047"),
                ("PL3220.3", "C077"),
                ("ICE62", "C062"),
                ("C035-E", "C035"),
                ("C035-C", "C035"),
                ("C1000", None),
            ]:
                hits = tree.search(db, q)
                self.assertEqual(hits[0]["id"] if hits else None, want)
            for q in ["C999", "SVX991122QQ", "OR * NEAR ()", "   ", "ICE99"]:
                self.assertFalse(tree.search(db, q))
            for key, entry in self.bank.items():
                for column in ("wrong", "right", "repair", "test"):
                    self.assertEqual(tree.search(db, entry[column])[0]["id"], key, (key, column))

    def test_persisted_search_cannot_be_redirected_by_forged_source_or_index(self):
        with TemporaryDirectory() as t:
            output = Path(t) / "cases.sqlite"
            info = tree.build(self.bank, output)
            self.assertEqual(info["branches"], 2 * len(self.bank))
            self.assertEqual(info["scope"], "after-submission")
            with self.assertRaises(FileExistsError):
                tree.build(self.bank, output)
            with closing(tree.open_index(self.bank, output)) as db:
                self.assertEqual(tree.search(db, "ME99.3")[0]["id"], "C035")
            with closing(sqlite3.connect(output)) as db:
                db.execute("DELETE FROM choices WHERE case_id='C035' AND branch='wrong'")
                db.commit()
            with self.assertRaises(ValueError):
                tree.open_index(self.bank, output)

    @unittest.skipUnless(find_spec("langgraph"), "LangGraph installation")
    def test_langgraph_matches_python_repair_and_failure(self):
        for c in ["C005", "C030", "C035", "C044", "C077", "C086"]:
            for choice, t in [
                ("wrong", "failed"),
                ("wrong", "matched"),
                ("right", None),
                ("unknown", None),
            ]:
                answers = [
                    tree.decide(self.bank, c, choice, t, engine) for engine in ("python", "langgraph")
                ]
                self.assertEqual([a.pop("engine") for a in answers], ["python", "langgraph"])
                self.assertEqual(*answers)

    def test_integration_has_no_blind_fallback(self):
        def run(*args):
            return subprocess.run(
                [ref.HERE.parent / "pcb", "ice", *args],
                cwd=ref.HERE,
                capture_output=True,
                timeout=35,
                env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
            )

        self.assertEqual(run("prompt").stdout, (ref.HERE / "PROMPT.md").read_bytes())
        hit = run("cases", "find", "U1.E99")
        self.assertEqual(hit.returncode, 0, hit.stderr)
        self.assertEqual(json.loads(hit.stdout)["results"][0]["id"], "C047")
        wrong = run("--engine", "python", "cases", "walk", "C035", "wrong", "--retest", "failed")
        self.assertEqual(wrong.returncode, 0, wrong.stderr)
        self.assertEqual(json.loads(wrong.stdout)["status"], "REWORK")
        for fields in [
            ("--blind", "cases", "find", "V1077872"),
            ("cases", "find", "ME99.3", "--blind"),
            ("prompt", "cases"),
        ]:
            result = run(*fields)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)


class CaseReplay(unittest.TestCase):
    def test_actual_revisions_keep_failure_and_peer_links(self):
        bank = tree.load()
        report = tree.replay(bank)
        self.assertEqual(report["claim"], "HISTORICAL_EVIDENCE_ONLY")
        self.assertFalse(report["signoff"])
        self.assertEqual(report["status"], "HOLD")
        self.assertEqual(report["release"], "BLOCKED")
        history = report["history"]
        self.assertEqual(
            [r["total"] for r in history], [6700, 6692, 6690, 6690, 6678, 632, 632, 621, 621]
        )
        self.assertEqual([int(r["cases"][0][1:]) for r in history], [30, 35, 47, 48, 50, 52, 53, 62, 86])
        self.assertEqual([r["delta"] for r in history], [None, -8, -2, 0, -12, -6046, 0, -11, 0])
        self.assertEqual(len({r["source"] for r in history}), 9)
        self.assertEqual(tree.replay(bank, 5)["history"], history[:2])
        self.assertEqual(tree.replay(bank, 5)["status"], "REWORK")
        for c in bank.values():
            for to in c["related"]:
                self.assertIn(c["id"], bank[to]["incoming"])
        for bad in (True, 3, 13, "5"):
            with self.assertRaises(ValueError):
                tree.replay(bank, bad)

    def test_corrupt_shadow_data_is_detected_even_if_scenario_and_registry_are_intact(self):
        bank = tree.load()
        with TemporaryDirectory() as d:
            out = Path(d) / "study.sqlite"
            tree.build(bank, out)
            with closing(sqlite3.connect(out)) as db:
                db.execute(
                    "UPDATE words_data SET block=x'1234' WHERE id=(SELECT max(id) FROM words_data)"
                )
                db.commit()
            with self.assertRaises(ValueError):
                tree.open_index(bank, out)

    def test_no_suggestion_for_unknown_identifiers_or_question_words(self):
        with closing(tree.memory(tree.load())) as db:
            for q in (
                "为什么",
                "怎么做",
                "如何处理",
                "有没有",
                "未注册件 XYZ991.A0018",
                "U1.ZYX987",
                "TSC77_TD88P",
                "C035-F",
                "ICE185",
            ):
                with self.subTest(q=q):
                    self.assertEqual([c["id"] for c in tree.search(db, q)], [])


class RetrievalReview(unittest.TestCase):
    def test_keep_correct_false_and_missed_results_separate_from_the_exam(self):
        from ice44.cases import review

        bank = tree.load()
        bad = review.misses(bank)
        self.assertEqual(len(bad), 13)
        self.assertEqual(bad["C024"]["tracks"]["hybrid"]["top"], "C076")
        self.assertEqual(bad["C010"]["tracks"]["hybrid"]["rank"], 2)
        self.assertEqual(bad["C016"]["tracks"]["hybrid"]["rank"], 1)
        self.assertEqual(len({i["question"] for i in bad.values()}), 13)
        with closing(tree.memory(bank)) as db:
            for key, x in bad.items():
                self.assertGreater(len(x["cause"]), 8)
                self.assertGreater(len(x["solution"]), 8)
                self.assertEqual(tree.search(db, x["retry"])[0]["id"], key)
                self.assertEqual(tree.search(db, x["retry"])[0]["test"], bank[key]["test"])
                self.assertIn(x["group"], ["development", "reserve"])
                self.assertTrue(any(s["rank"] != 1 for s in x["tracks"].values()))

    def test_frozen_scores_and_execution_receipt_have_current_sources(self):
        from ice44.cases import review

        bank = tree.load()
        info = review.evidence()
        self.assertEqual(info["bank"], tree.DATA)
        self.assertEqual(info["refs"], sum(len(c["refs"]) for c in bank.values()))
        self.assertEqual(info["paths"]["paths"], 5 * len(bank))
        self.assertEqual(info["paths"]["results"], dict(REVIEW=200, REWORK=200, HOLD=100))
        self.assertTrue((set(info["kinds"])) == set(tree.KINDS))
        self.assertEqual(info["directed_links"], sum(len(c["related"]) for c in bank.values()))
        self.assertEqual(info["passages"]["vectors"], 2 * len(bank))
        self.assertLessEqual(info["passages"]["longest"], 512)
        self.assertEqual(info["passages"]["sha256"], info["private"]["S44-case-vectors.sqlite"])
        self.assertFalse(info["signoff"])
        seen = set()
        with closing(tree.memory(bank)) as db:
            for tag in ("development", "reserve"):
                group = info[tag]
                questions = json.loads((tree.HERE / group["file"]).read_bytes())
                self.assertEqual(group["sha256"], ref.digest(tree.HERE / group["file"]))
                for (gold, q), (wanted, results) in zip(questions, group["fts"]["results"], strict=True):
                    self.assertNotIn(gold, seen)
                    seen.add(gold)
                    self.assertEqual(gold, wanted)
                    self.assertEqual([c["id"] for c in tree.search(db, q)], results, q)
                for engine in ("fts", "hybrid"):
                    data = group[engine]
                    self.assertEqual(data["top"], sum(k in hits[:1] for k, hits in data["results"]))
                    self.assertEqual(data["top3"], sum(k in hits[:3] for k, hits in data["results"]))
        self.assertEqual(len(seen), 72)

    def test_offline_page_embeds_the_same_decisions(self):
        from ice44.cases import render

        page = render.html()
        self.assertEqual((tree.HERE / "index.html").read_bytes(), page.encode())
        self.assertNotIn("<script src=", page)
        self.assertIn("ME99.3", page)
        self.assertIn("C099", page)


class ExportedChoice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank = tree.load()

    def example(self):
        from ice44.cases import render

        data = render.packet()
        return dict(
            scenario=data["bank"]["C035"],
            events=[data["states"][name] for name in ("wrong", "failed", "matched")],
            scope="after-submission",
            release="BLOCKED",
            claim="PRACTICE_ONLY",
            signoff=False,
            source=data["sha"],
            observation="self-reported",
            revision=5,
            retrieval=None,
        )

    def test_replay_user_export_with_fail_and_retry(self):
        from ice44.cases import review

        payload = self.example()
        with TemporaryDirectory() as name:
            path = Path(name) / "walk.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            original = path.read_bytes()
            outcome = review.verify(self.bank, path, "python")
            self.assertEqual(outcome["observation"], "self-reported")
            self.assertEqual(outcome["branch_history"], ["REWORK", "REWORK", "REVIEW"])
            self.assertEqual(outcome["release"], "BLOCKED")
            self.assertEqual(outcome["status"], "REVIEW")
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(outcome["sha256"], ref.digest(path))
            a = subprocess.run(
                [ref.HERE.parent / "pcb", "ice", "--engine", "python", "cases", "verify", path],
                capture_output=True,
                timeout=20,
            )
            self.assertEqual(a.returncode, 0, a.stderr)
            self.assertEqual(json.loads(a.stdout), outcome)

    def test_reject_modified_action_proof_branch_order_or_signed_claim(self):
        from ice44.cases import review

        d = self.example()
        with TemporaryDirectory() as name:
            path = Path(name) / "walk.json"
            for change in (
                dict(source="fake"),
                dict(scenario=dict(d["scenario"], test="ok")),
                dict(events=[]),
                dict(events=d["events"][1:]),
                dict(revision=12),
                dict(revision=True),
                dict(signoff=True),
                dict(release="PASS"),
                dict(signoff=0),
                dict(accepted=True),
                dict(retrieval={}),
                dict(events=[dict(d["events"][0], steps=["start", "stop"])]),
                dict(events=[dict(d["events"][0], signoff=True)]),
            ):
                path.write_text(json.dumps(dict(d, **change)), encoding="utf-8")
                with self.assertRaises(ValueError):
                    review.verify(self.bank, path, "python")
            path.write_text('{"release":"PASS",' + json.dumps(d)[1:], encoding="utf-8")
            with self.assertRaises(ValueError):
                review.verify(self.bank, path, "python")


class CaseBook(unittest.TestCase):
    def test_offline_archive_contains_links_but_no_local_path_or_outside_board(self):
        from ice44.cases import booklet
        from ice44 import pack
        from zipfile import ZipFile

        entries = booklet.members()
        self.assertIn("cases/index.html", entries)
        self.assertIn("evidence/gaps6.json", entries)
        self.assertIn("evidence/whole.json", entries)
        self.assertNotIn("output/S44.lht", entries)
        self.assertTrue(
            all(
                Path(k).suffix in {".json", ".html", ".py", ".md", ".cjs", ".sha256", ".txt"}
                for k in entries
            )
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "example.zip"
            data = booklet.make(path)
            self.assertEqual(pack.verify(path, data), len(entries))
            with ZipFile(path) as zipfile:
                self.assertEqual(
                    zipfile.read("cases/index.html"), (tree.HERE / "index.html").read_bytes()
                )
            with self.assertRaises((FileExistsError, ValueError)):
                booklet.make(path)

    def test_recalculate_all_saved_decisions_with_python(self):
        from ice44.cases import assess, review

        a = assess.exercise("python")
        b = review.evidence()["paths"]
        self.assertEqual(a["sha256"], b["sha256"])
        self.assertEqual(a["results"], b["results"])
        self.assertEqual(a["paths"], 500)
