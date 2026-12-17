from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import unittest
from ice44 import bundle
from ice44 import reference as ref


class Package(unittest.TestCase):
    def test_members_have_fixed_names_and_pinned_size(self):
        self.assertEqual(set(bundle.FILES) | {"ice.pdf"}, set(ref.INPUTS))
        self.assertTrue(bundle.FILES["icesmb.brd"][0].endswith("/R4118-B0001-05_R01.brd"))

    def test_wrong_revision_does_not_create_destination(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            with ZipFile(root / "wrong.zip", "w") as z:
                z.writestr("../../fake", "NO")
                z.writestr(bundle.FILES["icesmb.brd"][0], b"bad file")
            with self.assertRaises(ValueError):
                bundle.unpack(root / "wrong.zip", root / "wrong.zip", root / "out")
            self.assertFalse((root / "out").exists())
            self.assertFalse((root / "fake").exists())
