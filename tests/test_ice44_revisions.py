from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from ice44 import ledger, refined


class Revisions(unittest.TestCase):
    def test_missing_repair_cannot_relabel_other_inputs(self):
        with TemporaryDirectory() as d:
            folder = Path(d)
            (folder / "repair.json").write_text("{}")
            with self.assertRaises(ValueError):
                ledger.guide_check(folder)
        self.assertEqual(refined.model_id("R3F", False), "S44-R4")
        self.assertEqual(refined.model_id("R3F", True), "S44-R5")
        self.assertEqual(refined.model_id("R6", True), "S44-R6")
        with self.assertRaises(ValueError):
            refined.model_id("R6", False)

    def test_private_ledger_revision_provenance_must_match(self):
        self.assertNotEqual(ledger.version("R6"), ledger.version("R3F"))
        self.assertEqual(ledger.version("R3F")[0], ledger.TAG)
        with self.assertRaises(ValueError):
            ledger.version("R9")
