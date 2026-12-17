"""Independent negative controls on disposable copies of the supplied board."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import design
import project


class InspectionTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        sample = Path(__file__).resolve().parents[1] / 'output/press'
        self.dest = Path(scratch.name) / 'press'
        shutil.copytree(sample, self.dest)
        self.spec = design.validate(json.loads((self.dest / 'design.json').read_text()))

    def test_open_trace_cannot_pass(self):
        board = self.dest / 'press.kicad_pcb'
        lines = board.read_text().splitlines()
        trace = next(line for line in lines if line.startswith('(segment '))
        lines.remove(trace)
        board.write_text('\n'.join(lines) + '\n')
        with self.assertRaisesRegex(ValueError, '连通性'):
            project.check(self.dest, self.spec)
        report = json.loads((self.dest / 'check.json').read_text())
        self.assertGreater(report['unconnected'], 0)
        self.assertTrue(report['pins_match'])

    def test_swapped_led_cannot_pass(self):
        led = next(p for p in self.spec['parts'] if p['ref'] == 'D2')
        led['nets'].reverse()
        with self.assertRaisesRegex(ValueError, '网表'):
            project.check(self.dest, self.spec)
        report = json.loads((self.dest / 'check.json').read_text())
        self.assertFalse(report['pins_match'])
        self.assertEqual(report['errors'], 0)
