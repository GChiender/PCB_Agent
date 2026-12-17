import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from ice44 import view


class Inspection(unittest.TestCase):
    def test_public_payload_is_separate_and_complete(self):
        obj = view.public()
        self.assertEqual(obj["mode"], "R2")
        self.assertEqual(len(obj["pairs"]), 1024)
        self.assertEqual(len(obj["layers"]), 44)
        self.assertEqual(len(obj["barrels"]), 8192)
        self.assertNotIn("EG113", str(obj))
        n = obj["pairs"][0]
        self.assertEqual(n["id"], "P01_L0_TX")
        self.assertEqual(n["p"]["a"], "ASIC_N")
        self.assertNotEqual(n["p"]["old"], n["p"]["path"])
        self.assertAlmostEqual(n["p"]["source"], 41.324, places=2)
        self.assertNotEqual(n["p"]["path"], n["n"]["path"])

    def test_full_circle_uses_two_arcs(self):
        row = [90, 1234, 4, 0, 1, 0, 1200, 0, 1200, 0, -1, 0.0, 0.0, 1200.0]
        path = view.region_path([row])
        self.assertEqual(path.count("A"), 2)
        self.assertTrue(path.endswith("Z"))
        self.assertRaises(ValueError, view.region_path, [row[:9] + [11] + row[10:]])

    def test_standalone_embedded_data_cannot_inject_markup(self):
        with TemporaryDirectory() as root:
            dest = Path(root) / "a.html"
            view.write(dict(mode="R2", value="</script><script>oops()"), dest)
            self.assertNotIn("oops()", dest.read_text())
            self.assertNotIn("@@DATA@@", dest.read_text())
            self.assertEqual(view.unpack(dest)["value"], "</script><script>oops()")
            with self.assertRaises(FileExistsError):
                view.write({}, dest)
