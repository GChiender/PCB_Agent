import unittest
from ice44 import closure


class IndependentPaths(unittest.TestCase):
    def test_layer_sequence_and_via_identity(self):
        path = [("P0", 1, "V1"), ("V1", 5, "W2"), ("W2", 5, "V3"), ("V3", 1, "P4")]
        closure.require_path(path, 5, 1, 3)
        for bad in (path[:-1], path[::-1], [path[0], ("V1", 11, "W2"), *path[2:]]):
            with self.assertRaises(ValueError):
                closure.require_path(bad, 5, 1, 3)
        with self.assertRaises(ValueError):
            closure.require_path(path, 5, 1, 4)

    def test_sqlite_attestation_missing_inputs_fail(self):
        from pathlib import Path

        with self.assertRaises(ValueError):
            closure.compare(Path("none"), Path("none"), Path("none"), Path("none"))
