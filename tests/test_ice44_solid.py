from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from ice44 import solid, body


@unittest.skipUnless(all(find_spec(k) for k in ("shapely", "scipy", "numpy")), "mesh extras")
class Mesh(unittest.TestCase):
    def test_enclosed_oriented_volume_hole_count_and_fixed_scale(self):
        import numpy as np

        cuts = [body.Cut("h", 2.0, 2.0, 0.5), body.Cut("s", 5.0, 4.0, 0.6, 0.4)]
        dims = (10.0, 10.0, 1.0)
        v, f, m = solid.extrude(dims, cuts, 1.5)
        self.assertEqual(m["euler"], -2)
        self.assertLess(abs(m["volume_mm3"] - body.volume(dims, cuts, 1.5)), 0.04)
        self.assertTrue(np.allclose(np.ptp(v, axis=0), [0.01, 0.0015, 0.01]))
        for changed in [f[:-1], f[:, ::-1], np.r_[f, f[0:1]]]:
            with self.assertRaises(ValueError):
                solid.audit(v, changed, 2, m["volume_mm3"])
        with TemporaryDirectory() as d:
            path = Path(d) / "study.glb"
            solid.encode(path, v, f)
            self.assertEqual(solid.verify(path, 2, m["volume_mm3"]), m)
            path.write_bytes(path.read_bytes()[:-12])
            with self.assertRaises(ValueError):
                solid.verify(path, 2, m["volume_mm3"])
