from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ice44 import buildflow, reconstruct


class RebuildFlow(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.dest = self.root / "out"
        self.cfg = reconstruct.Inputs(
            *(
                self.root / k
                for k in ("ref", "reader", "talk", "eda", "objects", "masks", "kicad", "geo")
            )
        )

    def test_plan_has_no_effect_and_both_python_versions_have_a_role(self):
        rows = list(reconstruct.steps(self.cfg, standard=self.root / "base"))
        self.assertEqual(len(rows), 72)
        self.assertEqual(rows[0][0], str(self.cfg.geo))
        self.assertEqual(rows[-1][0], str(self.root / "base"))
        self.assertEqual(rows[-1][2], "ice44.repeat")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_preflight_cannot_claim_a_run_or_write_to_an_existing_directory(self):
        for dest in [self.root, self.dest]:
            with self.assertRaises((ValueError, OSError)):
                buildflow.run(self.cfg, Path(sys.executable), dest, engine="python")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_error_exit_even_with_a_board_terminates_before_next_node(self):
        commands = [
            (
                sys.executable,
                "-c",
                "from pathlib import Path;Path('touched').touch();raise SystemExit(3)",
            ),
            (sys.executable, "-c", "from pathlib import Path;Path('second').touch()"),
        ]
        result = buildflow.execute(self.dest, commands, {}, engine="python")
        self.assertEqual(
            (result["status"], result["failed_step"], result["release"]), ("RETURN", 1, "BLOCKED")
        )
        self.assertTrue((self.dest / "touched").is_file())
        self.assertFalse((self.dest / "second").exists())
        self.assertFalse((self.dest / "repeat.json").exists())

    def test_missing_or_modified_geometry_blocks_the_next_command_on_zero_exit(self):
        for i, code in enumerate(
            [
                "pass",
                "from pathlib import Path;p=Path('r4');p.mkdir();(p/'S44-R4.lht').write_bytes(b'other')",
            ]
        ):
            dest = self.root / str(i)
            steps = [
                (sys.executable, "-c", code, "ice44.refined", "r4", "--eda", "tool"),
                (sys.executable, "-c", "open('second','w').close()"),
            ]
            with patch.object(buildflow, "expected_revision", side_effect=[4, None]):
                result = buildflow.execute(dest, steps, {}, engine="python")
            self.assertEqual(result["status"], "RETURN")
            self.assertFalse((dest / "second").exists())
            self.assertEqual(result["failed_step"], 1)

    def test_all_eda_stages_are_bound_once_in_order(self):
        steps = list(reconstruct.steps(self.cfg))
        self.assertEqual(
            [rev for cmd in steps if (rev := buildflow.expected_revision(cmd))], list(range(4, 13))
        )
        self.assertEqual(len([cmd for cmd in steps if cmd[2:4] == ("ice44.stitch", "editor")]), 6)

    def test_forged_final_record_cannot_replace_actual_replay(self):
        from ice44 import reference as ref

        data = ref.HERE / "evidence/repeat.json"
        commands = [
            (
                sys.executable,
                "-c",
                "import shutil,sys;shutil.copyfile(sys.argv[1],'repeat.json')",
                str(data),
            )
        ]
        result = buildflow.execute(self.dest, commands, {}, engine="python")
        self.assertEqual(result["status"], "RETURN")
        self.assertNotIn("verified", result)
        self.assertEqual(json.loads((self.dest / "run.json").read_bytes()), result)
