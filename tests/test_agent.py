import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPT = '帮我画一块5V供电、两路红色LED指示灯板，尺寸40x25mm'


class AgentTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dest = Path(d.name) / 'result'

    def cli(self, *args):
        return subprocess.run(
            [str(ROOT / 'pcb'), *args], capture_output=True, text=True, timeout=40
        )

    def test_led(self):
        r = self.cli('plan', PROMPT)
        self.assertEqual(r.returncode, 0, r.stderr)
        spec = json.loads(r.stdout)
        self.assertEqual((spec['width'], spec['height']), (40, 25))
        wiring = {p['ref']: p['nets'] for p in spec['parts']}
        self.assertEqual(
            wiring,
            {
                'J1': ['VCC', 'GND'],
                'D1': ['GND', 'A1'],
                'D2': ['GND', 'A2'],
                'R1': ['VCC', 'A1'],
                'R2': ['VCC', 'A2'],
            },
        )

    def test_limits(self):
        for prompt in [
            '12V LED',
            '5V LED带蓝牙',
            '5V LED闪烁',
            '无电源 LED',
            '5V LED 七彩',
            '5V LED 12路',
            '5V LED，3.3V输出',
            '5V LED 2层 4个孔',
            '5V 绿色 LED',
        ]:
            with self.subTest(prompt=prompt):
                r = self.cli('plan', prompt)
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertTrue(r.stderr)

    def test_project(self):
        r = self.cli('draw', PROMPT, '-o', self.dest)
        self.assertEqual(r.returncode, 0, r.stderr)
        for suffix in ['kicad_sch', 'kicad_pcb', 'kicad_pro']:
            self.assertTrue((self.dest / f'indicator.{suffix}').is_file())
        board = (self.dest / 'indicator.kicad_pcb').read_text()
        self.assertIn('(segment', board)
        self.assertEqual(board.count('(footprint "'), 5)
        report = json.loads((self.dest / 'check.json').read_text())
        self.assertEqual(report['errors'], 0)
        self.assertEqual(report['unconnected'], 0)
        self.assertEqual(report['pins_checked'], 10)
        self.assertTrue((self.dest / 'index.html').is_file())
        (self.dest / 'bom.csv').write_text('manual edit')
        self.assertNotEqual(self.cli('draw', PROMPT, '-o', self.dest).returncode, 0)
        self.assertEqual((self.dest / 'bom.csv').read_text(), 'manual edit')

    def test_invalid_spec(self):
        base = dict(
            name='bad',
            width=36,
            height=24,
            parts=[
                dict(kind='r', ref='R1', value='10k', nets=['VCC', 'OUT']),
                dict(kind='header', ref='J1', value='IN', nets=['VCC', 'GND']),
            ],
        )
        src = self.dest.parent / 'bad.json'
        for patch in [
            {},
            {'nets': ['VCC', 'OUT'], 'ref': 'R1'},
            {'nets': ['VCC', 'OUT'], 'at': [0, 0]},
            {'nets': ['VCC', 'OUT'], 'bogus': 32},
        ]:
            base['parts'][1] = (
                dict(kind='header', ref='J1', value='IN', nets=['VCC', 'GND']) | patch
            )
            src.write_text(json.dumps(base))
            self.assertEqual(self.cli('build', src, '-o', self.dest).returncode, 2)
            self.assertFalse(self.dest.exists())

    def test_review_quantities(self):
        for prompt in (
            '5V LED，2个电源输入',
            '5V LED，3路输入',
            '2路5V供电 LED',
            '5V 两路电源指示灯',
            '5V 两路红色LED再加1个开关',
            '5V LED LED',
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(self.cli('plan', prompt).returncode, 2)

    def test_review_numbers(self):
        for prompt in ('5V 1:1分压板', '40x25 5V LED', '5V LED 40x25，2路'):
            with self.subTest(prompt=prompt):
                self.assertEqual(self.cli('plan', prompt).returncode, 0)

    def test_review_duplicate_key(self):
        src = self.dest.parent / 'duplicate.json'
        src.write_text(
            '{"name":"a","width":40,"height":25,"parts":[{"ref":"J1","kind":"header","value":"test","nets":["VCC","GND"]},{"ref":"R1","kind":"r","value":"10k","nets":["A","B"],"nets":["VCC","GND"]}]}'
        )
        r = self.cli('build', src, '-o', self.dest)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn('重复', r.stderr)
        self.assertFalse(self.dest.exists())

    def test_review_uuids(self):
        import re
        import board
        import design

        spec = design.validate(
            dict(
                name='switches',
                width=55,
                height=31,
                parts=[
                    design.part('J1', 'header', 'GPIO', 'IN1', 'IN2', 'GND'),
                    design.part('SW1', 'switch', 'NO', 'IN1', 'GND'),
                    design.part('SW2', 'switch', 'NO', 'IN2', 'GND'),
                ],
            )
        )
        data, _, _ = board.render(spec)
        ids = re.findall(r'\(uuid "([^"]+)"', data)
        self.assertEqual(len(ids), len(set(ids)))

    def test_review_symlink(self):
        other = self.dest.parent / 'other'
        self.dest.symlink_to(other, target_is_directory=True)
        self.assertNotEqual(self.cli('draw', PROMPT, '-o', self.dest).returncode, 0)
        self.assertFalse(other.exists())

    def test_press_example(self):
        r = self.cli('build', ROOT / 'examples/press.json', '-o', self.dest)
        self.assertEqual(r.returncode, 0, r.stderr)
        pcb = (self.dest / 'press.kicad_pcb').read_text()
        self.assertIn('(gr_text "+"', pcb)
        self.assertIn('(gr_text "-"', pcb)
        self.assertIn('SW_OUT', (self.dest / 'index.html').read_text())
        self.assertEqual(json.loads((self.dest / 'check.json').read_text())['warnings'], 0)

    def test_chat_forwarding(self):
        import os

        tool = self.dest.parent / 'codex'
        tool.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
        tool.chmod(0o755)
        prompt = '画一块板；保持 "5V" 输入 $(echo x)'
        r = subprocess.run(
            [ROOT / 'pcb', 'chat', prompt],
            env=dict(os.environ, PATH=str(tool.parent) + os.pathsep + os.environ['PATH']),
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(str(ROOT), r.stdout)
        self.assertIn('workspace-write', r.stdout)
        self.assertTrue(r.stdout.strip().endswith(prompt))
