"""Black-box OrangeCrab span and width review over the real Portguard CLI."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]


def run(*args, data=None):
    result=subprocess.run([sys.executable,"-B","-X","utf8","pcb","ports",*args],
                          cwd=ROOT,input=json.dumps(data),capture_output=True,
                          encoding="utf8",timeout=115)
    if result.stderr or not result.stdout:
        raise AssertionError((result.returncode,result.stderr[:350]))
    return result.returncode,json.loads(result.stdout)


def leg(**changes):
    # Synthetic pad-to-pad, 4:3. The beginning, end and solid clearance
    # can all be valid on a needless L-shaped detour.
    return dict(dict(kind="span",ends=[[0,0],[.4,.3]],points=[[0,0],[.1,0],[.4,.3]],
                     widths=[.089,.089],zone_limits=[.089,.089],context="open",contacts=0,
                     actual=[.1,.25,.5,.5],direct=[.1,.25,.5,.5]),**changes)


class Scope(unittest.TestCase):
    def check(self,data,expected):
        code,row=run("lessons","--check",data=data)
        self.assertEqual(code,expected,str(row)[:240])
        self.assertFalse(row["production"])
        return row

    def test_off_axis_open_vs_straight(self):
        old=self.check(leg(),3)
        self.assertIn("CENTER_OPEN",old["avoid"])
        self.assertAlmostEqual(old["measurement"]["offset"],.06)
        straight=leg(points=leg()["ends"],widths=[.089])
        new=self.check(straight,0)
        self.assertTrue(new["measurement"]["centered"])
        self.assertIn("CENTER_OPEN",new["keep"])
        self.assertAlmostEqual(new["measurement"]["length"],.5)
        self.assertEqual(new["measurement"]["action"],"KEEP")

    def test_straight_but_too_close(self):
        pts=leg()["ends"]
        for d in [[.1,.22426,.5,.5],[.088,.25,.5,.5],[.1,.25,.05,.6],[.2,.4,.2,.499]]:
            r=self.check(leg(points=pts,widths=[.089],actual=d,direct=d),3)
            self.assertIn("SPAN_SPACE",r["avoid"])
            self.assertFalse(r["measurement"]["action"]=="REVIEW_JOG")
        for change in [dict(context="matched"),dict(contacts=1),dict(contacts=None),
                       dict(context="ambiguous"),dict(context="unknown"),
                       dict(direct=[.1,.249,.2,.8]),dict(direct=[.2,.3,None,.8]),
                       dict(widths=[.105,.089]),dict(actual=[.1,None,.2,.8])]:
            r=self.check(leg(**change),4)
            self.assertIn("CENTER_OPEN",r["unknown"])
            self.assertEqual(r["measurement"]["action"],"HOLD")
        for error in [dict(widths=[.089]),dict(points=[[0,0],[0,0],[.4,.3]]),
                      dict(points=pts,widths=[.089],direct=[0,.5,.5,.5]),
                      dict(widths=[-.089,.121]),dict(context="no data")]:
            self.check(leg(**error),2)

    def test_width_short_neck_and_long_run(self):
        example=dict(kind="width",role="supply",segments=[[.4,9.5],[.2,.5]],
                     baseline=[.4,.2],basis="frozen",copper_um=None,
                     rho=None,amperes=None)
        data=self.check(example,4)
        self.assertEqual(data["measurement"]["squares"],26.25)
        self.assertIsNone(data["measurement"]["drop_mv"])
        self.assertIn("WIDTH_CONTEXT",data["unknown"])
        trial=dict(example,copper_um=35.,rho=.0175,amperes=1.)
        neck=self.check(trial,4)
        self.assertEqual(neck["measurement"]["drop_mv"],13.125)
        self.assertEqual(neck["measurement"]["relative_peak"],2.)
        long=self.check(dict(trial,segments=[[.2,10.]],baseline=[.2]),4)
        self.assertEqual(long["measurement"]["drop_mv"],25.)
        self.assertIn("WIDTH_LOCK",self.check(dict(trial,segments=[[.4,9.5],[.089,.5]]),3)["avoid"])
        self.assertIn("WIDTH_LOCK",self.check(dict(trial,basis="class_only"),3)["avoid"])
        self.assertIn("WIDTH_LOCK",self.check(dict(trial,basis="reference_only"),3)["avoid"])
        self.assertIn("WIDTH_LOCK",self.check(dict(trial,basis="automatic"),3)["avoid"])
        self.check(dict(trial,copper_um=0),2)
        self.check(dict(trial,segments=[[.4,1.],[.3,0.]]),2)
        self.check(dict(trial,role="differential"),2)
        fast=self.check(dict(example,role="differential"),4)
        self.assertIn("pair_gap",fast["measurement"]["needs"])
        self.assertIsNone(fast["measurement"]["drop_mv"])

    def test_u4_physical_not_net_label(self):
        # F3/G3 are the lower-byte DQS pair on the 96-ball x16, regardless
        # of the matching project calling its two nets "RAM_UDQS".
        sample=dict(kind="lane",component="MT41K64M16TW",ball="E3",length=15.4,
                    reference={"F3":15.4,"G3":15.4,"C7":16.68,"B7":16.68})
        r=self.check(sample,0)
        self.assertEqual(r["measurement"]["compare"],["F3","G3"])
        self.assertEqual(r["measurement"]["delta"],[0.,0.])
        other=self.check(dict(sample,ball="D7"),4)
        self.assertIn("BYTE_LENGTH",other["avoid"])
        self.assertEqual(other["measurement"]["compare"],["C7","B7"])
        self.assertEqual(other["measurement"]["limit"],1.27)
        self.assertEqual(self.check(dict(sample,ball="D3"),4)["measurement"]["lane"],"upper")
        self.assertIn("BYTE_LENGTH",self.check(dict(sample,length=16.670001),4)["avoid"])
        self.check(dict(sample,length=16.67),0)
        self.check(dict(sample,ball="T7"),2)
        # Length for the other byte cannot silently fill a missing reference.
        self.check(dict(sample,reference={"C7":16.68,"B7":16.68}),2)
        self.check(dict(sample,component="unverified"),2)
        self.check(dict(sample,ball="G3",length=15.654001),2)  # two conflicting lengths for G3
        self.check(dict(sample,ball="G3",length=15.654001,reference={"F3":15.4}),4)
        self.check(dict(sample,ball="J7",length=16.12,reference={"K7":16.93}),4)

    def test_equal_net_counts_do_not_prove_equal_branches(self):
        d=dict(kind="consequence",expected=2,executed=2,nominal=0,displaced=0,
               outside=0,land_only=0)
        self.check(d,0)
        for bad in [dict(nominal=1),dict(displaced=1),dict(outside=1)]:
            self.assertIn("CUT_EQUIVALENCE",self.check(dict(d,**bad),3)["avoid"])
        self.assertIn("LAND_CONTACT",self.check(dict(d,land_only=1),4)["avoid"])
        self.check(dict(d,executed=1),4)
        self.check(dict(d,executed=3),2)
        self.check(dict(d,executed=0,expected=0),4)
        self.check(dict(d,displaced=-1),2)


class Board(unittest.TestCase):
    def test_current_board_review_covers_every_section(self):
        code,d=run("replay","--eighth","--net","VBATT")
        self.assertEqual(code,3,str(d)[:200])
        self.assertEqual(d["revision"],8)
        self.assertFalse(d["production"])
        self.assertEqual(d["revision_runs"],340)
        self.assertEqual(d["previous"]["tracks"],3281)
        self.assertEqual(d["current"]["drills"],512)
        self.assertEqual(d["current"]["unconnected"],0)
        self.assertEqual(d["sweep"]["nets"],170)
        self.assertEqual(d["sweep"]["before"],894)
        self.assertEqual(d["sweep"]["tracks"],d["current"]["tracks"])
        self.assertEqual(d["sweep"]["after"],sum(d["sweep"]["categories"].values()))
        self.assertGreater(d["sweep"]["centred"],391)
        self.assertGreater(d["manual"]["count"],39)
        self.assertEqual(d["manual"]["width_changes"],0)
        self.assertGreater(d["revision_trials"],0)
        self.assertEqual(d["cuts"]["S"]["changed_partitions"],0)
        self.assertEqual(d["cuts"]["Z"]["outside_links"],0)
        self.assertEqual(d["focus"]["name"],"VBATT")
        self.assertGreater(d["focus"]["center_review"]["changed"],0)
        self.assertGreater(d["focus"]["width_review"]["length"],0)
        self.assertIn("WIDTH_CONTEXT",d["experience"]["scope"]["unknown"])
        self.assertIn("SPAN_SPACE",d["experience"]["scope"]["avoid"])

    def test_current_drc_pins_reviewed_download(self):
        code,r=run("drc","--eighth")
        self.assertEqual(code,3,str(r)[:200])
        self.assertEqual(r["revision"],8)
        self.assertEqual(r["physical"]["drills"],512)
        self.assertGreater(r["geometry"]["pairs"],0)
        self.assertEqual(r["strict"]["unconnected"],0)
        self.assertEqual(r["downloaded"]["unconnected"],0)
        self.assertGreater(r["strict"]["errors"],0)
        self.assertGreater(r["strict"]["warnings"],0)
        self.assertFalse(r["production"])
        code,row=run("replay","--eighth","--net","RAM_D3")
        self.assertEqual(code,3)
        self.assertEqual(row["focus"]["width_review"]["rule"][0],"DDR3_DQS0_LM1.0")
        self.assertEqual(row["focus"]["memory"]["physical"]["compare"],["RAM_UDQS+","RAM_UDQS-"])
        self.assertIn("BYTE_LENGTH",row["experience"]["scope"]["avoid"])


class Pour(unittest.TestCase):
    def test_same_gap_two_zone_rules(self):
        d=leg(points=leg()["ends"],widths=[.089],actual=[.24,.39,.125540985,.7],
              direct=[.24,.39,.125540985,.7],zone_limits=[.2,.2])
        code,r=run("lessons","--check",data=d)
        self.assertEqual(code,3,str(r)[:220])
        self.assertIn("ZONE_SPACE",r["avoid"])
        self.assertEqual(run("lessons","--check",data={k:v for k,v in d.items() if k!="zone_limits"})[0],2)
        self.assertAlmostEqual(r["measurement"]["deficit"],.074459015)
        code,r=run("lessons","--check",data=dict(d,zone_limits=[.1,.1]))
        self.assertEqual(code,0,str(r)[:200])
        sample=dict(d,points=leg()["points"],widths=leg()["widths"],actual=[.2,.42,.25,.65])
        code,r=run("lessons","--check",data=sample)
        self.assertEqual(code,4)
        self.assertEqual(r["measurement"]["action"],"HOLD")
        weak=dict(d,zone_limits=[0.,0.],actual=[.24,.39,.08,.7],direct=[.24,.39,.08,.7])
        self.assertEqual(run("lessons","--check",data=weak)[0],3)
        self.assertEqual(run("lessons","--check",data=dict(d,zone_limits=[.1,.2]))[0],2)

class Evidence(unittest.TestCase):
    def test_distinguish_width_claim(self):
        d=dict(kind="width",role="supply",segments=[[.4,9.5],[.2,.5]],baseline=[.4,.2],
               basis="frozen",copper_um=None,rho=None,amperes=None)
        code,r=run("lessons","--check",data=dict(d,claim="electrical"))
        self.assertEqual(code,4,str(r)[:170])
        self.assertIn("WIDTH_CONTEXT",r["avoid"])
        self.assertNotIn("WIDTH_CONTEXT",r["unknown"])
        code,r=run("lessons","--check",data=dict(d,claim="geometry"))
        self.assertEqual(code,0,str(r)[:170])
        self.assertIn("WIDTH_CONTEXT",r["keep"])
        self.assertFalse(r["production"])
        self.assertEqual(run("lessons","--check",data=dict(d,claim="auto"))[0],2)

class WidthPattern(unittest.TestCase):
    def test_gauge_changes_by_distance(self):
        # One longer segment sets the primary width despite its low count.
        d=dict(kind="profile",original=[[.089,.353553391],[.121,14.996527452]],observed=[[.089,17.319996891]])
        code,r=run("lessons","--check",data=d)
        self.assertEqual(code,4,str(r)[:170])
        self.assertIn("WIDTH_DOMINANT",r["avoid"])
        self.assertEqual(r["measurement"]["reference"],.121)
        self.assertEqual(r["measurement"]["current"],.089)
        self.assertFalse(r["production"])
        good=dict(d,observed=[[.089,.4],[.089,.44],[.121,7.46]])
        code,r=run("lessons","--check",data=good)
        self.assertEqual(code,0)
        self.assertIn("WIDTH_DOMINANT",r["keep"])
        self.assertEqual(r["measurement"]["current"],.121)
        for data in ([ [.089,.3],[.121,.2],[.121,.1] ],[]):
            code,r=run("lessons","--check",data=dict(d,observed=data))
            self.assertEqual(code,4)
            self.assertIn("WIDTH_DOMINANT",r["unknown"])
        for invalid in ([[-.2,.8]], [[.2,0]], [[.121]], [[.2,None]]):
            self.assertEqual(run("lessons","--check",data=dict(d,observed=invalid))[0],2)

class ReviewInput(unittest.TestCase):
    def test_finite_input_overflow_is_invalid(self):
        measurements=[
            dict(kind="profile",original=[[1,1e308],[1,1e308]],observed=[]),
            dict(kind="width",role="supply",segments=[[1,1e308],[1,1e308]],
                 baseline=[1,1],basis="frozen",copper_um=None,rho=None,amperes=None)]
        for case in measurements:
            result=subprocess.run([sys.executable,"-B","-X","utf8","pcb","ports","lessons","--check"],
                            cwd=ROOT,input=json.dumps(case),capture_output=True,encoding="utf8",timeout=40)
            self.assertEqual((result.returncode,result.stderr),(2,""))
            self.assertEqual(json.loads(result.stdout)["decision"],"INVALID")

    def test_center_unknown_contact_needs_review(self):
        mid=leg(points=leg()["ends"],widths=[.089],contacts=None)
        multi=leg(points=[[0,0],[.2,.15],[.4,.3]],widths=[.089,.10],contacts=1,direct=[None]*4)
        for q in [mid,multi,dict(mid,contacts=0,context="matched"),dict(mid,contacts=0,context="power_loop")]:
            code,r=run("lessons","--check",data=q)
            self.assertEqual(code,4,str(r)[:220])
            self.assertIn("CENTER_OPEN",r["unknown"])
            self.assertTrue(r["measurement"]["centered"])
            self.assertEqual(r["measurement"]["action"],"HOLD")
        self.assertEqual(run("lessons","--check",data=dict(mid,contacts=0))[0],0)
        self.assertEqual(run("lessons","--check",data=dict(mid,contacts=1))[0],2)

    def test_distinct_plane_rules_relevant_to_spans(self):
        watch=leg(actual=[.325,.4,.2005,1.1],direct=[.24,.265,.124849253,1.1],zone_limits=[.2,.2])
        code,r=run("lessons","--check",data=watch)
        self.assertEqual(code,4)
        self.assertAlmostEqual(r["measurement"]["direct_deficit"],.075150747)
        self.assertEqual(r["measurement"]["action"],"HOLD")
        self.assertEqual(run("lessons","--check",data=dict(watch,zone_limits=[.2,.1]))[0],3)

    def test_physical_decision_precedes_net_class(self):
        for name,flag,alt in [("RAM_D3",True,False),("RAM_D0",False,True),("RAM_A15",None,True)]:
            code,r=run("replay","--eighth","--net",name)
            self.assertEqual(code,3,str(r)[:130])
            m=r["focus"]["memory"]
            self.assertIs(m.get("watch"),flag,name)
            self.assertIs(m["class_estimate"]["watch"],alt,name)
            self.assertEqual(m.get("used_by"),[] if name=="RAM_A15" else ["1G","4G"])
            if flag is not None:
                self.assertEqual(m["watch"],m["physical"]["watch"])
                self.assertIn("F3",m["strobes"])


class ApertureReview(unittest.TestCase):
    def test_primitive_net_class_and_ellipse(self):
        # End of the round U9.19 primitive vs. GND t463 (8-O404).
        draft=dict(kind="spacing",gap=.090926917,limits=[.0889,.0889],
                   basis="polygon",native_error=False)
        code,a=run("lessons","--check",data=draft)
        self.assertEqual(code,4,str(a)[:150])
        self.assertIn("LOCAL_CLEARANCE",a["unknown"])
        code,b=run("lessons","--check",data=dict(draft,native_error=True))
        self.assertEqual(code,3)
        self.assertIn("LOCAL_CLEARANCE",b["avoid"])
        true=dict(draft,gap=.088237155,basis="primitive")
        code,a=run("lessons","--check",data=true)
        self.assertEqual(code,3)
        self.assertAlmostEqual(a["measurement"]["margin"],-.000662845,places=9)
        # The two 0.0889 mm classes and t145 have small but positive nominal space.
        near=dict(true,gap=.088901)
        self.assertEqual(run("lessons","--check",data=near)[0],0)
        self.assertEqual(run("lessons","--check",data=dict(near,limits=[.0889,.089]))[0],3)
        self.assertEqual(run("lessons","--check",data=dict(near,limits=[.0889]))[0],2)
        # Single-track growth consumes edge margin, with neither CAD nor endpoint changes.
        a=dict(true,gap=.097883063,limits=[.089,.0889])
        self.assertEqual(run("lessons","--check",data=a)[0],0)
        code,z=run("lessons","--check",data=dict(a,edge_growth=.016))
        self.assertEqual(code,3)
        self.assertAlmostEqual(z["measurement"]["margin"],-.007116937,places=9)

    def test_replayed_probe_uses_precise_inputs(self):
        code,row=run("replay","--eighth","--net","RAM_D3")
        self.assertEqual(code,3)
        self.assertIn("limits",row["sweep"])
        local=row["sweep"]["limits"]
        self.assertEqual(local["tracks"],[7280,3281,3133])
        self.assertEqual(local["solid_failures"],[[463],[],[]])
        self.assertEqual(local["held"],[98,1009,1005])
        self.assertEqual(local["sections"],894)
        self.assertFalse(row["production"])
        self.assertIn("LOCAL_CLEARANCE",row["experience"]["scope"]["avoid"])
        self.assertEqual(row["focus"]["width_review"]["probe"]["held"][0],4)
