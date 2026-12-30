"""Replay the eighth revision, including every ordered span. No board writes or path search."""
from collections import Counter, defaultdict
from math import fsum, isclose

from . import POLICY_SHA256
from .audit import require
from .center import block, latest as seventh, strict_counts
from .current import sealed
from .defects import PROJECT
from .experience import apply, branch, star
from .sections import assess_span, assess_width, profile, lane, consequence
from .strict import verify_side

EVIDENCE="3da635194bc7b7b2d865259704786338ca5b4d2ca4fe72613d1a72ae019df45c"
PATHS="6dca1ddb765d6169ed1b245989899912daed5a3ec0228b2b96c1b1cb2dbf4639"
CURRENT="a2c5f230e50365abbb3e9ad29b376d2f1b2774494177e1b0a435e2b89f459356"
PREVIOUS="d08f8f452d0fbe1d78e7f9e35fc28bf6f5558e9fd893fc9ccb919a19b07831a9"
ARCHIVE="416e5cf4b44026b4ab0b68f728a54a93924bb92b449c6e72762311599a0fe1c9"


LIMIT_PIN="6dc75e9d7d8a8aaee1adabd9c8c1ac89623f4193b3bf7e19ef74005d9a9da3ac"


def inspect_local(doc,precision):
    # Preserve the frozen polygon run. In memory, use pad primitives and the
    # actual constraint attached to the limiting object on each revision.
    from .sections import local_check
    coverage=dict(tracks=[],solid_failures=[],held=[],sections=0)
    flags=[]
    for key,side in [("O","original"),("A","base"),("P","now")]:
        tab=precision[key]
        tracks=doc["scene"]["tracks"][key]
        values=tab["values"]
        require(tab["board"]==doc[side]["board"]and len(values)==len(tracks),"width drawing mismatch")
        bad=[]
        restricted=Counter()
        for i,(line,reading) in enumerate(zip(tracks,values,strict=True),1):
            category,gap,tag,net,limit=reading
            delta=round(gap-limit,9)
            require(0<=category<=3 and limit>0,"invalid margin")
            if category==0:
                a=doc["now"]["nets"][str(line[0])]["rule"][2]
                other=.0889 if not net else doc["now"]["nets"][str(net)]["rule"][2]
                require((not tag and delta>=.3)or limit==max(a,other)or
                        (net==0 and limit==.375),"incorrect solid rule")
                if delta<0:bad.append(i)
            if line[2]==89000 and delta<.016:restricted[str(line[0])]+=1
            # Separate the original answer from the current decision.
            if side=="now":flags.append(("spacing",local_check(delta,True)))
        coverage["tracks"].append(len(values))
        coverage["held"].append(sum(restricted.values()))
        coverage["solid_failures"].append(bad)
        for n,t in tab["probes"].items():
            require(t["held"][0]==restricted[n],"segment count")
            if side=="now":
                b=doc[side]["nets"][n]["probe"]
                require(all(b[k]==v for k,v in t.items()),"scope of new measurements")
    require(coverage["solid_failures"]==[[463],[],[]] and
            doc["markers"]["O"][403][0]=="clearance"and
            {x[3]for x in doc["markers"]["O"][403][3]}=={"t463","p982"},"round U9.19 crosscheck")
    rows=precision["P"]
    require(not rows["outcome_changes"],"conductive or decision differences")
    for q,(actual,direct,removed,added) in zip(doc["now"]["sections"],rows["sections"],strict=True):
        require(len(actual)==4 and len(direct)in (0,4) and removed==q["removed"]and added==q["added"],
                "invalid span coverage")
        q["solid_limits"]=[actual[0][3],direct[0][3] if direct else .089]
        for k,(field,neighbor,x)in enumerate((("actual","actual_nearest",actual),("direct","closest",direct))):
            if not x:
                require(q["direct"]==[None]*4,"lost span")
                continue
            q[field]=[v[0]for v in x]
            q[neighbor]=[v[1]for v in x[:3]]
            q["zone"][k]=x[2][3]
        coverage["sections"]+=1
    return coverage,flags


def check_sections(document):
    now=document["now"]
    scene=document["scene"]
    index={x["id"]:x for x in document["manual"]["changed"]}
    prior=scene["tracks"]["A"]
    routes=scene["tracks"]["P"]
    require(len(prior)==3281 and len(routes)==3133 and len(index)==140,"unexpected transcription")
    changed,oldids,newids=set(),[],[]
    by_net=defaultdict(list)
    flags=[]
    for i,q in enumerate(now["sections"],1):
        n=str(q["net"])
        before=[prior[a-1]for a in q["prior"]]
        after=[routes[a-1]for a in q["now"]]
        oldids.extend(q["prior"])
        newids.extend(q["now"])
        require(i==q["id"]and q["net"]>0 and 1<=q["layer"]<=6 and
                all(t[:2]==[q["net"],q["layer"]]for t in before+after),"net or layer change")
        require(sorted(set(t[2]/1e6 for t in before))==q["before_widths"]==q["widths"]==
                sorted(set(t[2]/1e6 for t in after)),"section widths")
        centered=q["kind"]=="center"
        require(centered==(q["group"]=="center")and centered==(not max(q["off"],q["rev"],q["end"])
                and q["kind"]!="locked"),"inconsistent geometric label")
        if q["case"]:
            c=index[q["case"]]
            changed.add(q["case"])
            require(c["net"]==q["net"] and c["layer"]==q["layer"] and
                    set(c["ids"])<=set(q["prior"]) and c["prior_id"]in c["ids"],"manual scope")
            match=[t for t in after if sorted([t[3:5],t[5:7]])==
                   sorted([list(round(x*1e6)for x in end)for end in c["ends"]])]
            require(len(match)==1 and match[0][2]==round(c["width"]*1e6) and
                    all(prior[t-1][:3]==match[0][:3]for t in c["ids"]),"manual dimensions")
            other=[prior[t-1]for t in q["prior"] if t not in c["ids"]]
            require(Counter(map(tuple,other+match))==Counter(map(tuple,after)),"unreviewed subspan")
            require((q["case"]==1835 and i==835 and not centered)or
                    (q["case"]==i and centered and len(after)==1),"failed centre check")
        else:
            require(Counter(map(tuple,before))==Counter(map(tuple,after)),"unreported trace change")
        require(not q["was_center"]or centered,"degraded direct connection")
        metrics,check=assess_span(dict(centered=centered),q["widths"],q["context"],q["contacts"],
                                  q["actual"],q["direct"],q["zone"],q.get("solid_limits",(.089,.089)))
        require(check["action"]!="REVIEW_JOG","open jog omitted from review")
        flags.append(("span",metrics))
        by_net[n].append(q)
    require(sorted(oldids)==list(range(1,len(prior)+1))and sorted(newids)==list(range(1,len(routes)+1)),
            "segments missing or counted twice")
    require(set(index)==changed and len(now["sections"])==894,"missing manual rows")
    return by_net,flags


def inspect_widths(document,by_net,flags):
    current=document["now"]["nets"]
    original=document["original"]["nets"]
    result={}
    count=Counter()
    for n,rec in current.items():
        spans=by_net[n]
        widths=[w for q in spans for w in q["widths"]]
        locked=[w for q in spans for w in q["before_widths"]]
        require(rec["tracks"]==sum(len(q["now"])for q in spans) and
                isclose(rec["length"],fsum(q["length"] for q in spans),abs_tol=1e-6),"section totals")
        change,info=profile(dict(kind="profile",original=[[w,x]for w,_,x in original[n]["width"]],
                                 observed=[[w,x]for w,_,x in rec["width"]]))
        flags.append(("profile",change))
        a,b=info["reference"],info["current"]
        require(a==document["profiles"]["O"]["mode"][n] and b==document["profiles"]["P"]["mode"][n],
                "different width modes")
        count["unknown" if a is None or b is None else "wide"if b>a else "narrow"if b<a else "same"]+=1
        if widths:
            metrics,needs=assess_width(rec["role"],widths,locked,"frozen")
            flags.append(("width",metrics))
        else:
            needs=["no drawn tracks"]
        result[n]=dict(**rec,dominant=info,missing=needs)
    require(count==document["modes"]and len(result)==170,"reference comparison")
    return result


def inspect_memory(doc,flags):
    rows=doc["now"]["memory"]["nets"]
    require(len(rows)==49,"missing DDR signals")
    for name,q in rows.items():
        m=q["physical"]
        peers={rows[n]["physical"]["ball"]:rows[n]["length"]for n in m["compare"]}
        if m["lane"]=="address":
            delta=[round(q["length"]-v,9)for v in peers.values()]
            require(set(peers)=={"J7","K7"}and delta==m["delta"] and m["limit"]==2.54,"wrong clock")
            require(m["watch"]==any(abs(v)>2.54 for v in delta),"address watch")
            continue
        metrics,detail=lane(dict(kind="lane",component="MT41K64M16TW",ball=m["ball"],
                                 length=q["length"],reference=peers))
        require(detail["delta"]==m["delta"]and detail["limit"]==m["limit"]and
                bool(metrics["beyond"])==m["watch"],"wrong byte "+name)
        flags.append(("lane",metrics))
    return rows


def memory_focus(rows,name):
    if name not in rows:
        return None
    q=rows[name]
    physical=q["physical"]
    used=[code for code in ("1G","4G")if code not in physical["inactive"]]
    # Keep the project net classes visible as a secondary estimate.
    advisory={"group","compare","error","limit","watch"}
    result={k:v for k,v in q.items()if k not in advisory}
    result.update(class_estimate={k:q[k]for k in sorted(advisory)},used_by=used,
                  strobes=[rows[v]["physical"]["ball"]for v in physical["compare"]],
                  watch=physical["watch"]if used else None)
    return result


def observations(doc,extra=()):
    by_net,flags=check_sections(doc)
    widths=inspect_widths(doc,by_net,flags)
    memory=inspect_memory(doc,flags)
    for r in doc["cuts"].values():
        c=dict(kind="consequence",expected=r["groups"],executed=r["after"],displaced=r["changed_partitions"],
               nominal=r["nominal"],outside=r["outside_links"],land_only=sum(map(len,r["land"].values())))
        metrics,check=consequence(c)
        require(len(r["zones"])==len(doc["manual"]["changed"])and min(t[0]for t in r["zones"].values())>=0 and
                check["complete"]and not metrics["cut_or_merge"] and
                sum(row[2]for row in r["nets"].values())==r["groups"]==3609,"incomplete isolation")
        flags.append(("consequence",metrics))
    flags.extend(extra)
    status=apply(flags)
    require("SPAN_SPACE"in status["avoid"] and "WIDTH_LOCK"not in status["avoid"] and
            "WIDTH_CONTEXT"in status["unknown"]and status["decision"]=="BLOCK","incorrect lesson decision")
    return by_net,widths,memory,status


def latest(page,net=None):
    old=seventh(page,net)
    names=sealed(page)["names"]
    html=page.read_bytes()
    data=block(html,"v8Data",EVIDENCE)
    wires=block(html,"v8Nets",PATHS)
    require(wires["decision"]=="BLOCK"and wires["policy"]==POLICY_SHA256 and wires["production"]is False,
            "wrong routing policy")
    reports=data["reports"]
    manual=data["manual"]
    require(PREVIOUS==old["current"]["board"]==manual["prior"]==reports["F"]["board"] and
            reports["F"]["hash"]==old["current"]["drc"]and data["archive"]==ARCHIVE and
            CURRENT==manual["board"]==data["items"]["Check.kicad_pcb"]==reports["S"]["board"]==
            reports["Z"]["board"]==reports["D"]["board"] and
            len(data["items"])==37 and data["items"]["Check.kicad_pro"]==PROJECT,"source chain")
    require(set(names)==set(data["now"]["nets"]) and all(data["now"]["nets"][n]["name"]==name
            for n,name in names.items()),"network identity")
    limits,checks=inspect_local(data,block(html,"v8Allow",LIMIT_PIN))
    by_net,widths,memory,status=observations(data,checks)
    require("LOCAL_CLEARANCE"in status["avoid"],"missing spacing review")
    rows=data["now"]["sections"]
    edits=manual["changed"]
    summary=dict(limits=limits,nets=len(names),before=len(rows),after=len(rows),before_centred=sum(t["was_center"]for t in rows),
                 categories=dict(Counter(t["group"]for t in rows)),centred=sum(t["kind"]=="center"for t in rows),
                 bends=[sum(x["before"][0]for x in rows),sum(x["bend"]for x in rows)],
                 tracks=sum(len(q["now"])for q in rows),width_modes=data["modes"])
    previous=old["current"]
    ntests=old["refill_trials"]-sum(len(m["ids"])-1 for m in edits if m["net"] in (91,107))
    require(ntests==50 and summary["before_centred"]==393 and summary["centred"]==532,"manual coverage")
    info=dict(revision=8,mode="replay",engine="langgraph",schema=5,decision="BLOCK",production=False,
              previous=previous,original=old["original"],baseline_trials=old["trials"],baseline_runs=old["net_runs"],
              revision_trials=0,revision_runs=0,experience={"scope":status},sweep=summary,cuts=data["cuts"],
              manual=dict(count=len(edits),networks=len({m["net"]for m in edits}),width_changes=0,
                          removed=manual["removed"],untouched=manual["intact"],total_delta_mm=round(
                          fsum(m["delta"]for m in edits),6)))
    if net is not None:
        f=old["focus"]
        n=str(f["id"])
        info["focus"]=dict(name=net,id=f["id"],ports=f["ports"],original=f["original"],previous=f["current"],
                           width_review=widths[n],memory=memory_focus(memory,net),center_review=dict(
                           changed=sum(bool(r["case"])for r in by_net[n]),sections=by_net[n]))
    for key,tag in (("current","S"),("refilled","Z")):
        target=wires["boards"][key]
        require(not target["modified"] and target["compared_with"]==old[key]["board"],"prior route drift")
        focus,blocked,trials=verify_side(target,names,reports[tag],net,expected_trials=ntests)
        s=target["summary"]
        require(s["drills"]==512 and s["tracks"]==summary["tracks"] and s["unconnected"]==0 and
                s["errors"]>0 and s["board"]==CURRENT and s["project"]==PROJECT,"different board")
        info[key]=s
        info["revision_runs"]+=len(target["paths"])
        info["revision_trials"]+=trials
        info["blocked_interfaces" if tag=="S" else "refill_blocked_interfaces"]=blocked
        if tag=="Z":info["refill_trials"]=trials
        if net is not None:
            require(focus is not None,"unknown network")
            info["focus"][key]=focus
        active={}
        for t in target["paths"].values():
            facts=t["facts"]
            if star(facts):
                status=apply([branch(facts)])
                if t["route_action"]=="KEEP":require(status["decision"]=="PASS","branch lesson")
                active[facts["net"]]=status
        info["experience"][key]=active
    info["trials"]=info["baseline_trials"]+info["revision_trials"]
    info["net_runs"]=info["baseline_runs"]+info["revision_runs"]
    g={k:v for k,v in data["gaps"].items()if k!="records"}
    require(g["pairs"]==699 and not(g["changed"]or g["introduced"]or g["removed"]),"gap ledger")
    for tag,report in reports.items():
        require(report["project"]==PROJECT and report["unc"]==0 and
                Counter(t[0]for t in data["markers"][tag])==report["types"],"strict review markers")
    info["scope"]=dict(tracks=summary["tracks"],drills=512,pads=len(data["scene"]["pads"]),
                       vias=len(data["scene"]["vias"]),footprints=163)
    info["drc"]=dict(revision=8,decision="BLOCK",production=False,board=CURRENT,archive=ARCHIVE,
                     physical=info["scope"],strict=strict_counts(reports["S"]),refill=strict_counts(reports["Z"]),
                     previous=strict_counts(reports["F"]),downloaded=strict_counts(reports["D"]),geometry=g,
                     categories={k:t["types"]for k,t in reports.items()})
    return info
