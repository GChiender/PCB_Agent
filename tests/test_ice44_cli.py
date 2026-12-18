"""Exercise the same public commands from outside the repository."""

from pathlib import Path
import json
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from ice44 import reference as ref, flow


class PublicEntry(unittest.TestCase):
    def invoke(self, *arguments, ok=True):
        with TemporaryDirectory() as cwd:
            result = subprocess.run(
                [sys.executable, str(ref.HERE.parent / "pcb"), "ice", "--engine", "python", *arguments],
                cwd=cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=45,
            )
        self.assertEqual(result.returncode, 0 if ok else 2, result.stderr[:200])
        return result.stdout

    def test_exports_exact_prompt_without_review_data_or_external_reads(self):
        self.assertEqual(self.invoke("prompt"), (ref.HERE / "PROMPT.md").read_bytes())
        self.invoke("prompt", "--index", "case.sqlite", ok=False)
        self.invoke("find", "ICE01", "--blind", ok=False)
        self.invoke("signoff", ok=False)

    def test_usage_and_machine_readable_result_when_board_missing(self):
        result = json.loads(self.invoke("check", "--through", "4"))
        self.assertEqual(result["status"], "REWORK")
        report = json.loads(self.invoke("check", "--board", "absent.lht", ok=False))
        self.assertEqual(report["status"], "RETURN")
        self.assertEqual(report["release"], "BLOCKED")
        help = subprocess.check_output([str(ref.HERE.parent / "pcb"), "--help"])
        self.assertIn(b"ice", help)

    def test_only_requested_new_board_and_no_implicit_overwrite(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "a board.lht"
            report = json.loads(self.invoke("draw", str(dest)))
            self.assertEqual(report["sha256"], ref.digest(dest))
            self.assertEqual(list(Path(tmp).iterdir()), [dest])
            again = json.loads(self.invoke("draw", str(dest), ok=False))
            self.assertEqual(again["failed_at"], "draw")
            self.assertEqual(ref.digest(dest), report["sha256"])

    @unittest.skipUnless(os.environ.get("S44_LOCAL"), "registered post-submission files")
    def test_physical_lookup_and_path_refuse_old_graph_or_wrong_board(self):
        root = Path(os.environ["S44_LOCAL"])
        lookup = flow.execute("lookup", file=root / "catalog12/SMB-R12.sqlite", term="SEG-1875495")
        self.assertEqual(len(lookup["result"]["parent"]), 64)
        self.assertEqual(lookup["scope"], "S44-R12")
        evidence = flow.execute(
            "trace", file=root / "strict12/contacts.sqlite", term="U1.EG113", end="J17.A2"
        )
        self.assertEqual(evidence["result"]["net"], "TSC00_TD0P")
        self.assertEqual(
            flow.execute("trace", file=root / "mesh6/contacts.sqlite", term="U1.EG113", end="J17.A2")[
                "status"
            ],
            "RETURN",
        )
        self.assertEqual(
            flow.execute("lookup", file=root / "catalog7/SMB-R7.sqlite", term="U1.EG113")["status"],
            "RETURN",
        )
        good = flow.execute("check", file=root / "r12/S44-R12.lht")
        self.assertEqual((good["status"], good["full_board"]), ("HOLD", "DIGEST_MATCH"))
