import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from ice44 import ledger


class PrivateLookup(unittest.TestCase):
    def test_open_only_explicit_private_index_and_only_when_valid(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "smb.sqlite"
            with self.assertRaises(ValueError):
                ledger.net(path, "TSC00_TD0P")
            self.assertFalse(path.exists())
            with self.assertRaises(ValueError):
                ledger.build(root, root, root, root, path)
            self.assertFalse(path.exists())

    def test_no_sql_wildcard_or_partial_guess(self):
        records = [
            ("TSC02_RD0P", "U1.EG110", "J18.A2", "TSC0_RD0N"),
            ("TSC00_TD0P", "U1.EG113", "J17.A2", "TSC0_TD1P"),
        ]
        with TemporaryDirectory():
            import sqlite3

            conn = sqlite3.connect(":memory:")
            conn.row_factory = sqlite3.Row
            with conn:
                conn.execute("create table route(label text, asic text, contact text, function text)")
                conn.executemany("insert into route values (?,?,?,?)", records)
            for tag in ["tsc00_td0p", "U1.EG113", "J17.A2", "TSC00_TD0"]:
                self.assertEqual(ledger.lookup(conn, tag)[0]["function"], "TSC0_TD1P")
            for bad in ["%", "U1.EG11", "TSC00_TD0P%", "U1.EG113\nALL", "x' OR 1=1 --"]:
                with self.assertRaises(ValueError):
                    ledger.lookup(conn, bad)
            conn.close()

    def test_changed_guide_cannot_borrow_valid_evidence(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "trunks.json").write_text("{}")
            with self.assertRaises(ValueError):
                ledger.guide_check(root)

    def test_duplicate_polarity_not_collapsed(self):
        row = dict(layer=9, pads=["U1.EG113", "J17.A2"], function="TSC0_TD1P", sheets=[119, 164])
        table = {"TSC00_TD0P": row, "TSC00_TD0N": row}
        with self.assertRaises(ValueError):
            ledger.pair(table, "TSC00_TD0")


class LedgerRouting(unittest.TestCase):
    def test_version_does_not_replace_query_label(self):
        import sqlite3
        from contextlib import closing
        from ice44 import reference as ref

        with TemporaryDirectory() as d:
            path = Path(d) / "ledger"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE provenance(name TEXT,value TEXT)")
                db.executemany(
                    "INSERT INTO provenance VALUES (?,?)",
                    [
                        ("version", ledger.TAG),
                        ("talk", ledger.TALK),
                        ("tables", ref.digest(ref.HERE / "evidence/tables.json")),
                        ("guided", ref.digest(ref.HERE / "evidence/guided.json")),
                    ],
                )
                db.execute("CREATE TABLE route(label TEXT,asic TEXT,contact TEXT)")
                db.execute("INSERT INTO route VALUES ('TSC00_TD0P','U1.EG113','J17.A2')")
            # Correct provenance has been copied to the test database, but its pinout is
            # not independently registered. It must not be accepted for a field lookup.
            with self.assertRaisesRegex(ValueError, "unregistered ledger"):
                ledger.net(path, "TSC00_TD0")
            from unittest.mock import patch

            original = ledger.read
            pin = ref.digest(path)

            def fixture(name):
                return {"sha256": pin} if name.name == "ledger.json" else original(name)

            with patch.object(ledger, "read", side_effect=fixture):
                self.assertEqual(ledger.net(path, "TSC00_TD0")[0]["asic"], "U1.EG113")
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute("UPDATE route SET contact='J18.A2'")
                with self.assertRaisesRegex(ValueError, "unregistered ledger"):
                    ledger.net(path, "TSC00_TD0")
