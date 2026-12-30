"""Replay the sealed ninth revision. No routing, width selection, or board writes."""
from collections import Counter, defaultdict
from math import dist, fsum

from . import POLICY_SHA256
from .audit import require
from .center import block, strict_counts
from .defects import PROJECT
from .experience import apply, branch, star
from .sections import profile
from .strict import verify_side
from .sweep import CURRENT as PREVIOUS, EVIDENCE as BASE, latest as eighth
from .width_checks import (REFERENCES, corridor, cross_section, fold, mouth, neck,
                           opposed, pathlock, plane, steps, turn_context)

EVIDENCE="5b3decf2c7f2830322e76b779c95506e2deba68b660b884797e80ac6d0c937ba"
PATHS="ef28de254b2a11e3e29c2b5f92ee0862f4cccef14e39aef363e5bc04931e165d"
CURRENT="c08cfb4d466b8c3e5c60104332107b90e1048dfb36f058c4eb83eaae53f42068"
ARCHIVE="3bf4bf43b670916572615d7306bc8a5fc4ee27687d821c5beb0e8516694e60f2"
MANUAL="c4a253d607380c7c35c1019c43a709e669b4315c50974d990558929ac32dd6a1"
ARM_PIN="120188dc389a37511886273d213e78718d5947e81d92a012c0f12682450bf57c"


def check_pins(d,old):
    r=d["reports"]
    require(r["S"]["board"]==r["Z"]["board"]==r["D"]["board"]==CURRENT==
            d["items"]["Check.kicad_pcb"]==d["controls"]["saved"] and
            len(d["items"])==37 and d["items"]["Check.kicad_pro"]==PROJECT and
            d["archive"]==ARCHIVE and d["controls"]["ordered"]==ARM_PIN and
            d["controls"]["ledger"]==MANUAL and d["controls"]["portguard"]==PATHS and
            r["F"]["board"]==d["controls"]["prior"]==PREVIOUS and r["F"]==old["reports"]["S"] and
            r["O"]==old["reports"]["O"],"unbound width study")
    for tag,rep in r.items():
        marks=d["markers"][tag] if tag in ("S","Z","D") else old["markers"]["S" if tag=="F" else "O"]
        require(Counter(t[0] for t in marks)==rep["types"] and rep["project"]==PROJECT and
                Counter(t[1] for t in marks)=={"error":rep["errors"],"warning":rep["warnings"]} and
                not rep["unc"],"DRC mismatch")
    g=d["gaps"]
    require(len(g["records"])==g["pairs"]==g["exactPairs"]==699 and
            g["rings"]==196 and not(g["introduced"] or g["changed"] or g["removed"]) and
            g["sides"]["F"]==old["gaps"]["sides"]["S"],"drill pair drift")


def track_review(d,base,checks):
    """Map and measure every child, even the unchanged part of a neck."""
    before=base["scene"]["tracks"]["P"]
    by_id=defaultdict(list)
    changed=set()
    narrow=0
    require(len(before)==3133 and len(d["tracks"])==3147,"track population")
    for j,r in enumerate(d["tracks"],1):
        k,n,layer,w=r[:4]
        require(1<=k<=len(before) and [n,layer]==before[k-1][:2],"track identity")
        by_id[k].append(j)
        item,_=corridor(dict(kind="corridor",gap=r[9],required=r[12],before=[w/1e6],after=[w/1e6]))
        checks.append(("corridor",item))
        if w>before[k-1][2]:
            changed.add(str(n))
            require(not item["shortfall"] and r[9]>r[12],"exhausted width-change clearance")
        narrow+=item["shortfall"]
    require(set(by_id)==set(range(1,len(before)+1)) and not d["newViolations"],"missing parent")
    changed_tracks=set()
    for i,t in enumerate(before,1):
        n,layer,w=t[:3]
        children=[d["tracks"][j-1] for j in by_id[i]]
        pts=[children[0][4:6]]+[q[6:8]for q in children]
        require(all(q[4:6]==p for p,q in zip(pts[:-1],children,strict=True)),"disconnected split")
        manual=d["widths"].get(str(i))
        flags,proof=pathlock(dict(kind="pathlock",path=[t[3:5],t[5:7]],after=pts,old=[w],
                                  widths=[r[3] for r in children],declared=manual or [w],
                                  method="manual" if manual else "unchanged",target=str(n) in d["review"]))
        require(not any(flags.values()) and abs(proof["observed_nm"]-proof["original_nm"])<.0001,
                "changed path or width instruction")
        checks.append(("pathlock",flags))
        if manual:
            require(max(manual)>w and all(a!=b for a,b in zip(manual,manual[1:])),"empty edit")
            changed_tracks.add(str(i))
    require(changed_tracks==set(d["widths"]) and
            {str(i)for i,r in by_id.items() if len(r)>1}==set(d["labels"]),"unapplied instructions")
    for a,b,_,remaining,prior,i,j,w,u in d["shared"]:
        require(i in by_id[a] and j in by_id[b] and d["tracks"][i-1][3]==round(w*1e6) and
                d["tracks"][j-1][3]==round(u*1e6),"incorrect coupled edits")
        orig=[before[z-1]for z in [a,b]]
        rule=max(base["now"]["nets"][str(t[0])]["rule"][2] for t in orig)
        s,m=corridor(dict(kind="corridor",gap=round(prior+rule,9),required=rule,
                          before=[t[2]/1e6 for t in orig],after=[w,u]))
        require(not s["shortfall"] and remaining>0 and round(m["margin"],9)==remaining,"shared gap did not close")
        checks.append(("corridor",s))
    return by_id,changed,narrow


def ordered(span,d,by_id,base):
    """Recover physical traversal order. UUID order is not a path."""
    ids=span["now"]
    orig=base["scene"]["tracks"]["P"]
    indexes=[]
    points=[]
    for i,k in enumerate(ids):
        r=orig[k-1]
        a,b=r[3:5],r[5:7]
        if i:
            reverse=b==points[-1]
        elif len(ids)>1:
            following=orig[ids[1]-1]
            reverse=a in (following[3:5],following[5:7])
        else:
            p=[round(x*1e6) for x in span["ends"][0]]
            reverse=dist(p,b)<dist(p,a)
        for j in (reversed(by_id[k]) if reverse else by_id[k]):
            x=d["tracks"][j-1]
            u,v=(x[6:8],x[4:6])if reverse else (x[4:6],x[6:8])
            if not points:
                points.append(u)
            require(points[-1]==u,"discontinuous section")
            points.append(v)
            indexes.append(j)
    return indexes,points


def series(span,d,ids,points,base,checks):
    rows=[d["tracks"][i-1] for i in ids]
    w=[x[3]/1e6 for x in rows]
    lengths=[dist(a,b)/1e6 for a,b in zip(points,points[1:])]
    k=str(span["net"])
    net=base["now"]["nets"][k]
    hi=max(w)
    pair=net["role"]=="differential"
    reasons=[]
    basis=[]
    margins=[]
    for i,x,v in zip(ids,rows,w,strict=True):
        fixed=d["limits"].get(str(i))
        gap=round(fixed[0]-fixed[3],9) if fixed else None
        margins.append(gap)
        tag="unknown"
        if pair:
            tag="coupling"
        elif v==hi:
            tag="main"
        elif gap is not None and gap<=round((hi-v)/2,9):
            tag="obstacle"
        elif str(x[0])in d["labels"]:
            tag="transition"
        reasons.append(tag)
        basis.append("pair" if pair else "series" if net["role"] in ("supply","ground")
                     else "obstacle" if tag=="obstacle" else "unknown")
    m,a=neck(dict(kind="neck",widths=w,lengths=lengths,reasons=reasons))
    checks.append(("neck",m))
    s,b=steps(dict(kind="steps",widths=w,lengths=lengths,margin=margins,basis=basis))
    checks.append(("steps",s))
    prior=[base["scene"]["tracks"]["P"][i-1][2] for i in span["now"]]
    return dict(lengths=[round(x,9) for x in lengths],widths=w,old_steps=sum(x!=y for x,y in zip(prior,prior[1:])),
                changes=b["changes"],returns=b["returns"],neck=a["neck_length"],squares=a["squares"],
                unresolved=m["unexplained"])


def check_span(s,actual,d,base,by_id,checks):
    ids,points=ordered(s,d,by_id,base)
    length=round(fsum(dist(a,b)for a,b in zip(points,points[1:]))/1e6,9)
    chord=round(dist(points[0],points[-1])/1e6,9)
    count,arms=opposed(points)
    require(abs(length-s["length"])<1e-6 and count==s["bend"] and len(arms)==len(actual),
            "fold or section length changed")
    for (a,b,u,v),r in zip(arms,actual,strict=True):
        left={d["tracks"][i-1][0] for i in ids[a:b+1]}
        right={d["tracks"][i-1][0] for i in ids[u:v+1]}
        require(r["a"] in left and r["b"] in right,"opposite arm identity")
    memory=base["now"]["memory"]["nets"]
    record=base["now"]["nets"][str(s["net"])]
    lane=memory.get(record["name"])
    # Whole-net drawn lengths include clock tails. Never add a termination
    # spur into the chip-to-chip length used by a strobe comparison.
    active=lane and s["id"] in lane["sections"] and len(lane["physical"]["inactive"])<2
    phys=lane["physical"] if active else {}
    peers=[memory[p]["length"]for p in phys.get("compare",[])]
    path=max(lane["length"],length) if active else length
    require(not active or path-lane["length"]<1e-6,"missing path component")
    centered=round(s["chord"],9)
    blockers=[{"zone":"pour"}.get(z,z)for z in s["hits"] if z in ("zone","edge","hole","copper")]
    # 'hits' uses the pad-centre chord, which can differ from the actual
    # endpoint chord. Always retain its own length and witnesses.
    m,info=turn_context(dict(kind="turn_context",path=length,chord=chord,bends=count,folds=len(arms),
                             blockers=blockers if s["end"]==0 else [],length=path,peers=peers,
                             limit=phys.get("limit") if peers else None,claim="geometry",points_nm=points))
    checks.append(("turn_context",m))
    return dict(id=s["id"],bends=count,layer=s["layer"],length=length,chord=chord,
                ends=s["labels"],centre_chord=centered,centre_hits=blockers,centre_near=s["closest"],
                centre_revision=8,track_map={p:by_id[int(p[1:])] for p in s["closest"]
                                             if p and p.startswith("t") and p[1:].isdigit()},
                indexes=ids,index_revision=9,intent=info,series=series(s,d,ids,points,base,checks))

def projection_review(d,flags):
    """Compare measurements with the actual saved children, never an earlier fill."""
    refs=d["references"]["new"]
    covered=dict(refs["projected"])
    expected={i for i,t in enumerate(d["tracks"],1) if t[2] in REFERENCES}
    require(set(covered)==expected and len(expected)==len(refs["projected"]),"projection identities")
    totals=defaultdict(lambda:[[],[],[],[]])
    gaps=defaultdict(list)
    unknown=defaultdict(list)
    for i,t in enumerate(d["tracks"],1):
        n=str(t[1])
        if i not in covered:
            unknown[n].append(i)
            continue
        length=dist(t[4:6],t[6:8])/1e6
        run=round(length,9)
        measured=covered[i]
        metric,proof=plane(dict(kind="plane",length=run,covered=measured))
        flags.append(("plane",metric))
        require(measured is not None,"missing sealed projection")
        if metric["missing"]:
            gaps[n].append([i,proof["uncovered"]])
        for j,value in enumerate([length,measured,length if t[3]==121000 else 0,measured if t[3]==121000 else 0]):
            totals[n][j].append(value)
    out={}
    for n,values in refs["planes"].items():
        # Every component is stored rounded to 1e-9 mm, once per segment
        # and once on the independently measured total.
        require(all(abs(fsum(v)-x)<=(len(v)+1)*.50001e-9 for v,x in
                    zip(totals[n],values,strict=True)),"projection sum")
        status="REVIEW" if gaps[n] or unknown[n] else "MEASURED" if totals[n][0] else "NO_TRACK"
        out[n]=dict(status=status,revision=9,return_verified=False,
                    uncovered=round(values[0]-values[1],9),gaps=gaps[n],other_layers=unknown[n])
    return out


def reference_review(d,base,checks):
    # The drawing supplies nominal cross sections only. A layer number does
    # not establish continuous return copper, and a match is never a test.
    refs=d["references"]["new"]
    pairs={}
    for item in refs["pairs"]:
        nominal=90 if max(item["nets"])>=117 else 100
        observed=[]
        for run,gap,layer,w,u,pitch,i,j in item["sections"]:
            a,b=[d["tracks"][t-1]for t in (i,j)]
            require([a[1],b[1]]==item["nets"] and a[2]==b[2]==layer and
                    (a[3],b[3])==(round(w*1e6),round(u*1e6)) and run>0 and
                    abs(gap-(pitch-(w+u)/2))<=1.1e-9,"pair section mismatch")
            m,e=cross_section(dict(kind="cross_section",ohms=nominal,layer=layer,widths=[w,u],
                                   gap=gap,references=REFERENCES.get(layer,[]),claim="nominal"))
            checks.append(("cross_section",m))
            observed.append(e["nominal_match"])
        ids=item["continuous"][3:]
        lineage=item["eighth_ids"]
        for n,v,orig in zip(item["nets"],ids,lineage,strict=True):
            require(v and all(d["tracks"][i-1][1:3]==[n,item["continuous"][1]] for i in v) and
                    v==[i for z in orig for i,row in enumerate(d["tracks"],1) if row[0]==z],
                    "wrong differential pair identifier")
        for key in item["nets"]:
            pairs[str(key)]=dict(sample=nominal,nearest=item["gap"],longest=item["longest"],
                                 continuous=item["continuous"],eighth_ids=lineage,index_revision=9,
                                 tested=len(observed),matches=sum(observed))
    for r in d["tracks"]:
        n=str(r[1])
        if n not in d["review"] or base["now"]["nets"][n]["role"] not in ("control","data"):
            continue
        m,_=cross_section(dict(kind="cross_section",ohms=50,layer=r[2],widths=[r[3]/1e6],
                               gap=None,references=REFERENCES.get(r[2],[]),claim="nominal"))
        checks.append(("cross_section",m))
    return pairs


def planar_lengths(tracks):
    # Sum distances in integer-coordinate space before converting to mm.
    legs=defaultdict(list)
    for t in tracks:
        legs[str(t[0])].append(dist(t[3:5],t[5:7]))
    return {n:round(fsum(values)/1e6,9)for n,values in legs.items()}


def meander_window(tracks, lane, memory, layer, window, flags):
    """Measure one marked, x-monotone bank from actual copper. No path generation."""
    lo,hi,y=window
    runs=[]
    for net,level,_,a,b,c,d in tracks:
        if (net,level)!=(lane["net"],layer) or min(a,c)<lo or max(a,c)>hi:
            continue
        if a>c or a==c==lo and b<d:
            a,b,c,d=c,d,a,b
        if a==c==lo:
            # The eighth/ninth entry lies partway along a vertical leg.
            require(d<y<=b,"meander entry missing")
            b=y
        runs.append((a+c,[a,b],[c,d]))
    runs.sort(key=lambda row:row[0])
    pts=[[lo,y]]
    for _,a,b in runs:
        # A vertical track may be stored in either direction in KiCad.
        if a[0]==b[0] and b==pts[-1]:
            a,b=b,a
        require(a==pts[-1] and a!=b,"discontinuous meander window")
        pts.append(b)
    require(pts[-1]==[hi,y],"meander exit missing")
    highs=[]
    i=1
    while i<len(pts)-1:
        j=i
        while j+1<len(pts) and pts[j+1][1]==pts[i][1]:
            j+=1
        if j+1<len(pts) and pts[i-1][1]>pts[i][1]<pts[j+1][1]:
            highs.append(((pts[i][0]+pts[j][0])//2,pts[i][1]))
        i=j+1
    periods={b[0]-a[0] for a,b in zip(highs,highs[1:])}
    require(len(periods)==1 and min(periods)>0,"unverified pitch")
    bends,arms=opposed(pts)
    length=round(fsum(dist(a,b) for a,b in zip(pts,pts[1:]))/1e6,9)
    span=(hi-lo)/1e6
    phy=lane["physical"]
    metric,detail=turn_context(dict(kind="turn_context",path=length,chord=span,
        length=lane["length"],limit=phy["limit"],points_nm=pts,blockers=[],claim="geometry",
        peers=[memory[n]["length"] for n in phy["compare"]],bends=bends,folds=len(arms)))
    flags.append(("turn_context",metric))
    require(all(abs(x-v)<1e-8 for x,v in zip(detail["delta"],phy["delta"],strict=True)),
            "different timing peers")
    return dict(entry_nm=pts[0],exit_nm=pts[-1],layer=layer,peaks=len(highs),
                pitch=min(periods)/1e6,heights=[(y-z[1])/1e6 for z in highs],
                length=length,span=span,extra=detail["excess"],peers=phy["compare"],
                delta=detail["delta"],flat_delta=detail["chord_delta"],limit=phy["limit"],
                in_range=detail["within"],flat_in_range=detail["chord_within"],
                verified_delay=detail["delay_verified"],author_verified=detail["author_verified"])


def marked_meanders(d,base,flags):
    """Hand-selected measurement windows in nm. The two designs use distinct routing."""
    source=base["scene"]["tracks"]
    old=base["original"]["memory"]["nets"]
    new=base["now"]["memory"]["nets"]
    cke=meander_window(source["O"],old["RAM_CKE"],old,1,(166227000,169227000,105825000),flags)
    d3=meander_window(source["O"],old["RAM_D3"],old,6,(167150000,170054000,106100001),flags)
    bounds=(166260000,169800000,105205000)
    prev=meander_window(source["P"],new["RAM_CKE"],new,1,bounds,flags)
    current=meander_window((t[1:8] for t in d["tracks"]),new["RAM_CKE"],new,1,bounds,flags)
    require(prev==current,"different local length budget")
    return {"54":{"O":cke,"F":prev,"S":current},"37":{"O":d3}}


def examine(d,base):
    check_pins(d,base)
    flags=[]
    idx,changed,narrow=track_review(d,base,flags)
    comparisons=reference_review(d,base,flags)
    backing=projection_review(d,flags)
    folds=defaultdict(list)
    per_net=defaultdict(list)
    smaller=0
    for r in d["folds"]:
        m,e=fold(dict(kind="fold",pitch=r["pitch"],before=r["widths"],
                      after=r["close_widths"],overlap=r["overlap"]))
        require(not m["bridge"] and abs(e["prior_gap"]-r["gap"])<1.1e-9 and
                abs(e["gap"]-r["after_gap"])<1.1e-9,"changed or touching arms")
        flags.append(("fold",m))
        smaller+=m["coupling"]
        folds[r["id"]].append(r)
        per_net[str(r["net"])].append(dict(r,parent_revision=8,ninth_ids=[idx[r["a"]],idx[r["b"]]]))
    spans=defaultdict(list)
    all_ids=[]
    for s in base["now"]["sections"]:
        row=check_span(s,folds.get(s["id"],[]),d,base,idx,flags)
        spans[str(s["net"])].append(row)
        all_ids.extend(row["indexes"])
    require(sorted(all_ids)==list(range(1,3148)),"incomplete or duplicate span mapping")
    cuts=d["cuts"]
    verdict,receipt=mouth(cuts["current"])
    require(receipt["complete"] and verdict["drift"]==0 and mouth(cuts["rejected"])[0]["drift"]==1
            and sum(cuts["byNet"].values())==cuts["current"]["checked"]==3609,"cut coverage")
    flags.append(("mouth",verdict))
    modes=Counter()
    drawn=[planar_lengths(base["scene"]["tracks"][k]) for k in ("O","P")]
    drawn.append(planar_lengths(r[1:8] for r in d["tracks"]))
    require(drawn[1]==drawn[2],"centreline totals disagree")
    result={}
    for n,v in d["profile"].items():
        prior=base["now"]["nets"][n]
        ref=base["original"]["nets"][n]
        require(v["name"]==prior["name"]==ref["name"] and
                abs(v["length"]-prior["length"])<1e-6 and v["tracks"]==sum(len(r["indexes"])for r in spans[n]),
                "net changed")
        orig=base["profiles"]["O"]["mode"][n]
        before=base["profiles"]["P"]["mode"][n]
        m,values=profile(dict(kind="profile",original=[[w,l]for w,_,l in ref["width"]],
                               observed=[[w,l]for w,_,l in v["width"]]))
        flags.append(("profile",m))
        after=values["current"]
        require(orig==values["reference"],"width comparison reference")
        target=orig is not None and before is not None and before<orig
        require(target==(n in d["review"]),"target mismatch")
        state="outside"
        if target:
            require(after is not None and after>=before and d["review"][n],"unresolved width status")
            state="equal" if orig==after else "above" if after>orig else "raised" if after>before else "unchanged"
            modes[state]+=1
        # Exact centreline identity is already established. Round aggregation
        # noise once, independently of splits in one representation.
        result[n]=dict(name=v["name"],modes=[orig,before,after],widths=v["width"],target=target,
                       changed=n in changed,status=state,review=d["review"].get(n),
                       lengths=[t.get(n,0.) for t in drawn],sections=spans[n],
                       folds=per_net[n],paired=comparisons.get(n),
                       reference_projection=d["references"]["new"]["planes"][n],
                       reference_check=backing[n],review_revision=8,impedance_verified=False,
                       drill_pairs=sum(int(int(n) in r[2])for r in d["gaps"]["records"]))
    for net,banks in marked_meanders(d,base,flags).items():
        result[net]["meander"]=banks
    rows=[r for seq in spans.values()for r in seq]
    # Retain both the mechanical prompt and the separate human finding.
    prompts={str(row["id"]) for row in rows if row["series"]["unresolved"] or
             any(r[-1]=="inspect" for r in row["series"]["returns"])}
    require(prompts==set(d["reasons"]) and all(d["reasons"].values()),"pending width explanation")
    for row in rows:
        row["review"]=d["reasons"].get(str(row["id"]))
    checks=apply(flags)
    require(checks["decision"]=="BLOCK" and checks["counts"]["TUNING_PATH"]=={"kept":3133,"rejected":0}
            and checks["counts"]["SHARED_CLEARANCE"]["rejected"]==narrow and
            checks["counts"]["VIA_MOUTH"]["kept"]==1,"width lessons")
    summary=dict(reviewed_steps=len(prompts),target=sum(modes.values()),modes=dict(modes),nets=len(result),
                 sections=len(rows),bends=sum(r["bends"]for r in rows),folds=len(d["folds"]),
                 narrower_gaps=smaller,reference_folds=len(d["references"]["O"]["arms"]),
                 cut_groups=cuts["current"]["checked"],shared=len(d["shared"]),min_margin=d["narrowest"],
                 steps=[sum(r["series"][k] for r in rows) for k in ("old_steps","changes")],
                 track_shortfalls=narrow,pour_watch=len(d["pourWatch"]),checks=checks)
    require((summary["target"],summary["nets"],summary["bends"],summary["sections"])==(143,170,2222,894),
            "incomplete study")
    manual=dict(total=len(d["widths"]),networks=len(changed),splits=len(d["labels"]),
                additional=len(d["tracks"])-len(idx),moved=0,width_only=True)
    return summary,manual,result


def latest(page,net=None):
    old=eighth(page,net)
    html=page.read_bytes()
    base=block(html,"v8Data",BASE)
    d=block(html,"v9Data",EVIDENCE)
    wires=block(html,"v9Nets",PATHS)
    require(wires["decision"]=="BLOCK"and wires["policy"]==POLICY_SHA256 and wires["production"]is False,
            "wrong policy")
    summary,manual,reviews=examine(d,base)
    names={n:v["name"]for n,v in reviews.items()}
    reports=d["reports"]
    info=dict(revision=9,mode="replay",engine="langgraph",schema=6,production=False,decision="BLOCK",
              original=old["original"],previous=old["current"],study=summary,manual=manual,
              baseline_trials=old["trials"],baseline_runs=old["net_runs"],
              revision_trials=0,revision_runs=0,experience={"width":summary["checks"]})
    if net is not None:
        f=old["focus"]
        memory=f["memory"]
        if memory is not None:
            memory=memory.copy()
            # Geometry and grouping are invariant. A fill-dependent quantity is not.
            if "outside" in memory:
                memory["eighth_outside"]=memory.pop("outside")
        info["focus"]=dict(id=f["id"],name=net,ports=f["ports"],original=f["original"],previous=f["current"],
                           memory=memory,width_review=reviews[str(f["id"])])
    for key,tag in (("current","S"),("refilled","Z")):
        target=wires["boards"][key]
        require(not target["modified"] and target["compared_with"]==old[key]["board"],"route drift")
        focus,blocked,trials=verify_side(target,names,reports[tag],net,expected_trials=50)
        s=target["summary"]
        require(s["drills"]==512 and s["tracks"]==3147 and not s["unconnected"] and
                s["errors"]>0 and s["board"]==CURRENT and s["project"]==PROJECT,"wrong version")
        info[key]=s
        info["revision_runs"]+=len(target["paths"])
        info["revision_trials"]+=trials
        info["blocked_interfaces" if tag=="S" else "refill_blocked_interfaces"]=blocked
        if tag=="Z":
            info["refill_trials"]=trials
        if net is not None:
            require(focus is not None,"unknown network")
            info["focus"][key]=focus
        active={}
        for t in target["paths"].values():
            facts=t["facts"]
            if star(facts):
                branch_state=apply([branch(facts)])
                if t["route_action"]=="KEEP":
                    require(branch_state["decision"]=="PASS","branch lesson")
                active[facts["net"]]=branch_state
        info["experience"][key]=active
    info["trials"]=info["baseline_trials"]+info["revision_trials"]
    info["net_runs"]=info["baseline_runs"]+info["revision_runs"]
    g={k:v for k,v in d["gaps"].items()if k!="records"}
    info["scope"]=dict(tracks=3147,drills=512,pads=len(base["scene"]["pads"]),
                       vias=len(base["scene"]["vias"]),footprints=163)
    info["drc"]=dict(revision=9,decision="BLOCK",production=False,board=CURRENT,archive=ARCHIVE,
                     physical=info["scope"],strict=strict_counts(reports["S"]),refill=strict_counts(reports["Z"]),
                     original=strict_counts(reports["O"]),previous=strict_counts(reports["F"]),
                     downloaded=strict_counts(reports["D"]),geometry=g,track_shortfalls=summary["track_shortfalls"],
                     categories={k:t["types"]for k,t in reports.items()})
    return info
