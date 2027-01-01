"""Public-entry tests for the manually rerouted board."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
ROOT=Path(__file__).resolve().parents[2]

def run(*args,data=None):
    return subprocess.run([sys.executable,'-IB','-X','utf8',str(ROOT/'portguard/cli.py'),*args],
                          input=json.dumps(data).encode() if data is not None else None,capture_output=True)

class Measured(unittest.TestCase):
    def check(self,x,code):
        p=run("lessons","--check",data=x)
        self.assertEqual(p.returncode,code,(p.stdout[:280],p.stderr[:250]))
        obj=json.loads(p.stdout)
        self.assertFalse(obj['production'])
        return obj

    def test_aperture(self):
        inp=dict(kind="pad_window",gap=.1645,clearance=.0889,pad=.375,opening=.375)
        x=self.check(inp,3)
        self.assertIn('LOCAL_MASK',x['avoid'])
        self.assertAlmostEqual(x['measurement']['shortfall'],.2105)
        self.assertIn('LOCAL_MASK',self.check(dict(inp,gap=.4745),0)['keep'])
        self.check(dict(inp,pad=.0889,opening=.41,gap=.34),3)

    def test_unknown_rule(self):
        inp=dict(kind='pad_window',gap=.1645,clearance=.0889,pad=None,opening=.1)
        self.check(inp,4)
        self.check(dict(inp,gap=-.001),3)
        self.check(dict(inp,opening=""),2)

    def test_count_real_bends(self):
        x=dict(kind="tune_receipt",specified=7,observed=6,length=13.81373533,limits=[16.894374174,16.894321410],tolerance=2.54)
        out=self.check(x,3)
        self.assertEqual(set(out['avoid']),{'CREST_COUNT','ENDPOINT_BUDGET'})
        self.assertAlmostEqual(out['measurement']['excess'],.540638844)
        self.assertIn('CREST_COUNT',self.check(dict(x,length=14.883774002),3)['avoid'])
        self.assertIn('ENDPOINT_BUDGET',self.check(dict(x,observed=7),3)['avoid'])
        self.check(dict(x,observed=7,length=14.883774002),0)
        self.check(dict(x,observed=True),2)

    def test_power_groups(self):
        good=dict(kind="island_receipt",terminals=6,first=1,reload=1,unconnected=0)
        self.check(good,0)
        for change in [dict(first=2),dict(reload=2),dict(unconnected=1)]:
            self.assertIn('ISLAND_BRIDGE',self.check(dict(good,**change),3)['avoid'])
        self.check(dict(good,first=0),2)
        self.check(dict(good,terminals=1),2)
        self.check(dict(good,reload=None),4)

    def test_backslide(self):
        s=dict(kind='drill_change',before=.234053744,after=.220618362,floor=.25)
        self.assertIn('DRILL_REGRESSION',self.check(s,3)['avoid'])
        self.check(dict(s,after=.246),4)
        self.check(dict(s,after=.26),0)
        self.check(dict(s,after=None),4)

    def test_comparison_command(self):
        p=run('compare','--net','RAM_A4')
        self.assertEqual(p.returncode,3,(p.stdout[:320],p.stderr[:240]))
        d=json.loads(p.stdout)
        self.assertEqual(d['focus']['name'],'RAM_A4')
        self.assertEqual(len(d['focus']['cells']),7)
        self.assertEqual([c['count'] for c in d['editions']],[7280,3147,4131])
        self.assertEqual(d['decision'],'BLOCK')
        self.assertFalse(d['production'])
        self.assertEqual(d['net_count'],170)
        self.assertEqual(d['cells'],135)
        self.assertEqual(d['layout']['positions'],0)
        self.assertIn('review_drill',d['path'])
        self.assertAlmostEqual(d['focus']['v'][2]['timing']['delta'],2.010600172)
        self.assertEqual(d['comparison_state'],'frozen')
        self.assertFalse(d['timing_verified'])

    def test_addressless(self):
        p=run("compare","--net","missing-net-ADIS")
        self.assertEqual(p.returncode,2)
        self.assertEqual(json.loads(p.stdout)['decision'],'INVALID')
        result=run("compare","--net","Net-(U3-PadR16)")
        self.assertEqual(result.returncode,3)
        self.assertEqual(json.loads(result.stdout)['focus']['flag'],'single')

    def test_gap_change_is_not_a_release(self):
        sys.path.insert(0,str(ROOT))
        try:
            from portguard import manual_review as m
            import json
            from portguard.current import sealed
            from portguard.center import block
            html=ROOT/'notes/Blind6/index.html'
            sealed(html)
            v=block(html.read_bytes().replace(b"\r\n",b"\n"),'ocTenData',m.REPORT)
            s=dict(record=v,path=[])
            data=m.measured(s)
            self.assertEqual(data['screens']['power']['selected']['measurement']['loaded'],2)
            self.assertEqual(data['screens']['power']['earlier']['decision'],'BLOCK')
            self.assertEqual(data['screens']['drill']['selected']['decision'],'REVIEW')
            v['nets'][21]['v'][2]['timing']=None
            with self.assertRaises(ValueError):
                m.measured(s)
        finally:
            sys.path.pop(0)

    def test_incomplete_native_link_does_not_pass(self):
        sys.path.insert(0,str(ROOT))
        try:
            from portguard import manual_review as m
            self.assertTrue(hasattr(m,"read_islands"))
            a=dict(first={'count':1,'unc':0,'run':'a','pcb':'x'},reload=None)
            first=m.read_islands(a,3)
            self.assertEqual(first['decision'],'REVIEW')
            self.assertEqual(first['measurement']['loaded'],1)
            a['reload']=a['first'].copy()
            with self.assertRaises(ValueError):
                m.read_islands(a,3)
        finally:sys.path.pop(0)


class DrillWitness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0,str(ROOT))
        try:
            from portguard import manual_review as m
            from portguard.center import block
            cls.m=m
            page=ROOT/'notes/Blind6/index.html'
            cls.data=block(page.read_bytes().replace(b"\r\n",b"\n"),"ocTenData",m.REPORT)
        finally:
            sys.path.pop(0)

    def setUp(self):
        from copy import deepcopy
        self.s=dict(record=deepcopy(self.data),path=[])
        self.net=self.s['record']['nets'][13]
        self.hole,=self.net["holes"]
        self.assertEqual((self.net["name"],self.hole["hole"],self.hole["r"]),("JTAG_TDO","v77",.075))

    def test_drill_marker_retains_nearest_segment_and_width(self):
        point=self.hole['gaps'][2]
        self.m.probe_windows(self.s)
        for coord in (1,2,3):
            with self.subTest(coord=coord):
                orig=point[coord]
                point[coord]+=0.000001
                with self.assertRaises(ValueError):
                    self.m.probe_windows(self.s)
                point[coord]=orig
        self.hole['hole']='v78'
        with self.assertRaises(ValueError):
            self.m.probe_windows(self.s)

    def test_drill_below_threshold_uses_stored_precision(self):
        import math
        h=self.hole
        p=self.net["v"][0]
        x=round(h['x']+.399999,6)
        y=round(h['y']+.000873,6)
        gap=round(math.hypot(.399999,.000873)-.075-.075,9)
        self.assertTrue(.2499999<gap<.25)
        p.update(t=[[h["layer"],.15,x,y,round(x+1,6),y]],combinations=1,min_gap=gap)
        h["gaps"][0]=[gap,x,y,.15]
        self.m.probe_windows(self.s)
        p["min_gap"]=.25
        with self.assertRaises(ValueError):
            self.m.probe_windows(self.s)
        x=round(h['x']+.4,6)
        p.update(t=[[h["layer"],.15,x,h['y'],round(x+1,6),h['y']]],combinations=0,min_gap=None)
        h["gaps"][0]=[.25,x,h['y'],.15]
        self.m.probe_windows(self.s)
