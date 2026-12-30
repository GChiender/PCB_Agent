"""Read-only replay of the isolated OrangeCrab reference exercises."""
from collections import Counter, defaultdict
from hashlib import sha256
from math import dist, fsum
from typing import Annotated, TypedDict
import operator
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from .audit import require
from .center import block, canonical
from .current import sealed
from .defects import PROJECT
from .experience import evaluate_check, apply
from .package_check import BALLS, target
from .sweep import EVIDENCE as REFERENCE
from .width_checks import opposed

PIN="322866825e5cf299777065e67ad136ceddb49de902fafe2e77e7f6caaa75fd02"
PAIRS="a8b98f6eb0b14b5a373e525e6e36db6df06a8d4c0ef33fe279c9039e08cd8511"
ORIGINAL="f29c6a8f0b10f793b01845f205b22e7b684c135563b4eee20637b401fea8c9b1"


class LessonState(TypedDict,total=False):
    study:dict
    neighbors:dict
    objects:dict
    reference:dict
    request:str|None
    path:Annotated[list,operator.add]
    focus:dict
    screen:dict
    traces:dict
    verdict:dict


def check_sources(s):
    a,b=s["study"],s["reference"]
    require(a["source"]==b["original"]["board"]==ORIGINAL and a["project"]==PROJECT and
            a["production"] is False and a["training_only"] is True,"wrong study boundary")
    require(len(a["rounds"])==3 and len(set(x["pcb"]for x in a["rounds"]))==3,"copies")
    require(a["baseline"]["pcb"]==ORIGINAL and a["baseline"]["pro"]==PROJECT and
            a["baseline"]["code"]==5 and a["baseline"]["dru"] is None,"reference DRC")
    origins=[ORIGINAL]
    for index,r in enumerate(a["rounds"],1):
        require(r["verified"] is True and r["production"] is False and r["decision"]=="BLOCK" and
                r["round"]==index and r["source"]==ORIGINAL and r["pcb"] not in origins and
                r["pro"]==PROJECT and r["version"]=="9.0.9" and
                (r["nets"],r["routed"],r["strokes"],r["pads"],r["holes"],r["vias"],r["unconnected"])==
                (170,153,7280,1097,512,441,0) and r["pairs"]==sum(a["holes"].values()) and
                r["signature"]==a["locks"]["shape"] and r["shell"]==a["locks"]["clear"],"study proof")
        steps=r["trace"]
        require([x["step"] for x in steps]==["pin_sources","read_blank",
                  ("absolute_by_function","reverse_to_land","by_pitch_and_slope")[index-1],
                  "compare_170_nets","isolated_copy","kicad_readback","strict_drc","all_drills",
                  "study_only"] and steps[1]["tracks"]==0 and steps[1]["board"]==r["shell"] and
                  steps[3]["match"]==170 and steps[4]["board"]==r["pcb"] and
                  steps[5]["lost"]==steps[5]["added"]==0 and steps[-1]["release"] is False and
                  steps[-2]["markers_checked"]==sum(r["drc"].values())==sum(r["types"].values()),
                  "incomplete study trace")
        origins.append(r["pcb"])
    return dict(path=["pin_sources","read_blank"])


def key(row):
    n,l,w,x,y,u,v=row
    return [n,l,w,*sorted([[x,y],[u,v]])]


def checksum(rows):
    return sha256(canonical(sorted(key(r)for r in rows))).hexdigest()


def decode(s):
    a,b=s["study"],s["reference"]
    wires=b["scene"]["tracks"]["O"]
    require(len(wires)==7280 and checksum(wires)==a["locks"]["shape"],"wire identity")
    covered=[]
    by_net=defaultdict(list)
    for t in wires:
        by_net[t[0]].append(t)
    require([n["net"]for n in a["nets"]]==list(range(1,171)) and
            len(a["units"])==len(a["locks"]["modules"])==18,"missing net or module")
    focus=None
    spans=[]
    for n in a["nets"]:
        k=n["net"]
        name=b["original"]["nets"][str(k)]["name"]
        require(n["exact"] is True and n["actual"]==n["expected"]==len(by_net[k]) and
                checksum(by_net[k])==n["digest"] and n["name"]==name and
                k in a["locks"]["modules"][n["section"]][1],"different net "+name)
        for j in n["runs"]:
            row=a["runs"][j]
            require(row["net"]==k,"span not assigned")
            spans.append(j)
        if name==s["request"]:
            focus=dict(n,u4=a["memory"].get(name),operations=[a["runs"][j]for j in n["runs"]],
                       module=a["units"][n["section"]])
    require(s["request"] is None or focus is not None,"unknown net name")
    require(sorted(spans)==list(range(1049)) and len(a["runs"])==1049,"unread chains")
    for span in a["runs"]:
        pts=[]
        for i in span["steps"]:
            covered.append(abs(i))
            n,l,w,x,y,u,v=wires[abs(i)-1]
            p,q=([x,y],[u,v]) if i>0 else ([u,v],[x,y])
            require((n,l,w)==(span["net"],span["layer"],span["width"]) and
                    (not pts or pts[-1]==p),"broken copper chain")
            if not pts:pts.append(p)
            pts.append(q)
        bends,arms=opposed(pts)
        length=fsum(dist(p,q)for p,q in zip(pts,pts[1:]))/1e6
        require((bends,len(arms))==(span["bends"],span["arms"]) and
                abs(length-span["base"]["length"])<2e-9,"chain measures")
        chord=span["chord"]
        require(bool(chord)==bool(bends),"missing chord check")
        if chord:
            require(abs(dist(pts[0],pts[-1])/1e6-chord["length"])<2e-9,"chord length")
        worse=bool(chord) and any(chord[k][0]<min(0,span["base"][k][0]) for k in ("copper","pour","hole","edge"))
        require(worse==span["worse"],"different chord assessment")
    for i,expected in ((463,.088237155),(145,.088901)):
        window=next(r for r in a["runs"] if i in map(abs,r["steps"]))
        require(window["base"]["copper"][1:3]==[expected,.0889],"round land")
    require(sorted(covered)==list(range(1,7281)) and sum(x["by_hand"]for x in a["nets"])==406,
            "coverage")
    return dict(path=["decode","reverse","recalculate"],focus=focus or {})


def compare_objects(s):
    from .object_delta import measure

    records=s["neighbors"]
    runs=s["study"]["runs"]
    keys=("copper","pour","hole","edge")
    checks=[]
    operations={}
    totals=Counter()
    hidden=[]
    unchanged_short=0
    small=0
    require(set(records["detail"])=={str(i) for i,r in enumerate(runs) if r["chord"]},"missing comparison")
    for key,d in records["detail"].items():
        index=int(key)
        row=runs[index]
        require(set(d["tested"])==set(keys) and all(isinstance(c,int) and c>=0 for c in d["tested"].values()),"unverified search")
        pairs=[dict(kind=k,object=obj,net=n,limit=limit,original=x,trial=y)
               for k,obj,n,limit,x,y in d["pairs"]]
        values,info=measure(dict(kind="object_delta",pairs=pairs))
        for k in keys:
            relevant=[z for z in d["pairs"] if z[0]==k]
            require(d["tested"][k]>=len(relevant),"more pairs than measured")
            for pos,which in [(4,"base"),(5,"chord")]:
                gap=min([0.]+[round(z[pos]-z[3],9)for z in relevant])
                require(gap==min(0,row[which][k][0]),"different worst object")
        require(info["worst_decreased"]==row["worse"],"different minimum assessment")
        if pairs:
            checks.append(("object_delta",values))
        changed=bool(info["new"] or info["deeper"])
        if changed and not row["worse"]:
            hidden.append(index)
        if not row["worse"] and row["chord"]["hole"][0]<0:
            unchanged_short+=1
        small+=sum(0<min(x,limit)-y<1e-6 for _,_,_,limit,x,y in d["pairs"])
        totals.update(dict(compared=sum(d["tested"].values()),spans=1,total=len(pairs),
                      worse=row["worse"],changed=changed,new=bool(info["new"]),deeper=bool(info["deeper"]),
                      new_pairs=len(info["new"]),deeper_pairs=len(info["deeper"]),
                      residual=bool(info["residual"]),missed=changed and not row["worse"]))
        if s["focus"].get("net")==row["net"]:
            operations[index]=dict(row,comparison=dict(info,values=pairs,tested=d["tested"]))
    require(dict(totals)==records["summary"] and totals["spans"]==731,"per-object audit")
    cases=apply(checks)
    require(cases["decision"]=="BLOCK" and "NEW_OBJECT" in cases["avoid"],"missing object check")
    summary=dict(totals,missed_by_minimum=len(hidden),extra_run_indices=sorted(hidden),
                 still_short_by_hole=unchanged_short,sub_nm_increases=small,cases=cases)
    focus=s["focus"]
    if focus:
        focus=dict(focus,operations=[operations.get(i,runs[i]) for i in focus["runs"]])
    return dict(path=["compare_objects"],objects=summary,focus=focus)


def package(s):
    a=s["study"]
    actual=a["u4"]
    require(set(actual)==set(BALLS) and len(a["memory"])==50,"incomplete x16 review")
    issues={}
    for pos,x in actual.items():
        require(x["role"]==BALLS[pos],"package pin")
        if x["role"] in ("VSS","VSSQ"):
            v=evaluate_check(dict(kind="x16_return",ball=pos,assigned=x["net"],contacts=x["contact"]))
            require(v["decision"]==x["check"],"return check")
            if v["decision"]!="PASS":issues[pos]=x
    for name,x in a["memory"].items():
        if x["estimate"] in ("nc","async"):continue
        if len(x["lanes"])==2:
            pin=BALLS[x["ball"]]
            inputs=dict(kind="x16_lane",net=name,ball=x["ball"],reference=list(target(pin)[1]),
                        length=x["length"],partners=[a["memory"][p]["length"]for p in x["lanes"]])
            v=evaluate_check(inputs)
            require(v["decision"]==x["estimate"] and v["measurement"]["reference"]==x["lanes"] and
                    v["measurement"]["measured_delta"]==x["pairs"],"different physical lane "+name)
        else:
            diff=abs(x["length"]-a["memory"][x["lanes"][0]]["length"])
            require(x["estimate"]==("BLOCK" if diff>0.254 else "PASS"),"clock pair")
    return dict(screen=issues,path=["check_package","check_endpoints"])


def experiment(s):
    a=s["study"]
    results={}
    for name,z in a["examples"].items():
        # The unmodified study window must be a subset of the original copper.
        orig=s["reference"]["scene"]["tracks"]["O"]
        original={tuple(sorted(((x,y),(u,v)))) for n,l,w,x,y,u,v in orig
                  if (n,l,w)==(z["net"],z["layer"],z["width"])}
        ref=z["trials"][0]["points"]
        require(z["trials"][0]["kind"]=="as_drawn" and len(ref)==len(z["heights"])*30+1 and
                all(tuple(sorted((tuple(p),tuple(q))))in original for p,q in zip(ref,ref[1:])),
                "unverified original fold")
        x=a["memory"][name]
        trials={}
        for row in z["trials"]:
            points=row["points"]
            geom=evaluate_check(dict(kind="fold_window",layer=z["layer"],width_nm=z["width"],
                       net=name,neighbors=z["near"],minimum_nm=z["minimum"],points_nm=points))
            m=geom["measurement"]
            main=x["length"]+m["length_nm"]/1e6-z["trials"][0]["length"]
            lane=evaluate_check(dict(kind="x16_lane",ball=x["ball"],net=name,
                           reference=list(target(BALLS[x["ball"]])[1]),length=main,
                           partners=[a["memory"][p]["length"]for p in x["lanes"]]))
            require(geom["decision"]==row["spacing"] and lane["decision"]==row["check"] and
                    abs(m["gap_nm"]/1e6-row["trace_gap"])<2e-9 and
                    abs(lane["measurement"]["maximum"]-row["worst"])<2e-9,"experiment changed")
            trials[row["kind"]]=dict(fidelity="PASS" if points==z["trials"][0]["points"] else "BLOCK",
                                    spacing=geom["decision"],length=lane["decision"],
                               nearest=m["nearest"],gap_mm=row["trace_gap"],mismatch_mm=row["worst"])
        results[name]=trials
    return dict(traces=results,path=["test_fold_alternatives"])


def archive(s):
    return dict(path=["retain"])


def done(s):
    a=s["study"]
    runs=a["runs"]
    return dict(verdict=dict(mode="reference_practice",engine="langgraph",production=False,blind=False,
         decision="BLOCK" if s["screen"] or a["baseline"]["rows"] else "REVIEW",
         nets=len(a["nets"]),routed=sum(bool(r["actual"]) for r in a["nets"]),
         chains=len(runs),objects=s["objects"],bent=sum(bool(r["bends"])for r in runs),
         would_worsen=sum(r["worse"] for r in runs),rounds=a["rounds"],ground=s["screen"],
         trials=s["traces"],focus=s["focus"],timing_verified=False))


def replay(page,net=None):
    sealed(page)
    data=page.read_bytes().replace(b"\r\n",b"\n")
    init=dict(study=block(data,"ocPractice",PIN),reference=block(data,"v8Data",REFERENCE),
              neighbors=block(data,"ocNeighbors",PAIRS),path=[],request=net)
    g=StateGraph(LessonState)
    previous=START
    for node in (check_sources,decode,compare_objects,package,experiment,archive):
        g.add_node(node.__name__,node)
        g.add_edge(previous,node.__name__)
        previous=node.__name__
    g.add_conditional_edges(previous,lambda s:"block" if s["screen"] or s["study"]["baseline"]["rows"] else "review",
                            {"block":"block","review":"review"})
    for state in ("block","review"):
        g.add_node(state,done)
        g.add_edge(state,END)
    with tracing_context(enabled=False,parent=False):
        out=g.compile().invoke(init)
    return dict(out["verdict"],path=out["path"]+[out["verdict"]["decision"].lower()])
