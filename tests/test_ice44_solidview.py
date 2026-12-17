import unittest
from ice44 import solidview, ledger, reference


class SolidView(unittest.TestCase):
    def test_require_exact_axes_and_measured_thickness(self):
        solidview.dimensions([370.000035, 5.62, 264.999986], [370.000022, 264.999978, 5.62])
        for extents in [[370, 265, 5.62], [0.37, 0.00562, 0.265], [370, 5.6, 265]]:
            with self.assertRaises(ValueError):
                solidview.dimensions(extents, [370.000022, 264.999978, 5.62])

    def test_verified_reference_scope(self):
        def data(name):
            return ledger.read(reference.HERE / "evidence" / (name + ".json"))

        a, b, c = data("body"), data("solid"), data("import")
        self.assertEqual(solidview.agree(a, b, c), 8736)
        for board, mesh, other in [
            (dict(a, source="wrong"), b, c),
            (a, b, dict(c, sha256="x")),
            (a, dict(b, closed=False), c),
            (a, b, dict(c, volume_mm3=121)),
            (a, dict(b, euler=2), c),
            (a, b, dict(c, body_count=2)),
        ]:
            with self.assertRaises(ValueError):
                solidview.agree(board, mesh, other)

    def test_private_views_never_accept_unpinned_data(self):
        with self.assertRaises(ValueError):
            solidview.checked(reference.HERE / "PROMPT.md", "0" * 64)
