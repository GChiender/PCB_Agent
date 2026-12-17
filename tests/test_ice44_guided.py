from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from ice44 import guided


class Qualification(unittest.TestCase):
    def test_native_clean_cannot_override_new_plane_overlap(self):
        baseline = dict(mid=[], added=[], removed=[], same_layer=[])
        self.assertEqual(guided.screen(baseline)["decision"], "GEOMETRY_ONLY")
        for field in baseline:
            with self.subTest(field=field):
                case = dict(baseline)
                case[field] = [["DET", 6, 10, 4, 0.100]]
                self.assertEqual(guided.screen(case)["decision"], "REROUTE")
        del baseline["removed"]
        with self.assertRaises(ValueError):
            guided.screen(baseline)

    def test_stopped_drc_log_rejected_even_with_good_netlist(self):
        prefix = (
            "--- netlist check ---\nThe layout is complete and has no shorted nets.\n"
            "DRC: 1/12 hole_overlap 30/8282 Violations: 0\n"
        )
        with self.assertRaises(ValueError):
            guided.log_check(prefix)
        with self.assertRaises(ValueError):
            guided.log_check(prefix + "DRC: 12/12 invalid_text_chars -1/-1\n")

    def test_reject_unverified_before_loading_eda(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            with self.assertRaises(ValueError):
                guided.run(work, work / "session", Path("not-an-editor"))
            self.assertFalse((work / "session").exists())
