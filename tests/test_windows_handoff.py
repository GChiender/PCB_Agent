"""Transport tests run offline using local KiCad on disposable project copies."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / 'windows/handoff.py'
SEED = ROOT / 'output/press'
CLI = ROOT / 'tools/kicad-cli'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class WindowsHandoff(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.task = self.path / 'task.zip'
        self.work = self.path / 'edit'
        self.reply = self.path / 'reply.zip'

    def call(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, '-IB', AGENT, *args],
            cwd=self.path,
            text=True,
            capture_output=True,
            timeout=45,
        )
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout) if result.stdout else None

    def unpack(self):
        info = self.call('pack', SEED, self.task)
        self.assertEqual(info['sha256'], digest(self.task))
        self.assertEqual(info['mode'], 'rehearsal')
        self.call('receive', self.task, self.work, '--sha256', digest(self.task))
        return info

    def finish(self, code=0):
        return self.call(
            'finish',
            self.task,
            self.work,
            self.reply,
            '--cli',
            CLI,
            '--sha256',
            digest(self.task),
            '--note',
            'Linux offline rehearsal',
            code=code,
        )

    def verify(self, code=0):
        return self.call('verify', self.task, self.reply, '--sha256', digest(self.reply), code=code)

    def test_offline_return(self):
        info = self.unpack()
        self.assertIn('演练', (self.work / 'TASK.md').read_text())
        source = self.work / 'press.kicad_sch'
        source.write_bytes(source.read_bytes() + b'\n')
        (self.work / 'secrets.txt').write_text('never include')
        result = self.finish()
        self.assertEqual(result['sha256'], digest(self.reply))
        check = self.verify()
        self.assertEqual(check['task_id'], info['task_id'])
        self.assertEqual(check['mode'], 'rehearsal')
        self.assertEqual(check['pins'], 12)
        self.assertEqual(check['errors'], 0)
        self.assertEqual(check['changed'], ['press.kicad_sch'])
        with ZipFile(self.reply) as z:
            self.assertNotIn('secrets.txt', z.namelist())
            self.assertEqual(z.read('press.kicad_sch'), source.read_bytes())
            self.assertTrue(
                {'erc.json', 'drc.json', 'netlist.xml', 'manifest.json'} <= set(z.namelist())
            )

    def test_open_track_fails(self):
        self.unpack()
        board = self.work / 'press.kicad_pcb'
        lines = board.read_text().splitlines()
        lines.remove(next(line for line in lines if line.startswith('(segment ')))
        board.write_text('\n'.join(lines))
        self.finish(code=1)
        self.assertGreater(self.verify(code=1)['unconnected'], 0)

    def test_path_and_digest_checks(self):
        self.call('pack', SEED, self.task)
        self.call('receive', self.task, self.work, '--sha256', '0' * 64, code=2)
        self.assertFalse(self.work.exists())
        with ZipFile(self.task, 'a') as z:
            z.writestr('../escape.py', 'raise SystemExit(0)')
        self.call('receive', self.task, self.work, '--sha256', digest(self.task), code=2)
        self.assertFalse(self.work.exists())
        self.assertFalse((self.path / 'escape.py').exists())

    def test_changed_file_and_existing_output_rejected(self):
        self.unpack()
        self.call('receive', self.task, self.work, '--sha256', digest(self.task), code=2)
        original = digest(self.task)
        self.call('pack', SEED, self.task, code=2)
        self.assertEqual(digest(self.task), original)
        if os.name == 'posix':
            source = self.work / 'press.kicad_pcb'
            source.unlink()
            source.symlink_to(SEED / 'press.kicad_pcb')
            self.finish(code=2)
            self.assertFalse(self.reply.exists())

    def test_untrusted_reply_rejected(self):
        self.unpack()
        self.finish()
        with ZipFile(self.reply) as z:
            payload = {name: z.read(name) for name in z.namelist()}
        with ZipFile(self.reply, 'w') as z:
            for name, data in payload.items():
                z.writestr(name, b'{}' if name == 'drc.json' else data)
        self.verify(code=2)

    def test_cross_task(self):
        self.unpack()
        self.finish()
        duplicate_task = self.path / 'task-b.zip'
        self.call('pack', SEED, duplicate_task)
        self.call('verify', duplicate_task, self.reply, '--sha256', digest(self.reply), code=2)

    def test_unrequested_value_change(self):
        self.unpack()
        for ext in ('pcb', 'sch'):
            source = self.work / ('press.kicad_' + ext)
            original = source.read_bytes()
            updated = original.replace(b'(property "Value" "680"', b'(property "Value" "820"')
            self.assertNotEqual(original, updated)
            source.write_bytes(updated)
        self.finish(code=1)
        result = self.verify(code=1)
        self.assertTrue(result['pins_match'])
        self.assertFalse(result['values_match'])
