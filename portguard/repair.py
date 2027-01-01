"""Post-freeze OrangeCrab DRC comparison. Offline, read-only, never a fabrication release."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import math
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from .audit import require
from .center import block
from .current import sealed
from .defects import PROJECT, canonical
from .experience import apply
from .manual_review import BOARD as BEFORE
from .repair_checks import REPAIR_CHECKS

EVIDENCE = "96b5cc00b93d1bf1636c6acde57269f49991a32182ac44e56ec4f61658c0bf14"
AFTER = "8c7e407c30aa2859e1ec58156e4d1b6d583fcc9c0a14b059e74ee39083247fc7"
NAMES = "OATR"


class Examination(TypedDict, total=False):
    data: dict
    item: str | None
    path: list
    current: dict
    comparison: dict
    disposition: dict
    extra: int
    metrics: dict
    physical: dict
    selected: dict | None
    decision: dict


def read_data(page):
    sealed(page)
    raw = page.read_bytes().replace(b"\r\n", b"\n")
    return block(raw, "ocFixData", EVIDENCE)


def sha(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) is not None


def judge(event):
    fn = REPAIR_CHECKS[event["kind"]]
    metrics, _ = fn(event)
    return event["kind"], metrics


def inputs(state):
    data = state["data"]
    runs, save, pins = data["runs"], data["saved"], data["pins"]
    require(data["v"] == 1 and len(runs) == 4, "four checked boards required")
    require(runs[2]["input"] == BEFORE and save["input"] == runs[3]["input"] == AFTER,
            "wrong exercise or candidate")
    require(len({e["native"] for e in runs + [save]}) == 5, "unpaired native checks")
    origin = data["origin"]
    require(origin["issued"]=="4597f3ac08e21c09253b27ca1b9e26aaf3c3d3e2147b6c0d79c0dc6aa555e201"
            and origin["removed_cache"]==127 and origin["removed_segments"]==7280
            and origin["shell_equal"] is True, "unproven upstream source")
    require(runs[0]["input"]=="cab626deeb98793ed952f8d52590f5ed875ab645ad7ac36eb556062c61329744"
            and runs[0]["input"]!=origin["compatibility"]
            and runs[1]["input"]=="c08cfb4d466b8c3e5c60104332107b90e1048dfb36f058c4eb83eaae53f42068",
            "wrong comparison versions")
    previous, current = pins["frozen"]
    for record in (previous, current):
        require(set(record) == {"traces","drills","positions","pads","outline","zones",
                                "rules","classes","exclusions","counts"}, "unproven scope")
        require(record["counts"] == [163, 1097, 4131, 71, 441] and record["rules"] == PROJECT,
                "inconsistent fixed counts or project")
        require(all(sha(v) for k,v in record.items() if k not in ("counts","exclusions")),
                "missing protected input")
    delta = dict(kind="locked_repair", traces=int(previous["traces"] != current["traces"]),
                 drills=int(previous["drills"] != current["drills"]),
                 positions=int(previous["positions"] != current["positions"]),
                 pads=int(previous["pads"] != current["pads"]),
                 class_changes=int(previous["classes"] != current["classes"]),
                 changed_rules=int(previous["rules"] != current["rules"]),
                 exclusions=current["exclusions"], missing=0)
    require(previous == current and previous["exclusions"] == 0, "protected geometry or rules")
    require(not pins["zone"]["eroded"] and not pins["zone"]["contacts"], "new plane conflict")
    require(pins["prior_set"] == pins["result_set"] and sha(pins["prior_set"]), "hole regression")
    rules = apply([judge(delta)])
    require(rules["decision"] == "PASS", "repair locks")
    return dict(path=["lock_copper_and_drills","lock_rules"], metrics={"locked":rules["keep"]})


def bind_reports(state):
    data = state["data"]
    registry, runs, saved = data["byId"], data["runs"], data["saved"]
    require(all(r["exit"] == 5 and r["rules"] == PROJECT and r["tool"] == "9.0.9"
                and sha(r["native"]) and sha(r["input"]) and r["open"] == r["short"] == 0
                for r in runs+[saved]), "unmatched native DRC")
    expected = set()
    for prefix,run in zip(NAMES, runs):
        ids = {prefix + str(i).zfill(3) for i in range(1, run["err"] + run["warn"] + 1)}
        require(ids <= set(registry), "incomplete native report "+prefix)
        expected |= ids
        require(Counter(registry[k]["sev"] for k in ids) ==
                Counter(error=run["err"], warning=run["warn"]), "severity totals "+prefix)
        require(Counter(registry[k]["kind"] for k in ids) == run["types"], "type totals "+prefix)
    require(expected == set(registry), "foreign or missing native identifiers")
    for i,r in enumerate((saved,runs[-1])):
        proof=data["pins"]["timeline"]["four"][i]
        require((proof["native"],proof["board"],proof["code"],proof["e"],proof["w"],proof["open"],proof["types"]) ==
                (r["native"],r["input"],r["exit"],r["err"],r["warn"],r["open"],r["types"]),
                "reloaded evidence not bound")
    current=runs[-1]
    return dict(current=dict(error=current["err"],warning=current["warn"],open=current["open"],
                             short=current["short"]),path=state["path"]+["bind_reports"])


def marker_point(desc):
    match = re.search(r"· \(([-\d.]+), ([-\d.]+)\) mm$", desc)
    require(match is not None, "marker without position")
    return tuple(map(float, match.groups()))


def match_measurement(row, ref, view, data):
    raw = data["byId"][ref]
    kind = row["kind"]
    if kind == "annular_width":
        position = data["scene"]["vias"][row["spec"]["via"]][:2]
        require(math.dist(marker_point(raw["items"][0]), position)<.0000011,
                "annular object mismatch")
    if kind == "hole_clearance":
        spec = row["spec"]
        def center(via, land):
            if via:
                require(via in data["scene"]["vias"], "absent via")
                return data["scene"]["vias"][via][:2]
            matches = [p[2:4] for p in data["scene"]["pads"] if p[0] == land]
            require(len(matches) == 1, "absent drill or pad")
            return matches[0]
        require(len(raw["items"]) == 2, "missing pair")
        bore = center(spec["via"], spec["pad"])
        require(math.dist(marker_point(raw["items"][1]), bore) < .0000011,
                "reversed drill and copper")
        if spec["secondVia"] or spec["part"]:
            copper = center(spec["secondVia"], spec["part"])
            require(math.dist(marker_point(raw["items"][0]), copper) < .0000011,
                    "reversed drill and copper")
        else:
            require(("[" + row["net"] + "]") in raw["items"][0], "wrong copper side")
    if kind in ("annular_width","hole_clearance","copper_edge_clearance","text_height"):
        m = re.search(r"actual ([-\d.]+) mm", raw["desc"])
        require(m is not None and abs(float(m[1])-view["amount"]) < .00021,
                "wrong marker distance")


def confirm_pair(v, data):
    target = v["final_object"]
    if re.fullmatch("v[0-9]+",target):
        other = data["scene"]["vias"][target]
        gap = math.hypot(v["x"]-other[0],v["y"]-other[1]) - (v["after"]+other[-1])/2
        require(other[2]!=v["n"] and abs(gap-v["final_c"])<1e-9, "final paired diameters")
    if v["after"] == .35:
        require(v["final_c"]>=v["final_lim"] and v["final_margin"] >= 0,
                "clearance after simultaneous changes")


def physical(state):
    data=state["data"]
    pins=data["pins"]
    collars, probes = data["ledger"]["collars"], data["ledger"]["probes"]
    require(len(collars) == len(data["scene"]["vias"]) == pins["stored_count"] == 441, "via census")
    require([v["id"] for v in collars] == ["v"+str(i) for i in range(1,442)], "via order")
    require(len({(v["x"],v["y"])for v in collars})==441, "duplicated centre")
    chosen=set()
    for v in collars:
        source = data["scene"]["vias"][v["id"]]
        require(source == [v["x"],v["y"],v["n"],v["d"],v["before"],v["nine"],v["before"],v["after"]],
                "view and ledger differ")
        require(v["d"] == .15 and v["before"] in (.28,.30) and v["after"] in (v["before"],.35),
                "diameter edit outside scope")
        confirm_pair(v, data)
        reasons=set(v["flags"])
        require(reasons <= {"copper","hole","mask","bridge"} and v["target"] in (.0889,.089,.375),
                "unreviewed annulus constraints")
        require(("copper" in reasons) == (v["c"] < v["target"]) and
                ("hole" in reasons) == (v["b"] < .25), "invalid collar margin")
        if v["after"] == .35:
            require(not reasons, "new copper conflict")
            chosen.add(v["id"])
        else:
            require(reasons and v["msg"], "missing rejection rationale")
    require(chosen == set(pins["touched"]) and len(chosen) == pins["derived"], "unlisted edit")
    require(len(probes) == pins["holes"] == 745, "physical pairs")
    wires=set()
    for q in probes:
        require(len(q)==15 and q[4] in ("trace","pad","via") and q[2]!=q[3], "drill identity")
        gap=math.hypot(q[7]-q[9], q[8]-q[10])-q[11]-q[12]
        require(abs(q[6]-gap)<.00000016 and q[6] < .25, "inconsistent projection")
        if q[4]=="trace":
            wires.add((q[1],q[2],q[5]))
        for column,prefix in ((13,"T"),(14,"R")):
            require(all(k.startswith(prefix) and data["byId"].get(k,{}).get("kind")=="hole_clearance"
                        for k in q[column]), "unpaired hole report")
    require(len(wires) == pins["wire_groups"], "drill layer groups")
    require(pins["gap_checks"][-2:] == [[745,len(collars)], [745,len(collars)-len(chosen)]],
            "unmeasured collar correction")
    return dict(physical=dict(annular_before=len(collars),annular_after=len(collars)-len(chosen),
                  bore_copper_pairs=len(probes),trace_hole_groups=len(wires),drills=512,traces=4131),
                path=state["path"]+["outer_ring_and_mask","all_drill_pairs"])


def controls(state):
    data=state["data"]
    pins=data["pins"]
    roles=pins["evidence"]
    require(len({r["uid"] for r in roles}) == len(roles) == 84, "connector roster")
    require(Counter(v["role"] for v in roles) == dict(castellated=28,contact=56), "missing edges")
    checks=[judge({k:v for k,v in role.items() if k!="uid"}) for role in roles]
    require(len(set(pins["locations"])) == len(pins["locations"]) == 11, "courtyard changes")
    require(set(pins["locations"]) == {k for k,x in pins["minima"].items() if x["admit"]},
            "changed unqualified envelope")
    for ref in pins["locations"]:
        z=pins["minima"][ref]
        checks.append(judge(dict(kind="guard_body",body_before=z["before"][0],pad_before=z["before"][1],
                        body_after=z["ninth"][0],pad_after=z["ninth"][1],required=z["required"],closed=True)))
    ink=pins["print_min"]
    require(ink["letters"] == 39 and min(ink["ink_gap"],ink["mask_gap"]) > 0,"ink footprint")
    checks.append(judge(dict(kind="ink_window",height=ink["height"],stroke=ink["strokes"],
                height_min=.8,stroke_min=.08,text_preserved=True,other_hits=ink["other_hits"],
                pad_hits=ink["pad_hits"])))
    accepted=apply(checks)
    require(accepted["decision"]=="PASS","new corridor or legend conflicts")
    reject=pins["minima"]["U10"]
    first=pins["timeline"]["one"][1]["types"]
    negative=apply([
        judge(dict(kind="guard_body",body_before=reject["before"][0],pad_before=reject["before"][1],
                  body_after=reject["ninth"][0],pad_after=reject["ninth"][1],required=reject["required"],closed=True)),
        judge(dict(kind="ink_window",height=.8,stroke=.14,height_min=.8,stroke_min=.08,text_preserved=True,
                   other_hits=first["silk_overlap"],pad_hits=first["silk_over_copper"]))])
    require(set(negative["avoid"])=={"BODY_GUARD","INK_GUARD"},"historical counterexamples")
    return dict(path=state["path"]+["check_terminal_role","preserve_courtyard","ink_and_openings"],
                metrics=dict(state["metrics"],observed=accepted["keep"],rejected=negative["avoid"]))


def disposition(row,data):
    kind=row["kind"]
    new=row["views"][3]
    if row["id"].startswith("N"):
        require(kind=="courtyards_overlap" and "J5" in row["spec"]["parts"]
                and row["views"][1]["ids"] and not row["views"][2]["ids"]
                and new["ids"] and new["amount"]>0, "unverified new finding")
        return "new"
    if kind=="annular_width":
        via=data["scene"]["vias"][row["spec"]["via"]]
        require(abs((via[-1]-via[3])/2-new["amount"])<1e-9,"annular mismatch")
        fixed=new["amount"]>=.1
    elif kind=="hole_clearance":
        require(new["amount"]==row["views"][2]["amount"] and new["amount"]<.25,
                "unchanged drill geometry")
        return "held"
    elif kind=="copper_edge_clearance":
        require(new["amount"]==row["views"][2]["amount"] and new["amount"]<.5,"unverified edge movement")
        return "semantic" if new["m"]=="geometry" else "held"
    elif kind=="courtyards_overlap":
        fixed=new["amount"]==0
        if fixed:
            require(set(row["spec"]["parts"]) & set(data["pins"]["locations"]), "unmatched outline")
    elif kind=="text_height":
        fixed=new["amount"]>=.8
    elif kind=="via_dangling":
        require(len(new["sides"])==1 and new["m"]=="exact","orphan via")
        return "held"
    elif kind in ("lib_footprint_issues","lib_footprint_mismatch"):
        file,checksum=data["pins"]["revised_libraries"][row["object"]]
        require(sha(checksum) and file==new["reading"] and file.startswith("OC021:"),"missing library binding")
        fixed=new["m"]=="absent"
    else:
        require(kind in ("zones_intersect","malformed_courtyard"),"unhandled violation")
        fixed=new["m"]=="absent"
    require(fixed==(new["m"]=="absent"),"reported closure without evidence")
    return "fixed" if fixed else "held"


def cases(state):
    data=state["data"];rows=data["rows"];catalog=data["byId"]
    require([r["id"]for r in rows]==[f"T{i:03d}"for i in range(1,641)]+
            [f"N{i:03d}"for i in range(1,11)],"case identifiers")
    out=Counter();join={k:Counter()for k in NAMES}
    focus=None; probes=[]
    for row in rows:
        key=row["id"]
        if key==state.get("item"):focus=row
        require(len(row["views"])==4 and all(row[k]for k in ("note","action","check","title")),
                "incomplete analysis")
        for p,v in zip(NAMES,row["views"]):
            require(not set(v["ids"]).intersection(v.get("opposite",[])), "reverse collision")
            require(v["m"] in ("exact","site","geometry","absent") and bool(v["ids"])==
                    (v["m"] in ("exact","site")),"match without a source")
            for ref in v["ids"]:
                require(ref.startswith(p) and ref in catalog and catalog[ref]["kind"]==row["kind"]
                        and catalog[ref]["sev"]==row["sev"], "mismatched evidence")
                if v["m"]=="exact":
                    match_measurement(row,ref,v,data)
            if key.startswith("T"):join[p][v["m"]]+=1
        if key.startswith("T"):
            require(key in row["views"][2]["ids"], "wrong original tenth marker")
        expected=disposition(row,data)
        require(row["state"]==expected,"disposition does not follow physical evidence")
        out[expected]+=1
        if row["kind"]=="hole_clearance":
            probes.append(judge(dict(kind="marker_proof",limit=.25,gap=row["views"][3]["amount"],
                   same_object=True,listed=None,reloaded=bool(row["views"][3]["ids"]))))
    require(state.get("item")is None or focus is not None,"unknown repair item")
    require(len(probes)==202 and apply(probes)["counts"]["MARKER_PROOF"]["rejected"]==202,
            "native marker count is not a clearance measure")
    require(out["semantic"]==len(data["pins"]["evidence"]) and out["held"]>0,"misrepresented holds")
    more=out.pop("new")
    return dict(selected=focus,disposition=dict(out),extra=more,comparison={k:dict(v)for k,v in join.items()},
                path=state["path"]+["match_physical_features","explain_every_marker"])


def decide(state):
    return dict(decision=dict(decision="BLOCK",production=False,reran_kicad=False,trajectory_unchanged=True,
                path=state["path"]+["hold"],focus=state["selected"],current=state["current"],
                comparison=state["comparison"],disposition=state["disposition"],extra=state["extra"],
                physical=state["physical"],lessons=state["metrics"]))


def unresolved(state):
    c=state["current"]
    if any(c.values()) or state["physical"]["bore_copper_pairs"] or state["disposition"].get("held"):
        return "hold"
    raise ValueError("unproven relaxation of a frozen DRC result")


@lru_cache(maxsize=1)
def workflow():
    g=StateGraph(Examination)
    prev=START
    for fn in (inputs,bind_reports,physical,controls,cases):
        g.add_node(fn.__name__,fn)
        g.add_edge(prev,fn.__name__)
        prev=fn.__name__
    g.add_node("hold",decide)
    g.add_conditional_edges(prev,unresolved,{"hold":"hold"})
    g.add_edge("hold",END)
    return g.compile()


def inspect(data,item=None):
    with tracing_context(enabled=False,parent=False):
        answer=workflow().invoke(dict(data=data,item=item))["decision"]
    require(sha256(canonical(data)).hexdigest()==EVIDENCE,"unverified calibration")
    return answer


def review(page,item=None):
    return inspect(read_data(page),item)
