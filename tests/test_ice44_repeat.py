from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from ice44 import repeat, reference


class Repeat(unittest.TestCase):
    def test_content_identity_required(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "data"
            f.write_bytes(b"ok")
            expect = {"data": reference.digest(f)}
            self.assertEqual(repeat.verify(Path(d), expect)["bytes"], 2)
            f.write_bytes(b"no")
            with self.assertRaises(ValueError):
                repeat.verify(Path(d), expect)
            f.unlink()
            with self.assertRaises(ValueError):
                repeat.verify(Path(d), expect)

    def test_native_and_profile_models_included(self):
        files = repeat.pins()
        for k in [
            "r3f/S44-R3.lht",
            "r6/S44-R6.lht",
            "r6/native/roundtrip.lht",
            "SMB-R6.sqlite",
            "closure.json",
            "mesh6/contacts.sqlite",
            "layers/contacts.sqlite",
            "diagram/J32.kicad_sch",
            "diagram/S44.kicad_sym",
            "pll/PLL.kicad_sch",
            "pll/witness.json",
            "map/Map42.kicad_sch",
            "map/pinmap.json",
            "r7/S44-R7.lht",
            "r7/native/roundtrip.lht",
            "neck2/separated.json",
            "mesh7/contacts.sqlite",
            "profile7/stitch.json",
            "r8/S44-R8.lht",
            "r8/native/nets.tdx",
            "lines7/parents.tsv",
            "r8/adjustment.json",
            "launch8/openings.json",
            "layers8/windows.json",
            "native8/contacts.sqlite",
            "layers8/near.json",
            "native8/pcicheck.json",
            "r9/S44-R9.lht",
            "r9/widen.json",
            "r10/native/roundtrip.lht",
            "r10/balance.json",
            "r11/islands.json",
            "r11/points.json",
            "r11/S44-R11.lht",
            "r12/S44-R12.lht",
            "r12/native/roundtrip.lht",
            "runtime11/direct.log",
            "runtime12/saved.log",
            "runtime12/runtime.json",
            "reduced/copper.json",
            "strict12/contacts.sqlite",
            "strict12/routes.json",
            "r12/omissions.json",
            "pairs/padcase.json",
            "pairs/inside.lht",
            "pairs/open/rats.lht",
            "pairs/unmodified/whole.log",
            "native9/controls.json",
            "layers10/near.json",
            "layers11/contacts.sqlite",
            "layers11/finalcheck.json",
            "native11/affected.json",
            "bd/marks.json",
            "bd/backdrill.json",
            "sweep/copper.json",
            "sweep/expanded.json",
            "sweep/sweep.json",
            "sweep/rays.json",
            "native11/separated.json",
            "body/S44-R8-Through-Study.step",
            "body/mounts.json",
            "glb/solid.json",
            "glb/S44-R8-Through-Study.glb",
            "glb/import.json",
        ]:
            self.assertRegex(files[k], r"^[0-9a-f]{64}$")
        self.assertNotEqual(files["mesh6/contacts.sqlite"], files["layers/contacts.sqlite"])
        self.assertFalse(any(k.endswith(("verify.log", "editor.stat", "S44.pdf")) for k in files))

    def test_original_gap_metadata_allowed_once_for_r5_only(self):
        record = {"measurements": [1, 2], "release": "BLOCKED"}
        update = dict(record, model="S44-R5")
        self.assertTrue(repeat.gap_metadata(record, update))
        for change in [
            dict(update, model="S44-R6"),
            dict(update, measurements=[2]),
            record,
            dict(update, ignore="x"),
        ]:
            with self.assertRaises(ValueError):
                repeat.gap_metadata(record, change)
