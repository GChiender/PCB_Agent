"""The protected design is a physical path, not a point-to-point chord."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]


def run(*args,data=None):
    p=subprocess.run([sys.executable,"-B","-X","utf8","pcb","ports",*args],cwd=ROOT,
                     input=json.dumps(data),capture_output=True,encoding="utf8",timeout=150)
    if p.stderr or not p.stdout:
        raise AssertionError((p.returncode,p.stderr[:260]))
    return p.returncode,json.loads(p.stdout)


class Guards(unittest.TestCase):
    def examine(self,item,status):
        rc,out=run("lessons","--check",data=item)
        self.assertEqual(rc,status,str(out)[:250])
        self.assertFalse(out["production"])
        return out

    def test_preserve_every_vertex(self):
        # A tuning U with three legs, not a straight pair of end points.
        u=[[0,0],[0,400000],[300000,400000],[300000,0]]
        q=dict(kind="pathlock",path=u,after=[u[0],[0,100000],*u[1:]],old=[89000]*3,
               widths=[89000,121000,121000,121000],declared=[89000,121000,121000,121000],
               method="manual",target=True)
        z=self.examine(q,0)
        self.assertIn("TUNING_PATH",z["keep"])
        self.assertEqual(z["measurement"]["splits"],1)
        self.assertEqual(z["measurement"]["original_nm"],1100000)
        self.assertEqual(z["measurement"]["mapped"],[0,0,1,2])
        for x in ([[0,0],[0,100000],[0,399999],*u[2:]], [u[0],[1,100000],*u[1:]],
                  [u[0],[0,500000],*u[1:]], [u[0],[0,-1000],*u[1:]]):
            self.assertIn("TUNING_PATH",self.examine(dict(q,after=x),3)["avoid"])
        flat=dict(q,after=[u[0],u[-1]],widths=[121000],declared=[121000])
        self.assertIn("TUNING_PATH",self.examine(flat,3)["avoid"])
        for k in [dict(method="automatic"),dict(method="reference"),dict(declared=[89000]*4),
                  dict(target=False),dict(widths=[88000]*4,declared=[88000]*4)]:
            self.assertIn("WIDTH_AUTHORITY",self.examine(dict(q,**k),3)["avoid"])
        fixed=dict(q,after=u,target=False,old=[89000]*3,declared=[89000]*3,widths=[89000]*3,method="unchanged")
        self.examine(fixed,0)
        for bad in (dict(old=[0]*3),dict(widths=[1]),dict(after=[[0,0],[0,0],*u[1:]]),
                    dict(after=[u[0],[0.3,100000],*u[1:]]),dict(target=1)):
            self.examine(dict(q,**bad),2)

    def test_shared_budget(self):
        # Each 16 um lateral growth fits by itself, not simultaneously.
        q=dict(kind="corridor",gap=.118,required=.089,before=[.089,.089],after=[.121,.089])
        a=self.examine(q,0)
        self.assertEqual(a["measurement"]["margin"],.013)
        b=self.examine(dict(q,after=[.121,.121]),3)
        self.assertEqual(b["measurement"]["margin"],-.003)
        self.assertIn("SHARED_CLEARANCE",b["avoid"])
        spent=self.examine(dict(q,gap=.121,after=[.121,.121]),3)
        self.assertTrue(spent["measurement"]["exhausted"])
        self.assertFalse(spent["measurement"]["below_rule"])
        self.examine(dict(q,gap=.121000001,after=[.121,.121]),0)
        self.examine(dict(q,gap=.089,after=[.089,.089]),0)
        self.examine(dict(q,gap=.120999999,after=[.121,.121]),3)
        # An old error is still an error, even with no new copper.
        p=dict(q,gap=.22426279,required=.25,before=[.089],after=[.089])
        x=self.examine(p,3)
        self.assertFalse(x["measurement"]["aggravated"])
        self.assertTrue(self.examine(dict(p,after=[.121]),3)["measurement"]["aggravated"])
        self.examine(dict(q,gap=None),4)
        self.examine(dict(q,before=[.089]),2)
        self.examine(dict(q,required=0),2)

    def test_measured_plane_is_independent_of_nominal_width(self):
        p=dict(kind="plane",length=.565686132,covered=0.)
        a=self.examine(p,4)
        self.assertIn("REFERENCE_PROJECTION",a["avoid"])
        self.assertEqual(a["measurement"]["uncovered"],p["length"])
        self.assertFalse(a["measurement"]["return_verified"])
        self.assertIn("REFERENCE_PROJECTION",self.examine(dict(p,covered=None),4)["unknown"])
        self.assertIn("REFERENCE_PROJECTION",self.examine(dict(p,covered=p["length"]),0)["keep"])
        for updates in (dict(covered=-.1),dict(covered=.565686133),dict(length=0.),dict(length=True)):
            self.examine(dict(p,**updates),2)

    def test_meander_pitch(self):
        q=dict(kind="fold",pitch=.36,before=[.089,.089],after=[.089,.089],overlap=.7)
        self.assertEqual(self.examine(q,0)["measurement"]["gap"],.271)
        changed=self.examine(dict(q,after=[.121,.121]),4)
        self.assertEqual(changed["measurement"]["gap"],.239)
        self.assertIn("FOLD_COUPLING",changed["avoid"])
        self.assertIn("FOLD_BRIDGE",self.examine(dict(q,pitch=.121,after=[.121,.121]),3)["avoid"])
        self.examine(dict(q,overlap=0),2)
        self.examine(dict(q,after=[.121]),2)
        self.examine(dict(q,pitch=-.1),2)

    def test_stack_drawing_is_not_an_impedance_measurement(self):
        q=dict(kind="cross_section",ohms=90,layer=3,widths=[.13,.13],gap=.15,references=[2,4],claim="nominal")
        self.assertIn("FAB_SECTION",self.examine(q,0)["keep"])
        for c in [dict(layer=6,references=[5]),dict(gap=.16),dict(widths=[.13,.129]),
                  dict(references=[2]),dict(layer=4,references=[5]),dict(gap=None)]:
            self.examine(dict(q,**c),4)
        self.assertIn("IMPEDANCE_CLAIM",self.examine(dict(q,claim="verified"),3)["avoid"])
        self.examine(dict(q,ohms=100,widths=[.105,.105],layer=6,references=[5]),0)
        self.examine(dict(q,ohms=50,widths=[.121],gap=None,layer=1,references=[2]),0)
        self.examine(dict(q,ohms=50,widths=[.121],gap=None,layer=4,references=[5]),4)
        self.examine(dict(q,ohms=50),2)
        self.examine(dict(q,references=[2,2,4]),2)
        self.examine(dict(q,layer=4),2)  # cannot reference itself
        self.examine(dict(q,layer=0),2)

    def test_neck_span(self):
        q=dict(kind="neck",widths=[.089,.121,.121],lengths=[.35,5.,4.],reasons=["pin","main","main"])
        a=self.examine(q,0)
        self.assertEqual(a["measurement"]["runs"],2)
        self.assertEqual(a["measurement"]["neck_length"],.35)
        self.assertEqual(a["measurement"]["squares"],round(.35/.089+9/.121,9))
        self.assertIn("NECK_REASON",self.examine(dict(q,reasons=["main"]*3),4)["avoid"])
        self.examine(dict(q,widths=[.089,.089,.089],reasons=["main"]*3),0)
        self.examine(dict(q,lengths=[1.,1.]),2)
        self.examine(dict(q,widths=[-.1,.1,.1]),2)
        self.examine(dict(q,lengths=[0.,2.,3.]),2)

    def test_width_step_context(self):
        r=dict(kind="steps",widths=[.121,.089,.089,.121],lengths=[1.,.21,.22,2.],
               margin=[.05,.006,.08,.1],basis=["main","obstacle","obstacle","main"])
        # The central pair of legs is one neck in physical order. One
        # limiting object prevents treating it as a needless change.
        a=self.examine(r,0)
        self.assertEqual(a["measurement"]["changes"],2)
        self.assertEqual(a["measurement"]["returns"],[[1,2,.43,"limited"]])
        edge=self.examine(dict(r,margin=[.05,.016,.08,.1]),0)
        self.assertEqual(edge["measurement"]["returns"][0][-1],"limited")
        self.examine(dict(r,margin=[.05,.016000001,.08,.1]),4)
        q=dict(r,margin=[.05,.05,.08,.1])
        self.assertIn("STEP_REVIEW",self.examine(q,4)["avoid"])
        self.assertEqual(self.examine(dict(q,margin=[.05,None,.08,.1]),4)["unknown"],["STEP_REVIEW"])
        # A wide patch on a thinner line needs a reason, never automatic removal.
        b=dict(q,widths=[.089,.121,.121,.089])
        self.assertIn("STEP_REVIEW",self.examine(b,4)["avoid"])
        self.examine(dict(b,basis=["obstacle","series","series","obstacle"]),0)
        self.examine(dict(q,basis=["main","pair","pair","main"]),0)
        self.examine(dict(q,widths=[.121]*4),0)
        self.examine(dict(q,lengths=[.1,-.1,.2,.1]),2)
        self.examine(dict(q,basis=["unknown"]),2)
        self.examine(dict(q,margin=[None,.04]),2)
        self.examine(dict(q,basis=["main","bla","main","main"]),2)


class RevisionNine(unittest.TestCase):
    def test_preserved_tuning_replay(self):
        code,out=run("replay","--net","RAM_CKE")
        self.assertEqual(code,3)
        self.assertEqual(out["revision"],9)
        self.assertFalse(out["production"])
        self.assertEqual(out["manual"]["networks"],134)
        self.assertEqual(out["manual"]["total"],2071)
        self.assertEqual(out["manual"]["splits"],13)
        self.assertEqual(out["manual"]["additional"],14)
        w=out["study"]
        self.assertEqual([w[k]for k in ("target","sections","bends","folds","narrower_gaps")],[143,894,2222,145,124])
        self.assertEqual(w["modes"],{"equal":52,"raised":72,"unchanged":17,"above":2})
        self.assertEqual(w["checks"]["counts"]["TUNING_PATH"],{"kept":3133,"rejected":0})
        self.assertIn("FOLD_COUPLING",w["checks"]["avoid"])
        self.assertIn("SHARED_CLEARANCE",w["checks"]["avoid"])
        self.assertEqual([out["revision_runs"],out["revision_trials"]],[340,100])
        row=out["focus"]["width_review"]
        self.assertEqual(row["modes"],[.121,.089,.121])
        self.assertEqual(len(row["folds"]),9)
        self.assertEqual(row["lengths"][1],row["lengths"][2])
        self.assertAlmostEqual(row["lengths"][2],18.94410376)
        chain=next(x for x in row["sections"] if x["id"]==380)
        self.assertEqual(chain["bends"],37)
        self.assertEqual(chain.get("centre_revision"),8)
        self.assertEqual(chain["centre_near"][0],"t1475")
        self.assertEqual(chain["track_map"]["t1475"],[1484])
        self.assertEqual(row["folds"][0]["parent_revision"],8)
        self.assertEqual(row["folds"][0]["ninth_ids"],[[1218],[1227]])
        self.assertAlmostEqual(chain["length"],18.39726832)
        self.assertAlmostEqual(chain["chord"],8.486744821)
        self.assertIn("v212",row["review"])
        self.assertEqual(out["drc"]["geometry"]["pairs"],699)
        self.assertEqual(out["drc"]["geometry"]["changed"],0)
        self.assertEqual(w["cut_groups"],3609)

    def test_fold_count_without_points(self):
        q=dict(kind="turn_context",path=1.1,chord=.3,bends=2,folds=1,blockers=[],length=1.1,
               peers=[],limit=None,claim="geometry")
        self.assertEqual(run("lessons","--check",data=q)[0],0)
        self.assertEqual(run("lessons","--check",data=dict(q,folds=9))[0],2)
        self.assertEqual(run("lessons","--check",data=dict(q,chord=1.1))[0],2)

    def test_tuning_does_not_prove_delay(self):
        d=dict(kind="turn_context",path=18.397268320,chord=8.486744821,bends=37,folds=9,
               blockers=["copper","hole"],length=18.944103762,peers=[17.664105149,17.664104591],
               limit=2.54,claim="geometry")
        c,a=run("lessons","--check",data=d)
        self.assertEqual(c,0)
        q=a["measurement"]
        self.assertAlmostEqual(q["excess"],9.910523499)
        self.assertTrue(q["within"])
        self.assertFalse(q["chord_within"])
        self.assertIn("obstacle",q["indications"])
        self.assertIn("length_budget",q["indications"])
        self.assertFalse(q["delay_verified"])
        self.assertFalse(q["author_verified"])
        for s in ("proved_intent","verified_delay","straighten"):
            c,b=run("lessons","--check",data=dict(d,claim=s))
            self.assertEqual(c,3)
            self.assertIn("TURN_EVIDENCE",b["avoid"])
        c,b=run("lessons","--check",data=dict(d,peers=[],limit=None,blockers=[]))
        self.assertEqual(c,0)
        self.assertIsNone(b["measurement"]["within"])
        self.assertNotIn("length_budget",b["measurement"]["indications"])
        for r in (dict(path=5.),dict(length=1.),dict(limit=None),dict(folds=-1),dict(bends=0)):
            self.assertEqual(run("lessons","--check",data=dict(d,**r))[0],2)

    def test_via_mouth_blocks_new_contacts_even_with_one_net(self):
        p=dict(kind="mouth",expected=3609,checked=3609,added=0,lost=0,partitions=0)
        code,r=run("lessons","--check",data=p)
        self.assertEqual(code,0)
        self.assertIn("VIA_MOUTH",r["keep"])
        for d in (dict(added=74,partitions=23),dict(added=1),dict(lost=1),dict(partitions=1)):
            code,r=run("lessons","--check",data=dict(p,**d))
            self.assertEqual(code,3)
            self.assertIn("VIA_MOUTH",r["avoid"])
        self.assertEqual(run("lessons","--check",data=dict(p,checked=3608))[0],4)
        self.assertEqual(run("lessons","--check",data=dict(p,checked=3610))[0],2)

    def test_split_leg_is_one_arm(self):
        # Three arms with cuts inside all three. Units mm and integer nm.
        path=[[0,0],[0,150000],[0,400000],[150000,400000],[300000,400000],
              [300000,300000],[300000,0]]
        arg=dict(kind="turn_context",path=1.1,chord=.3,bends=2,folds=1,
                 blockers=[],length=1.1,peers=[],limit=None,claim="geometry",points_nm=path)
        code,r=run("lessons","--check",data=arg)
        self.assertEqual(code,0)
        self.assertEqual(r["measurement"]["arms"],[[0,1,4,5]])
        for invalid in (dict(bends=1),dict(folds=0),dict(points_nm=path+[path[-1]]),
                        dict(chord=.28),dict(path=1.092)):
            self.assertEqual(run("lessons","--check",data=dict(arg,**invalid))[0],2)

    def test_latest_board_scope(self):
        code,r=run("drc")
        self.assertEqual(code,3)
        self.assertEqual(r["revision"],9)
        self.assertFalse(r["production"])
        self.assertEqual(r["board"],"c08cfb4d466b8c3e5c60104332107b90e1048dfb36f058c4eb83eaae53f42068")
        self.assertEqual(r["archive"],"3bf4bf43b670916572615d7306bc8a5fc4ee27687d821c5beb0e8516694e60f2")
        self.assertEqual(r["physical"]["tracks"],3147)
        self.assertEqual(r["physical"]["drills"],512)
        self.assertEqual(r["geometry"]["pairs"],r["geometry"]["exactPairs"])
        for key,errors in (("strict",500),("refill",504),("downloaded",498),("previous",502)):
            self.assertEqual(r[key],dict(errors=errors,warnings=3,unconnected=0))
        self.assertEqual(r["original"],dict(errors=507,warnings=8,unconnected=0))
        self.assertEqual(r["track_shortfalls"],192)

    def test_fixed_length_is_not_reference_coverage(self):
        code,d=run("replay","--net","RAM_D3")
        self.assertEqual(code,3)
        self.assertEqual(d["revision"],9)
        self.assertTrue(d["focus"]["memory"]["watch"])
        self.assertEqual(d["focus"]["memory"]["physical"]["ball"],"F8")
        row=d["focus"]["width_review"]
        self.assertGreater(row["reference_projection"][2],0)
        self.assertEqual(row["reference_projection"][3],0)
        self.assertFalse(row["impedance_verified"])
        self.assertIn("REFERENCE_PROJECTION",d["study"]["checks"]["avoid"])
        self.assertEqual(row["reference_check"]["status"],"REVIEW")
        self.assertFalse(row["reference_check"]["return_verified"])
        self.assertNotIn("outside",d["focus"]["memory"])
        self.assertIn("eighth_outside",d["focus"]["memory"])
        self.assertEqual(d["study"]["reviewed_steps"],66)

    def test_split_differential_identifiers(self):
        code,d=run("replay","--net","RAM_CK+")
        self.assertEqual(code,3)
        row=d["focus"]["width_review"]
        p=row["paired"]
        self.assertEqual(p["longest"][-2:],[2328,2351])
        self.assertAlmostEqual(p["longest"][0],4.20021428,places=8)
        self.assertAlmostEqual(p["continuous"][0],6.208397539,places=8)
        self.assertEqual(p["continuous"][3:],[[2327,2328],[2350,2351]])
        self.assertEqual(p["eighth_ids"],[[2318],[2340]])
        self.assertFalse(row["impedance_verified"])

    def test_local_meander_not_whole_section_or_sum_of_arms(self):
        rc,r=run("replay","--net","RAM_CKE")
        self.assertEqual(rc,3)
        local=r["focus"]["width_review"].get("meander")
        self.assertIsInstance(local,dict)
        self.assertEqual(set(local),{"O","F","S"})
        old=local["O"]
        self.assertEqual((old["peaks"],old["pitch"],old["span"]),(5,.6,3.))
        self.assertAlmostEqual(old["extra"],2.633551191,places=8)
        self.assertAlmostEqual(max(map(abs,old["flat_delta"])),4.54303498,places=7)
        for key in ("F","S"):
            bank=local[key]
            self.assertEqual((bank["peaks"],bank["pitch"],bank["span"]),(4,1.,3.54))
            self.assertAlmostEqual(bank["extra"],6.313896886,places=8)
            self.assertAlmostEqual(max(map(abs,bank["flat_delta"])),5.033898273,places=7)
            self.assertEqual(bank["entry_nm"],[166260000,105205000])
            self.assertFalse(bank["verified_delay"])
            self.assertTrue(bank["in_range"])
            self.assertFalse(bank["flat_in_range"])
            self.assertLess(bank["extra"],9.91)
        self.assertEqual(local["F"]["length"],local["S"]["length"])
        self.assertEqual(local["S"]["peers"],["RAM_CK+","RAM_CK-"])

    def test_d3_bank_compares_physical_strobe_only(self):
        rc,r=run("replay","--net","RAM_D3")
        self.assertEqual(rc,3)
        local=r["focus"]["width_review"].get("meander")
        self.assertIsInstance(local,dict)
        self.assertEqual(set(local),{"O"})
        original=local["O"]
        self.assertEqual(original["peers"],["RAM_UDQS+","RAM_UDQS-"])
        self.assertEqual((original["peaks"],original["pitch"],original["span"]),(6,.484,2.904))
        self.assertAlmostEqual(original["extra"],4.862464408,places=8)
        self.assertAlmostEqual(max(map(abs,original["delta"])),.045158474,places=8)
        self.assertAlmostEqual(max(map(abs,original["flat_delta"])),4.907622882,places=8)
        self.assertEqual(original["heights"],[.651536,.401536,.401536,.501536,.551536,.551536])
        self.assertFalse(original["flat_in_range"])
        self.assertFalse(original["verified_delay"])
