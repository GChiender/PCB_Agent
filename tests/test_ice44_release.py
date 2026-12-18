"""Recheck the public/private boundary and readback evidence without a NAS login."""

from hashlib import sha256
import gzip
import json
from pathlib import Path
import re
import unittest

from ice44 import ledger, portable, reference as ref, verdict

ROOT = ref.HERE
SHA = r"[0-9a-f]{64}"


def data(name):
    return ledger.read(ROOT / "evidence" / (name + ".json"))


class StudyDelivery(unittest.TestCase):
    def test_only_the_proxy_drawing_and_public_material_are_distributed(self):
        # A directory export must work even if the user didn't fetch the Git history.
        allowed = {
            ".css",
            ".html",
            ".js",
            ".cjs",
            ".cpp",
            ".md",
            ".py",
            ".csv",
            ".json",
            ".sha256",
            ".txt",
        }
        permitted = {
            "tools/build-wide",
            "attempt/SHA256SUMS",
            "output/S44.lht",
            "evidence/editor.stat",
            "evidence/stackup.tdx",
            "evidence/nets.tdx",
        }
        records = (ROOT / "proof.sha256").read_text("ascii").splitlines()
        proof = {key: digest for digest, key in (s.split("  ") for s in records)}
        self.assertEqual(len(proof), len(records))
        self.assertEqual(ref.digest(ROOT / "proof.sha256"), verdict.PROOF)
        self.assertTrue(ref.frozen())
        self.assertEqual(verdict.seal(ROOT), verdict.PROOF)
        logs = 0
        for p in ROOT.rglob("*"):
            key = p.relative_to(ROOT).as_posix()
            if "__pycache__" in p.parts:
                continue
            self.assertFalse(p.is_symlink(), key)
            if p.is_dir():
                continue
            self.assertFalse(any(s.startswith(".") for s in Path(key).parts), key)
            raw = p.read_bytes()
            if p.suffix == ".gz":
                self.assertIn(key, proof, key)
                raw = gzip.decompress(raw)
                logs += 1
            else:
                self.assertTrue(key in permitted or p.suffix in allowed, key)
            if p.suffix == ".json":
                json.loads(raw)
            for signature in (
                rb"/home/[^/\s]+/",
                rb"/tmp/pcb[._-]",
                rb"github_pat_\w{16,}",
                rb"gh[pousr]_[a-zA-Z0-9]{20,}",
                rb"://[^/\s@]+:[^/\s@]+@",
                rb"-----BEGIN [^\n]*PRIVATE KEY-----",
            ):
                self.assertIsNone(re.search(signature, raw), key)
        self.assertEqual(logs, 9)
        self.assertNotIn(data("model12")["source"], [ref.digest(ROOT / "output/S44.lht")])

    def test_review_folder_and_published_private_inventory_agree(self):
        packet = data("packet")
        known = portable.files()
        listed = packet["entries"]
        self.assertEqual(set(listed), set(known) | {"Start.html", "SHA256SUMS"})
        self.assertEqual(sum(row["bytes"] for row in listed.values()), packet["raw"])
        self.assertEqual(len(known), 16)
        self.assertEqual(
            sha256(portable.start(known).encode("utf-8")).hexdigest(), listed["Start.html"]["sha256"]
        )
        for key, want in known.items():
            self.assertEqual(listed[key]["sha256"], want)
            self.assertFalse((ROOT / key).exists())
        self.assertRegex(packet["sha256"], "^" + SHA + "$")

    def test_real_directories_bind_both_editor_return_and_measurements(self):
        receipt = data("association")
        full = data("whole")
        seen = set()
        self.assertEqual(receipt["release"], "BLOCKED")
        self.assertEqual(receipt["cross_revision"], "REJECTED")
        self.assertEqual(len(receipt["checked"]), 12)
        logs = set()
        for item in receipt["checked"].values():
            n = item["revision"]
            seen.add(n)
            baseline = full["R" + str(n)]
            self.assertEqual(item["rats"], baseline["rats_sha256"])
            self.assertEqual(item["findings"], baseline["total"])
            self.assertEqual(item["source"], baseline["source"])
            self.assertEqual(baseline["release"], "BLOCKED")
            possible = {baseline["log_sha256"]}
            if n in (6, 11, 12):
                loc = data("locations" + str(n))
                possible.update((loc["plain"], loc["tagged"]))
            self.assertIn(item["log"], possible)
            logs.add(item["log"])
        self.assertEqual(seen, set(range(4, 13)))
        self.assertEqual(len(logs), 12)

    def test_blind_release_has_only_a_metadata_difference_from_previous_release(self):
        result = data("isolation")
        self.assertTrue(result["verified_prior"])
        self.assertEqual(result["release"], "BLOCKED")
        self.assertNotEqual(result["current"], result["before"])
        for key in ("current", "before", "source"):
            self.assertRegex(result[key], "^" + SHA + "$")
        for key in ("cards_equal", "vectors_byte_identical", "fts_rows"):
            self.assertEqual(result[key], 15)
        self.assertEqual(result["fts_shadow_tables_equal"], 5)
        self.assertEqual(result["source"], data("rag")["blind"]["source_sha256"])
        self.assertEqual(data("rag")["blind"]["ice_cards"], 0)
        delta = result["only_difference"]
        self.assertEqual(delta["retrieval_from"] + " + numeric token bonus", delta["retrieval_to"])
        self.assertEqual(delta["retrieval_to"], data("rag")["index"]["retrieval"])

    def test_observer_run_is_bound_to_the_reference_and_two_other_logs(self):
        self.assertTrue((ROOT / "evidence/third12.json").is_file(), "third observer not yet verified")
        saved = data("third12")
        base = data("whole")["R12"]
        loc = data("locations12")
        run = saved["rebuilt"]
        self.assertEqual(len({saved["plain"], saved["tagged"], run["log_sha256"]}), 3)
        self.assertEqual(saved["plain"], loc["plain"])
        self.assertEqual(saved["tagged"], loc["tagged"])
        self.assertEqual(saved["tagged"], base["log_sha256"])
        self.assertEqual(saved["source"], base["source"])
        self.assertEqual(run, dict(base, log_sha256=run["log_sha256"]))
        self.assertEqual(
            (saved["matched"], saved["objects"], saved["positions"]), (621, 1242, loc["index"])
        )
        self.assertEqual(saved["release"], "BLOCKED")

    def test_rebuild_and_graph_verified_every_planned_step_and_same_files(self):
        from ice44 import buildflow, reconstruct, repeat

        self.assertTrue((ROOT / "evidence/agent.json").is_file(), "reconstructions not yet verified")
        record = data("agent")
        self.assertEqual(record["engine"], "langgraph")
        self.assertEqual(record["status"], "HOLD")
        self.assertEqual(record["release"], "BLOCKED")
        self.assertEqual(record["whole_drc"], "HISTORICAL_MATCH_ONLY")
        self.assertFalse(record["signoff"])
        self.assertEqual(record["full_board"], "REBUILT")
        self.assertEqual(record["proof"], verdict.PROOF)
        self.assertEqual(record["source"], data("model12")["source"])
        actual = data("repeat")
        self.assertEqual(record["verified"], actual["matched"])
        self.assertEqual(record["bytes"], actual["bytes"])
        self.assertEqual(actual["sha256"], repeat.pins())
        self.assertEqual(record["repeat"], ref.digest(ROOT / "evidence/repeat.json"))
        self.assertEqual(record["verified_on_disk"], ["script", "langgraph"])
        plan = list(reconstruct.steps(reconstruct.Inputs(*[Path("example") for _ in range(8)])))
        self.assertEqual(len(record["events"]), len(plan))
        self.assertEqual(len(plan), 72)
        seen = []
        files = []
        for i, (cmd, event) in enumerate(zip(plan, record["events"]), 1):
            if revision := buildflow.expected_revision(cmd):
                seen.append(revision)
            self.assertEqual(event["number"], i)
            self.assertEqual(event["task"], cmd[2])
            self.assertEqual(event["candidate"], seen[-1] if seen else None)
            expected = []
            if i == 2:
                expected = ["r3f/S44-R3.lht"]
            if revision:
                expected = [f"r{revision}/S44-R{revision}.lht"]
            if cmd[2:4] == ("ice44.stitch", "editor") or (revision and revision <= 6):
                folder = cmd[5] if cmd[2] == "ice44.stitch" else cmd[6]
                expected.extend(
                    f"{folder}/native/{k}" for k in ("roundtrip.lht", "nets.tdx", "stackup.tdx")
                )
            self.assertEqual(event["checked"], expected)
            files += expected
        self.assertEqual(seen, list(range(4, 13)))
        self.assertEqual(len(files), 37)
        self.assertEqual(len(set(files)), 37)
        self.assertTrue(set(files) <= actual["sha256"].keys())
        self.assertEqual(record["candidates"], seen)
        self.assertEqual(record["at_step"], len(files))
        self.assertEqual(len(set(record["eda_sha256"].values())), 3)
        self.assertEqual(set(record["eda_sha256"]), {"plain", "objects", "masks"})
        for value in record["eda_sha256"].values():
            self.assertRegex(value, "^" + SHA + "$")

    def test_workbook_and_label_lookups_refer_to_one_catalog_and_distinct_questions(self):
        chart, labels, db = data("checklist"), data("legend"), data("catalog12")
        self.assertEqual(chart["release"], "BLOCKED")
        self.assertFalse(chart["reviewed"])
        self.assertEqual(chart["source"], data("model12")["source"])
        self.assertEqual((chart["catalog"], labels["catalog"]), (db["sha256"],) * 2)
        self.assertEqual(chart["surveyed"]["labels_sha256"], labels["source"])
        self.assertEqual((chart["labels"], labels["entries"], labels["exact"]), (655, 655, 1310))
        self.assertEqual(sum(chart["surveyed"]["counts"].values()), 655)
        self.assertEqual(
            (chart["nominal"][0], chart["extra"][0]), (db["findings"], db["additional_projections"])
        )
        self.assertEqual(chart["all"], [x + y for x, y in zip(chart["nominal"], chart["extra"])])
        self.assertEqual(chart["all"], [716, 419, 167, 551, 330])
        self.assertEqual(labels["release"], "BLOCKED")
        self.assertEqual(labels["engines"], ["python", "langgraph"])
        trials = labels["checks"]
        self.assertEqual(
            {k for k, v in trials.items() if v["status"] == "EVIDENCE" and v["code"] == 0},
            {"first", "second", "nc", "alias", "symbol"},
        )
        self.assertEqual(
            {k for k, v in trials.items() if v["status"] == "RETURN" and v["code"] == 2},
            {"damaged", "unknown", "empty", "not_singleton"},
        )
        self.assertEqual(trials["first"], trials["second"])

    def test_station_zip_contains_registered_sources_and_actual_linux_readbacks(self):
        from ice44 import station, pack

        manifest = data("runner")
        expected = {
            "pcb-ice",
            "ice44/proof.sha256",
            "ice44/PROMPT.md",
            "ice44/station.md",
            "ice44/evidence/checklist.json",
            "ice44/evidence/station-inputs.json",
        }
        expected.update(
            "ice44/" + line.split("  ", 1)[1]
            for line in (ROOT / "proof.sha256").read_text().splitlines()
        )
        expected.update(p.relative_to(ROOT.parent).as_posix() for p in ROOT.glob("*.py"))
        expected.update(
            p.relative_to(ROOT.parent).as_posix() for p in (ROOT / "attempt").iterdir() if p.is_file()
        )
        self.assertEqual(set(manifest["entries"]), expected)
        self.assertEqual(manifest["raw"], sum(v["bytes"] for v in manifest["entries"].values()))
        for k, v in manifest["entries"].items():
            pack.safe(k)
            self.assertEqual(ref.digest(ROOT.parent / k), v["sha256"], k)
            self.assertEqual((ROOT.parent / k).stat().st_size, v["bytes"])
        self.assertTrue((ROOT / "evidence/station.json").is_file(), "station result pending")
        proof = data("station")
        self.assertEqual(proof["runner"], manifest["sha256"])
        self.assertEqual(proof["release"], "BLOCKED")
        verified = station.manifest()
        self.assertEqual(len(verified["entries"]), 19)
        self.assertEqual(len(proof["texts"]), 4)
        for label in ("python", "langgraph"):
            record = proof[label]
            self.assertEqual(record["host"], "Linux")
            self.assertEqual(record["engine"], label)
            self.assertEqual(record["input"], verified["sha256"])
            self.assertEqual(
                (record["status"], record["release"], record["signoff"]), ("HOLD", "BLOCKED", False)
            )
            self.assertEqual(record["whole_drc"], "HISTORICAL_MATCH_ONLY")
            self.assertEqual((record["layers"], record["project_files"]), (44, 78))
            self.assertEqual(
                record["versions"],
                {"R" + str(i): data("model" + str(i))["source"] for i in range(6, 13)},
            )
        graph = proof["langgraph"]
        self.assertEqual(graph["steps"], ["start", "board", "diagrams", "erc", "editor", "finish"])
        self.assertEqual(proof["python"]["steps"], ["start", "board", "diagrams", "finish"])
        for attr, want in [("pcb_rnd", "CHECKED"), ("kicad", "9.0.9")]:
            self.assertEqual(proof["python"][attr], "NOT_RUN")
            self.assertEqual(graph[attr], want)
        for name, (_, pages, pins, warnings) in station.PROJECTS.items():
            self.assertEqual(
                graph["reports"][name], dict(errors=0, sheets=pages, terminals=pins, warnings=warnings)
            )
            self.assertEqual(proof["texts"][name]["pages"], pages)
            self.assertRegex(proof["texts"][name]["sha256"], "^" + SHA + "$")
