from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ice44 import fabrication as fab


class PlungeNotes(unittest.TestCase):
    def test_blank_legend_does_not_erase_note_or_authorize_measured_stub(self):
        sample = {"V15": {"direction": [26, 8, 7], "tsc": True}}
        notes = {(26, 8, 7): dict(tag=21, target=4, plusminus=2)}
        limits = {(26, 8, 7): dict(quantity=1, stub="-", max_depth_mil=73.2)}
        result = fab.reconcile(notes, limits, sample)
        self.assertEqual(result[0]["window_mm"], [0.0508, 0.1524])
        self.assertEqual(result[0]["tsc"], 1)
        self.assertIsNone(result[0]["measured_mm"])
        for bad in ({}, {(26, 8, 5): notes[(26, 8, 7)]}):
            with self.assertRaises(ValueError):
                fab.reconcile(bad, limits, sample)
        for key, value in (("quantity", 2), ("stub", 4)):
            with self.assertRaises(ValueError):
                fab.reconcile(notes, {(26, 8, 7): dict(limits[(26, 8, 7)], **{key: value})}, sample)
        with self.assertRaises(ValueError):
            fab.reconcile(notes, limits, {"V15": {"direction": [26, 10, 9], "tsc": True}})

    def test_key_and_units_must_be_reported_in_same_line(self):
        example = "bd_26-8, Must not cut layer 07 (Stub length 4+/-2 mil tolerance)"
        self.assertEqual(fab.entry(12, example), ((26, 8, 7), dict(tag=12, target=4, plusminus=2)))
        for bad in (
            example.replace("07", "12"),
            example.replace("mil", "mm"),
            example.replace("4+/-", "0+/-"),
            example + " other",
            "unspecified ±4 mil",
        ):
            with self.assertRaises(ValueError):
                fab.entry(12, bad)

    def test_fabrication_cannot_read_foreign_layout(self):
        with TemporaryDirectory() as d:
            folder = Path(d)
            (folder / "icesmb.brd").write_text("this board is different")
            with self.assertRaises(ValueError):
                fab.extract(folder, folder, folder)
            self.assertEqual(len(list(folder.iterdir())), 1)
