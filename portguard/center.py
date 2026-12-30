"""Recheck the hand-centred GND fanout over the sealed seventh revision."""
from hashlib import sha256
import json
from math import isclose

from . import POLICY_SHA256
from .audit import require, unique
from .current import sealed
from .defects import canonical, PROJECT, CANDIDATE
from .experience import apply, branch, evaluate_check, star
from .strict import verify_latest as sixth, verify_side

EVIDENCE = "f8345cda4f502ad192028b212005cdcb3a6d851c0af0b4d2cbe9fdce4091e27e"
PATHS = "e6464023e9c478098399de7f106aa48ff012ad2f0f2a59bcdda998959e1eaaed"


def block(html, key, expected):
    start=('<script type="application/json" id="'+key+'">').encode()
    require(html.count(start)==1, "missing or duplicated "+key)
    raw, end, _=html.split(start,1)[1].partition(b"</script>")
    require(end, "truncated "+key)
    records=json.loads(raw,object_pairs_hook=unique)
    require(sha256(canonical(records)).hexdigest()==expected, "changed "+key)
    return records


def screen(scene):
    center=scene["origin"]
    require(scene["net"]=="GND" and scene["via"]=="v6" and center==[157.7,101.900001],
            "different fanout")
    require(set(scene["paths"])=={"U11","U12","T11","T12"},"incomplete spokes")
    items={i["k"]:i for i in scene["view"]}
    results={}
    for pin,t in scene["paths"].items():
        x=157.45 if pin.startswith("U") else 157.95
        y=101.650001 if pin.endswith("11") else 102.150001
        seq=t["points"]
        require(seq[0]==[x,y] and seq[-1]==center and
                len(t["keys"])==len(t["widths"])==len(seq)-1, "wrong endpoints")
        for k,width,p,q in zip(t["keys"],t["widths"],seq[:-1],seq[1:],strict=True):
            edge=items[k]
            require(edge["n"]==1 and edge["w"]==width and
                    [edge["a"],edge["b"]] in ([p,q],[q,p]), "mismatched copper")
        result=evaluate_check(dict(kind="fanout",pad=[x,y],via=center,points=seq,
                                   copper_min=.089,copper_gap=t["copper"]["mm"],drill_min=.25,
                                   drill_gap=t["drill"]["mm"],context="open"))
        require(t["measurement"]==result["measurement"], "measure again")
        results[pin]=result
    return results


def strict_counts(report):
    return dict(errors=report["errors"],warnings=report["warnings"],unconnected=report["unc"])


def neighboring(data):
    # Nearest pad and via are not necessarily each other's intended destinations.
    old,new,refill=(data["groups"][k] for k in ("F","S","Z"))
    require(new==refill and old.keys()==new.keys() and len(new)==15,"other group scope")
    changed=[]
    other=[]
    for name,pads in sorted(new.items()):
        require(len(pads)==4 and pads.keys()==old[name].keys(),"pad identity")
        for pin,ids in pads.items():
            if ids!=old[name][pin]:
                changed.append([name,pin])
                require(name=="v6" and not old[name][pin] and
                        ids==data["crops"]["S"]["paths"][pin]["ids"],"unexpected straight link")
        if not all(len(ids)==1 for ids in pads.values()):
            other.append(name)
    require(changed==[["v6","U11"],["v6","U12"]],"different target")
    return dict(groups=len(new),changed=changed,all_four_direct=len(new)-len(other),other_topology=other)


def latest(page, net=None):
    old=sixth(page,net)
    names=sealed(page)["names"]
    html=page.read_bytes()
    data=block(html,"u7Data",EVIDENCE)
    wires=block(html,"u7Nets",PATHS)
    require(wires["policy"]==POLICY_SHA256 and wires["decision"]=="BLOCK"
            and wires["production"] is False,"net policy")
    raw,views=data["reports"],data["crops"]
    change=data["manual"]
    require(old["current"]["board"]==raw["F"]["board"]==CANDIDATE and
            raw["F"]["board"]==views["F"]["board"]==change["prior"] and
            raw["S"]["board"]==views["S"]["board"]==change["board"]==data["items"]["Check.kicad_pcb"]
            and data["items"]["Check.kicad_pro"]==PROJECT, "unexpected source")
    require(raw["F"]["hash"]==old["current"]["drc"] and len(data["items"])==37
            and "Check.kicad_dru" not in data["items"], "review inputs")
    require(len(change["changed"])==2 and len(change["removed"])==4
            and change["unchanged"]==3279, "unapproved route edits")
    checks={"previous":screen(views["F"])}
    for pin in ("U11","U12"):
        prev=checks["previous"][pin]["measurement"]
        require(prev["segments"]==3 and prev["bends"]==2 and
                isclose(prev["offset"],.070710678,abs_tol=1e-9), "different adverse witness")
    board=dict(mode="replay",schema=4,engine="langgraph",revision=7,decision="BLOCK",
               production=False,original=old["original"],previous=old["current"],
               baseline_runs=old["net_runs"],baseline_trials=old["trials"],
               revision_runs=0,revision_trials=0,manual=dict(change,untouched=change["unchanged"]),
               fanout=checks,experience={},nearby=neighboring(data))
    if net is not None:
        f=old["focus"]
        board["focus"]=dict(name=net,id=f["id"],ports=f["ports"],
                            original=f["original"],previous=f["current"])
    for name,key in [("current","S"),("refilled","Z")]:
        record=wires["boards"][name]
        require(not record["modified"] and record["compared_with"]==old[name]["board"],
                "different network comparison")
        summary=record["summary"]
        focus,bad,trials=verify_side(record,names,raw[key],net)
        require(summary["project"]==PROJECT and summary["drills"]==512 and
                summary["tracks"]==3281 and summary["unconnected"]==0 and
                summary["errors"]>0, "unverified revision")
        proof=data["cuts"][key]
        require(proof["source"]==CANDIDATE and proof["board"]==raw[key]["board"] and
                proof["nets"]==170 and sorted(proof["changes"])==sorted(change["changed"]) and proof["cuts"]==3757,
                "unexpected partition change")
        require(set(proof["effects"])=={"U11","U12"} and all(
                eff["after"]!="=" and eff["before"]==["=",eff["after"],"="]
                for eff in proof["effects"].values()), "changed isolation of a leg")
        require(views[key]["board"]==proof["board"], "different plotted board")
        legs=screen(views[key])
        for pin,leg in legs.items():
            path=views[key]["paths"][pin]
            m=leg["measurement"]
            require(path["widths"]==([.089] if pin.startswith("U") else [.124])
                    and m["centered"] and not m["bends"] and m["segments"]==1 and
                    isclose(m["length"],.353553391,abs_tol=1e-9),"not one centred trace")
            if pin.startswith("U"):
                require(path["drill"]["neighbor"]=="v246" and leg["decision"]=="BLOCK"
                        and "SPOKE_MARGIN" in leg["avoid"],"unresolved clearance omitted")
        checks[name]=legs
        board[name]=summary
        board["revision_runs"]+=len(record["paths"])
        board["revision_trials"]+=trials
        board["blocked_interfaces" if key=="S" else "refill_blocked_interfaces"]=bad
        if key=="Z":
            board["refill_trials"]=trials
        if net is not None:
            require(focus is not None, "unknown network")
            board["focus"][name]=focus
        active={}
        for path in record["paths"].values():
            facts=path["facts"]
            if star(facts):
                status=apply([branch(facts)])
                if path["route_action"]=="KEEP":
                    require(status["decision"]=="PASS","branch lesson conflict")
                active[facts["net"]]=status
        board["experience"][name]=active
    board["net_runs"]=board["baseline_runs"]+board["revision_runs"]
    board["trials"]=board["baseline_trials"]+board["revision_trials"]
    scope=dict(tracks=3281,drills=512,pads=1097,footprints=163,vias=441,
               drill_pairs=board["current"]["drill_pairs"],rings_held=board["current"]["rings"])
    downloaded=raw["D"]
    require(downloaded["board"]==raw["S"]["board"]==raw["Z"]["board"] and
            downloaded["project"]==PROJECT and downloaded["unc"]==0 and
            downloaded["types"]=={**raw["S"]["types"],"hole_clearance":203},
            "downloaded project check does not match this board")
    board["drc"]=dict(revision=7,decision="BLOCK",production=False,physical=scope,
                      previous=strict_counts(raw["F"]),strict=strict_counts(raw["S"]),
                      refill=strict_counts(raw["Z"]),downloaded=strict_counts(downloaded),
                      geometry=data["gaps"],archive=data["download_sha256"],
                      adverse_example=checks["current"]["U11"],board=raw["S"]["board"])
    board["scope"]=scope
    return board
