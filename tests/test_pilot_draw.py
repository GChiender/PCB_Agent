import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
REQUEST = dict(name='winpilot', supply_v=5, width_mm=50, height_mm=32, layers=4,
               led_count=2, resistor_ohm=680, switch='NO', npth_mm=3.2)


class PilotTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name)
        self.out = self.work / 'result'

    def draw(self, **overrides):
        req = self.work / 'request.json'
        req.write_text(json.dumps({**REQUEST, **overrides}))
        return subprocess.run([sys.executable, '-IB', ROOT / 'windows/pilot_draw.py', req, self.out],
                              cwd=self.work, capture_output=True, text=True, timeout=20)

    def test_real_board(self):
        cmd = self.draw()
        self.assertEqual(cmd.returncode, 0, cmd.stderr)
        pcb = (self.out/'winpilot.kicad_pcb').read_text()
        self.assertEqual(pcb.count(' np_thru_hole '), 2)
        self.assertEqual(pcb.count('(drill 3.2)'), 2)
        self.assertIn('(filled_polygon (layer "In1.Cu")', pcb)
        self.assertIn('(filled_polygon (layer "In2.Cu")', pcb)
        cli = ROOT / 'tools/kicad-cli'
        subprocess.run([cli,'pcb','drc','--format','json','--schematic-parity',
                        '--all-track-errors','--exit-code-violations','-o','drc.json',
                        'winpilot.kicad_pcb'],cwd=self.out,check=True,capture_output=True,timeout=40)
        data = json.loads((self.out/'drc.json').read_text())
        for key in ('violations','schematic_parity','unconnected_items'):
            self.assertEqual(data[key], [])
        self.assertNotEqual(self.draw().returncode, 0)
        self.assertEqual((self.out/'winpilot.kicad_pcb').read_text(), pcb)

    def test_no_silent_mismatch(self):
        for override in (dict(layers=6),dict(supply_v=12),dict(note='other')):
            cmd = self.draw(**override)
            self.assertNotEqual(cmd.returncode, 0)
            self.assertIn('Request outside the four-layer pilot specification',cmd.stderr)
            self.assertFalse(self.out.exists())

    def test_isolated_scripts_and_five_footprints(self):
        import board
        import design
        for rel in ('windows/pilot_draw.py','board.py','design.py','schematic.py','project.py'):
            shutil.copyfile(ROOT / rel, self.work / Path(rel).name)
        needed = [design.FOOTPRINTS[k].format(n=2) for k in ('header','switch','led','r')]
        for lib_id in needed + ['MountingHole:MountingHole_3.2mm_M3']:
            lib, name = lib_id.split(':')
            rel = Path(lib+'.pretty')/(name+'.kicad_mod')
            dst = self.work/'footprints'/rel
            dst.parent.mkdir(parents=True)
            shutil.copyfile(board.library_root()/rel, dst)
        (self.work/'request.json').write_text(json.dumps(REQUEST))
        subprocess.run([sys.executable, '-X', 'utf8', '-IB', 'pilot_draw.py', 'request.json', 'result'],
                       cwd=self.work, capture_output=True, check=True, timeout=20)
        self.assertEqual({f.name for f in self.out.iterdir()}, {
            'design.json', 'bom.csv', 'geometry.json', 'fp-lib-table', 'sym-lib-table',
            'BoardAgent.kicad_sym', 'winpilot.kicad_sch', 'winpilot.kicad_pcb', 'winpilot.kicad_pro'})
        stats = json.loads((self.out/'geometry.json').read_text())
        self.assertEqual(stats['planes'], {'In1.Cu':'GND','In2.Cu':'VCC'})
        self.assertEqual(stats['holes_mm'], [[5,5,3.2],[45,27,3.2]])
