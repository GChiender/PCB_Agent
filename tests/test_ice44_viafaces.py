import unittest
from importlib.util import find_spec
from ice44 import viafaces as v, continuity


def row(w=1500, drill=500, shape=2):
    return (5, drill, 0, 0, 2, 2300, 2300, shape, w, w, 0, 0, 0)


class MissingInternalLands(unittest.TestCase):
    def test_empty_pad_must_not_remove_the_barrel(self):
        family = [row(), row(0, shape=0), row(), row()]
        self.assertEqual(v.profile(family, 500, 1500, 1, 4, 17), (2,))
        self.assertEqual(v.profile(family, 500, 1500, 41, 44, 48), (43,))
        for bad in (
            family[:2],
            [row(0, shape=0)] * 4,
            [row(), row(600), row(), row()],
            [row(0)] * 4,
            [row(drill=400)] * 4,
        ):
            with self.assertRaises(ValueError):
                v.profile(bad, 500, 1500, 1, 4, 17)

    @unittest.skipUnless(find_spec("shapely"), "optional study extra")
    def test_one_missing_annulus_affects_only_touches_on_that_layer(self):
        import shapely as sh

        mesh = continuity.Mesh({"1": "SG"})
        p = sh.Point(0, 0)
        mesh.add("V1", "1", 1, 3, p.buffer(0.1905, quad_segs=16))
        mesh.add("A1", "1", 1, 1, sh.box(0.1, -0.02, 0.2, 0.02))
        mesh.add("A2", "1", 2, 2, sh.box(0.1, -0.02, 0.2, 0.02))
        mesh.add("A3", "1", 2, 2, sh.box(-0.01, -0.01, 0.01, 0.01))
        self.assertEqual(v.replace(mesh, {"V1": ((2,), 0, 0, 0.127)}), 1)
        mesh.solve()
        self.assertEqual(len(mesh.bridges), 2)
        self.assertEqual(mesh.find("A1"), mesh.find("A3"))
        self.assertNotEqual(mesh.find("A2"), mesh.find("A3"))

    @unittest.skipUnless(find_spec("shapely"), "optional study extra")
    def test_wrong_via_id_or_layer_is_not_ignored(self):
        import shapely as sh

        mesh = continuity.Mesh({"1": "SG"})
        mesh.add("V1", "1", 1, 3, sh.Point(0, 0).buffer(0.1905))
        for key, z in [("V2", 2), ("V1", 4)]:
            with self.assertRaises(ValueError):
                v.replace(mesh, {key: ((z,), 0, 0, 0.127)})
