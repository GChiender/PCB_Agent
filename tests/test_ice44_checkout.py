"""Reproduce automatic Windows line-ending conversion in a disposable export."""

import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ice44 import reference as ref


class Checkout(unittest.TestCase):
    @unittest.skipUnless(
        shutil.which("git") and (ref.HERE.parent / ".git").exists(), "requires Git checkout"
    )
    def test_crlf_configuration_preserves_frozen_board_inputs(self):
        root = ref.HERE.parent
        with TemporaryDirectory() as folder:
            # Only export indexed files. Never alter this checkout or its configuration.
            paths = subprocess.check_output(
                ["git", "ls-files", "-z", "--", "pcb", "pcb-ice", "ice44"], cwd=root
            )
            subprocess.run(
                [
                    "git",
                    "-c",
                    "core.autocrlf=true",
                    "checkout-index",
                    "--prefix=" + Path(folder).as_posix() + "/",
                    "-z",
                    "--stdin",
                ],
                cwd=root,
                input=paths,
                check=True,
            )
            base = Path(folder)
            for p in ("pcb", "pcb-ice"):
                self.assertNotIn(b"\r", (base / p).read_bytes().split(b"\n")[0])
            self.assertTrue(ref.frozen(base / "ice44"))
            for row in (base / "ice44/proof.sha256").read_text().splitlines():
                sha, name = row.split("  ")
                self.assertEqual(ref.digest(base / "ice44" / name), sha, name)
            prompt = subprocess.check_output(
                [sys.executable, "-IB", "pcb-ice", "--engine", "python", "prompt"], cwd=folder
            )
            self.assertEqual(hashlib.sha256(prompt).hexdigest(), ref.PROMPT)
