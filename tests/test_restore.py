"""Restore from two disposable SQLite files with nonzero absolute offsets."""

import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from contextlib import closing

TOOL = Path(__file__).resolve().parents[1] / 'cloud' / 'restore.py'
KEY = 'pcb-agent/examples/press.json'


def sha(data):
    return hashlib.sha256(data).hexdigest()


class RestoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.catalog = self.root / 'catalog.sqlite'
        self.out = self.root / 'new-file'
        with closing(sqlite3.connect(self.catalog)) as db, db:
            db.executescript('''
            CREATE TABLE files(id INTEGER PRIMARY KEY,path TEXT UNIQUE,bytes INTEGER,sha256 TEXT,mode INTEGER);
            CREATE TABLE parts(id INTEGER PRIMARY KEY,filename TEXT,bytes INTEGER,sha256 TEXT);
            CREATE TABLE spans(file_id INTEGER,part_id INTEGER,offset INTEGER,bytes INTEGER);''')
            db.execute('INSERT INTO files VALUES (1,?,8,?,511)', (KEY, sha(b'01234567')))
            db.execute('INSERT INTO files VALUES (2,?,0,?,0)', ('empty', sha(b'')))
            for i in (1, 2):
                f = self.root / f'part-{i:04}.sqlite'
                start = (i - 1) * 4
                with closing(sqlite3.connect(f)) as part, part:
                    part.execute(
                        'CREATE TABLE chunks(file_id INTEGER,offset INTEGER,data BLOB,PRIMARY KEY(file_id,offset))'
                    )
                    for off in (start + 2, start):
                        part.execute(
                            'INSERT INTO chunks VALUES (1,?,?)', (off, b'01234567'[off : off + 2])
                        )
                db.execute(
                    'INSERT INTO parts VALUES (?,?,?,?)',
                    (i, f.name, f.stat().st_size, sha(f.read_bytes())),
                )
                db.execute('INSERT INTO spans VALUES (1,?,?,4)', (i, start))

    def run_cli(self, *args, code=0):
        p = subprocess.run(
            [sys.executable, '-IB', TOOL, self.catalog, *args], text=True, capture_output=True
        )
        self.assertEqual(p.returncode, code, p.stderr + p.stdout)
        return p.stdout

    def restore(self, key=KEY, code=0):
        return self.run_cli('--file', key, '--out', self.out, code=code)

    def test_restore_across_parts(self):
        self.restore()
        self.assertEqual(self.out.read_bytes(), b'01234567')
        self.assertEqual(self.out.stat().st_mode & 0o111, 0)
        self.restore(code=2)
        self.assertEqual(self.out.read_bytes(), b'01234567')

    def test_empty(self):
        self.restore('empty')
        self.assertEqual(self.out.read_bytes(), b'')

    def test_search_needs_only_catalog(self):
        (self.root / 'part-0001.sqlite').unlink()
        before = sha(self.catalog.read_bytes())
        text = self.run_cli('--list', 'press')
        self.assertIn(KEY, text)
        self.assertEqual(json.loads(text)['parts'], ['part-0001.sqlite', 'part-0002.sqlite'])
        self.assertEqual(json.loads(self.run_cli('--list', 'empty'))['parts'], [])
        self.assertNotIn('empty', text)
        self.assertEqual(sha(self.catalog.read_bytes()), before)
        self.restore(code=2)
        self.assertFalse(self.out.exists())

    def test_corrupt_part(self):
        f = self.root / 'part-0002.sqlite'
        f.write_bytes(f.read_bytes()[:-1] + b'!')
        self.restore(code=2)
        self.assertFalse(self.out.exists())

    def test_bad_catalog_metadata(self):
        for statement in (
            'UPDATE files SET sha256=lower(hex(zeroblob(32))) WHERE id=1',
            'UPDATE spans SET offset=3 WHERE part_id=2',
            'UPDATE parts SET filename="../part-0001.sqlite" WHERE id=1',
            'DELETE FROM parts WHERE id=2',
        ):
            with self.subTest(statement=statement):
                original = self.catalog.read_bytes()
                with closing(sqlite3.connect(self.catalog)) as db, db:
                    db.execute(statement)
                self.restore(code=2)
                self.assertFalse(self.out.exists())
                self.catalog.write_bytes(original)
