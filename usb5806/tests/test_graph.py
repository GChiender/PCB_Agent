"""Graph behavior, no hardware. A chosen remote failure must never become local success."""
from pathlib import Path
import io,contextlib,sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bench,flow,station

class Decisions(unittest.TestCase):
    def check_path(self,remote=False,broken=None):
        calls=[]
        def job(name):
            def run():
                calls.append(name)
                if name==broken: raise ValueError('deliberate hold')
                return {'ok':True}
            return run
        fs={n:job(n) for n in 'evidence local windows native connectivity power_and_si assembly counterexamples review'.split()}
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            result=flow.graph(fs).invoke(dict(windows=remote,steps=[]))
        return calls,result
    def test_local_order(self):
        calls,r=self.check_path()
        self.assertEqual(calls,'evidence local native connectivity power_and_si assembly counterexamples review'.split())
        self.assertEqual(r['status'],'STUDY_COMPLETE_ONLY')
    def test_peer_failure(self):
        calls,r=self.check_path(True,'windows')
        self.assertEqual(calls,['evidence','windows'])
        self.assertEqual(r['status'],'STOPPED_AT_GATE')
    def test_each_gate_halts(self):
        for step in 'evidence local native connectivity power_and_si assembly counterexamples review'.split():
            with self.subTest(step=step):
                calls,r=self.check_path(broken=step)
                self.assertEqual(calls[-1],step)
                self.assertEqual(r['status'],'STOPPED_AT_GATE')
    def test_ssh_only_branch_when_requested(self):
        calls,r=self.check_path(True)
        self.assertNotIn('local',calls)
        self.assertIn('windows',calls)
        self.assertEqual(r['status'],'STUDY_COMPLETE_ONLY')
    def test_smoke_packet(self):
        with tempfile.TemporaryDirectory() as td:
            r=station.replay(Path(td))
            self.assertFalse(r['remote_windows'])
            self.assertEqual(r['matched_before_fill'],23)
    def test_draw_does_not_overwrite_work(self):
        import draw
        with tempfile.TemporaryDirectory() as td:
            saved=Path(td)/'USB5806_Lab.kicad_sch'
            saved.write_bytes(b'original')
            with self.assertRaises(FileExistsError):
                draw.draw(Path(td))
            self.assertEqual(saved.read_bytes(),b'original')
    def test_pulse_groups(self):
        self.assertEqual(bench.fault([(3,7),(11,12)]),'no_event_in_model')
        self.assertEqual(bench.fault([(11,12),(13,14)]),'double_pulse')
        self.assertEqual(bench.fault([(21,29)]),'continuous_low')
        with self.assertRaises(ValueError):bench.fault([(20,21),(17,18)])
    def test_hardware_rows_do_not_claim_validation(self):
        with tempfile.TemporaryDirectory() as td,contextlib.redirect_stdout(io.StringIO()):
            p=Path(td)
            bench.run(p)
            self.assertEqual((p/'bench-template.csv').read_text().count('未测'),19)
            self.assertFalse(flow.get(p/'bench.json')['electrically_tested'])
