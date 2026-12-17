from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest
from ice44 import trace


class Trace(unittest.TestCase):
    def test_distinct_layers_require_a_physical_witness(self):
        nodes = {"P1": (1, 1), "P2": (44, 44), "V1": (1, 44), "W4": (44, 44)}
        edges = [("P1", "V1", 1), ("V1", "W4", 44), ("P2", "W4", 44)]
        self.assertEqual(
            trace.witness(nodes, edges, "P1", "P2"),
            [("P1", 1, "V1"), ("V1", 44, "W4"), ("W4", 44, "P2")],
        )
        for bad in (edges[:-1], edges[:1] + [("V1", "W4", 3)] + edges[2:]):
            with self.assertRaises(ValueError):
                trace.witness(nodes, bad, "P1", "P2")
        with self.assertRaises(ValueError):
            trace.witness(nodes, edges, "P1", "P1")

    def test_unverified_db_is_never_opened(self):
        with TemporaryDirectory() as d:
            db = Path(d) / "db"
            with self.assertRaises(ValueError):
                trace.find(db, "P1", "P2")
            self.assertFalse(db.exists())
            db.write_bytes(b"not a real database")
            with self.assertRaises(ValueError):
                trace.find(db, "U1.EG113", "J17.A2")

    def test_duplicate_or_wildcard_identifier_is_not_guessed(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        with db:
            db.execute("CREATE TABLE node(k,net,pin)")
            db.executemany(
                "INSERT INTO node VALUES (?,?,?)",
                [("P1", 3, "U1.1"), ("P3", 3, "U1.1"), ("P2", 4, "U1.2")],
            )
        self.assertEqual(trace.pin(db, "u1.2"), ("P2", 4))
        for q in ("?.1", "U1.1", "U1", "U1.%", "U1.3"):
            with self.assertRaises(ValueError):
                trace.pin(db, q)
