from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import unittest

from ice44 import replay, reference as ref


class Reproduce(unittest.TestCase):
    def test_nominal_controls_and_measured_failures(self):
        self.assertEqual(replay.controls(ref.HERE)["baseline"], 2048)
        self.assertEqual(replay.r2(ref.HERE)["pairs"], 1024)
        self.assertEqual(replay.public(ref.HERE)["mode"], "R2")
        self.assertEqual(replay.iterations(ref.HERE), ["REROUTE", "REROUTE", "GEOMETRY_ONLY"])

    def test_missing_log_and_zeroed_counts_fail_closed(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "evidence/trials"
            shutil.copytree(ref.HERE / "evidence/trials", folder)
            f = folder / "controls.json"
            doc = json.loads(f.read_bytes())
            doc[0]["total"] = 0
            doc[0]["violations"] = {}
            f.write_text(json.dumps(doc))
            with self.assertRaises(ValueError):
                replay.controls(root)
            (folder / "r3e.log.gz").unlink()
            with self.assertRaises(ValueError):
                replay.iterations(root)

    def test_same_total_cannot_hide_pin_permutation(self):
        info = (ref.HERE / "evidence/nets.tdx").read_text()
        bad = info.replace("ASIC_S", "ASIC_W", 1)
        with self.assertRaises(ValueError):
            replay.pinout(bad)

    def test_public_drawing_must_be_reproducible_and_refuse_overwrite(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "S44.lht"
            result = replay.draw(path)
            self.assertEqual(result["release"], "BLOCKED")
            self.assertEqual(ref.digest(path), ref.digest(ref.HERE / "output/S44.lht"))
            with self.assertRaises(FileExistsError):
                replay.draw(path)

    def test_trial_records_cannot_ignore_editor_warnings(self):
        with self.assertRaises(ValueError):
            replay.hits("W: truncated\nDRC: 12/12 invalid_text_chars -1/-1\n")
        with self.assertRaises(ValueError):
            replay.hits("DRC: 3/12 net_short 800/1024 Violations: 0\n")
