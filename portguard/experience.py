"""Project lessons are local, versioned fail-closed checks, never model weights.

Every metric is an adverse count, deviation or excess. A new check can ask for
review or stop an operation. It cannot approve fabrication or loosen a gate.
"""
from functools import lru_cache
from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Literal, TypedDict

from langgraph.graph import START, END, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field

from .audit import require, unique

CORE_COUNT = 63
CORE_SHA256 = "4c0fde4de1919fc62cf587ea6cbed67af94b39ddef9bfb29929050e3a43453e8"
SOURCE = Path(__file__).with_name("experience.json")
METRICS = {
    "edge_role": {"reject"},
    "marker_proof": {"reject"},
    "guard_body": {"reject"},
    "ink_window": {"reject"},
    "locked_repair": {"reject"},
    "pad_window": {"shortfall"},
    "tune_receipt": {"disagreement","outside"},
    "island_receipt": {"split"},
    "drill_change": {"worsened","remains"},
    "object_delta": {"worsened"},
    "fold_window": {"deficit_nm"},
    "x16_lane": {"anchor","over","mask"},
    "x16_return": {"fault"},
    "pathlock": {"path_delta","authority"},
    "corridor": {"shortfall"},
    "fold": {"bridge","coupling"},
    "cross_section": {"mismatch","overclaim"},
    "plane": {"missing"},
    "neck": {"unexplained"},
    "mouth": {"drift"},
    "turn_context": {"unsupported"},
    "steps": {"unexplained"},
    "consequence": {"cut_or_merge","land_change"},
    "lane": {"beyond"},
    "profile": {"mode_shift"},
    "spacing": {"violation"},
    "width": {"unapproved","missing_context"},
    "span": {"avoidable","clearance","zone"},
    "fanout": {"detour","margin_deficit"},
    "branch": {"width_excess", "shared", "unsupported", "inside_drill"},
    "meander": {"height_excess", "gap_deficit", "length_excess", "uniform_excess", "height_span", "pitch_excess"},
    "design": {"locked_changes", "outside_method", "weakened_rules", "unassigned"},
    "ring": {"copper_deficit", "hole_deficit", "exposed", "new_contacts"},
    "court": {"unverified"},
    "closure": {"residual"},
    "view": {"wrong_object", "stale_layer", "overclaim"},
}
LEVEL = {"PASS": 0, "REVIEW": 1, "BLOCK": 2, "INVALID": 3}


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, frozen=True)


class Witness(Record):
    case: str = Field(min_length=2, max_length=144)
    value: float = Field(ge=0)


class Lesson(Record):
    id: str = Field(pattern=r"^[A-Z][A-Z0-9_]{2,47}$")
    group: str
    metric: str
    maximum: float = Field(ge=0)
    on_excess: Literal["BLOCK", "REVIEW"]
    source: Literal["preference", "measurement", "regression"]
    keep: str = Field(min_length=4, max_length=190)
    avoid: str = Field(min_length=4, max_length=190)
    repair: str = Field(min_length=4, max_length=230)
    good: Witness
    bad: Witness


class Edition(Record):
    schema_version: Literal[1]
    entries: list[Lesson] = Field(min_length=1, max_length=500)


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode()


def normalize(raw):
    return raw.replace(b"\r\n", b"\n")


def identify(raw):
    return sha256(normalize(raw)).hexdigest()


def acceptable(rule, value):
    return value <= rule.maximum


@lru_cache(maxsize=4)
def catalog(raw):
    document=json.loads(raw, object_pairs_hook=unique)
    book=Edition.model_validate(document)
    require(sha256(encode(document["entries"][:CORE_COUNT])).hexdigest() == CORE_SHA256,
            "missing or changed released lessons")
    ids, topics = set(), {}
    for r in book.entries:
        require(all(x == x.strip() and x.isprintable() for x in
                    (r.good.case, r.bad.case, r.keep, r.avoid, r.repair)), "invalid example text")
        require(r.id not in ids and r.metric in METRICS.get(r.group, set()), "duplicate or unknown lesson")
        require(acceptable(r, r.good.value) and not acceptable(r, r.bad.value)
                and r.good.case != r.bad.case, "counterexamples do not discriminate " + r.id)
        for other in topics.setdefault((r.group,r.metric), []):
            require(acceptable(r, other.good.value) and acceptable(other, r.good.value),
                    "invalidates a verified example")
        topics[r.group,r.metric].append(r)
        ids.add(r.id)
    return tuple(book.entries)


class State(TypedDict, total=False):
    evidence: list
    raw: bytes
    checks: tuple
    hits: dict
    level: str
    result: dict


def load_examples(state):
    return {"checks": catalog(state["raw"])}


def assess(state):
    hits = {}
    for group, metrics in state["evidence"]:
        require(group in METRICS and set(metrics) == METRICS[group], "missing or unknown " + group + " metric")
        for r in state["checks"]:
            if r.group != group:
                continue
            row = hits.setdefault(r.id, {"kept": 0, "rejected": 0})
            x = metrics[r.metric]
            if x is None:
                row["unknown"] = row.get("unknown",0)+1
                continue
            require(type(x) in (float, int) and 0 <= x < float("inf"), "invalid magnitude")
            row["kept" if acceptable(r,x) else "rejected"] += 1
    require(hits, "no applicable lessons")
    active = [r.on_excess for r in state["checks"] if hits.get(r.id,{}).get("rejected")]
    if any(item.get("unknown") for item in hits.values()):
        active.append("REVIEW")
    return {"hits":hits, "level":max(active or ["PASS"], key=LEVEL.get)}


def finish(state):
    hits = state["hits"]
    missed = [k for k,v in hits.items() if v["rejected"]]
    unknown = [k for k,v in hits.items() if v.get("unknown")]
    notes = {r.id:r.repair for r in state["checks"] if r.id in missed or r.id in unknown}
    return {"result":dict(decision=state["level"], production=False, revision=identify(state["raw"]),
                          keep=[k for k,v in hits.items() if v["kept"]], avoid=missed, unknown=unknown,
                          repair=notes, counts=hits)}


@lru_cache(maxsize=1)
def graph():
    g = StateGraph(State)
    g.add_node("examples",load_examples)
    g.add_node("measure",assess)
    g.add_edge(START,"examples")
    g.add_edge("examples","measure")
    outcomes={"PASS":"retain", "REVIEW":"check", "BLOCK":"stop"}
    for endpoint in outcomes.values():
        g.add_node(endpoint,finish)
        g.add_edge(endpoint,END)
    g.add_conditional_edges("measure", lambda s:s["level"],outcomes)
    return g.compile()


def apply(records, raw=None):
    if raw is None:
        raw=SOURCE.read_bytes()
    with tracing_context(enabled=False, parent=False):
        return graph().invoke({"evidence":records, "raw":normalize(raw)})["result"]


def excess(value, bound):
    if value is None or bound is None:
        return None
    return max(0,round(value-bound,9))


def star(case):
    """Only a specified multi-output supply has the independent-feed preference."""
    return (case["rule"] == "star" and case["role"] == "supply" and
            len({s.split(".")[0] for s in case["pins"]}) > 1)


def branch(case):
    limits=[x for x in (case.get("limit_mm"),case.get("ref_max")) if x is not None]
    inspect=case.get("inspection")
    shared=len(case["shared"])+len(case["cuts"])
    bare=inspect.get("bare") if inspect else None
    if bare:
        shared+=int(bool(bare["joined"]))+sum(bool(x) for x in bare["partial"].values())
    missing=(set(case["pins"])-{v for pins in bare["reached"].values() for v in pins}) if bare else set()
    return "branch",dict(width_excess=excess(max(case["widths"],default=None),min(limits,default=None)),
                         shared=shared, unsupported=len(missing) if bare else None,
                         inside_drill=len(inspect["bored"]) if inspect else None)


def protect(result, records):
    if result["decision"]=="INVALID" or not records:
        return result
    guard=apply(records)
    base=result["decision"]
    strict=max((base,guard["decision"]),key=lambda k:LEVEL.get(k,1))
    out=dict(result,decision=strict,production=False,experience=guard)
    if strict != base:
        out["reasons"]=list(result.get("reasons",[]))+["EXPERIENCE_"+k for k in guard["avoid"]+guard["unknown"]]
        out["path"]=list(result.get("path",[]))+["experience",strict.lower()]
        if "route_action" in out:
            out["route_action"]="REWORK" if strict=="BLOCK" else "HOLD"
    return out


class Meander(Record):
    """One row of ideal tangent circular turns with straight arms, millimetres."""
    kind: Literal["meander"]
    heights: list[float] = Field(min_length=1, max_length=200)
    radii: list[float] = Field(min_length=1, max_length=200)
    width: float = Field(gt=0)
    gap_min: float = Field(gt=0)
    available: float = Field(gt=0)
    extra: float = Field(gt=0)
    extra_tolerance: float = Field(ge=0)
    uniform_tolerance: float = Field(ge=0)


class Design(Record):
    kind: Literal["design"]
    moved_drills: int = Field(ge=0)
    changed_drill_sizes: int = Field(ge=0)
    changed_via_spans: int = Field(ge=0)
    changed_pads: int = Field(ge=0)
    changed_tracks: int = Field(ge=0)
    moved_parts: int = Field(ge=0)
    weakened_rules: int = Field(ge=0)
    unassigned: int = Field(ge=0)
    automatic: bool
    copied: bool
    early_reference: bool


class Closure(Record):
    kind: Literal["closure"]
    meets_limit: bool
    listed: bool
    refill_listed: bool
    strict: bool
    missing_contacts: int = Field(ge=0)


class View(Record):
    kind: Literal["view"]
    selected: str = Field(min_length=1)
    shown: str = Field(min_length=1)
    layer: int = Field(ge=1)
    displayed_layer: int = Field(ge=1)
    ambiguous: bool
    qualified: bool


def meander(d):
    pairs=list(zip(d.heights,d.radii,strict=True))
    require(all(r>0 and h>=2*r for h,r in pairs), "invalid circular turns")
    span=lambda values: max(values)-min(values)
    gap=2*min(d.radii)-d.width
    extra=sum(2*(h-2*r)+2*math.pi*r-4*r for h,r in pairs)
    spread=max(span(d.heights), 2*span(d.radii))
    scores=dict(height_excess=excess(max(d.heights),d.available),
                length_excess=excess(abs(extra-d.extra),d.extra_tolerance),
                uniform_excess=excess(spread,d.uniform_tolerance),
                height_span=round(span(d.heights),9),
                pitch_excess=excess(4*span(d.radii),d.uniform_tolerance),
                gap_deficit=excess(d.gap_min,gap))
    return scores,dict(added=round(extra,9),gap=round(gap,9),turns=len(pairs),
                       pitch_span=round(4*span(d.radii),9))


def ring_metrics(m):
    return ("ring",dict(copper_deficit=excess(m["copper_min"],m["copper"]),
                        hole_deficit=excess(m["drill_min"],m["drill_gap"]),
                        exposed=len(m["exposed"]),new_contacts=len(m["extra_contacts"])))


def evaluate_check(inputs):
    require(isinstance(inputs,dict),"measurement object required")
    k=inputs["kind"]
    info={}
    from .width_checks import SCREENS
    from .readback_checks import CHECKS
    from .repair_checks import REPAIR_CHECKS
    if isinstance(k, str) and k in REPAIR_CHECKS:
        metrics, info = REPAIR_CHECKS[k](inputs)
    elif isinstance(k,str) and k in CHECKS:
        metrics,info=CHECKS[k](inputs)
    elif k=="object_delta":
        from .object_delta import measure
        metrics,info=measure(inputs)
    elif k=="x16_return":
        from .package_check import ground
        metrics,info=ground(inputs)
    elif k=="x16_lane":
        from .package_check import lane
        metrics,info=lane(inputs)
    elif k=="fold_window":
        from .fold_window import measure
        metrics,info=measure(inputs)
    elif isinstance(k,str) and k in SCREENS:
        metrics,info=SCREENS[k](inputs)
    elif k=="fanout":
        from .fanout import measure
        metrics,info=measure(inputs)
    elif k=="span":
        from .sections import span
        metrics,info=span(inputs)
    elif k=="spacing":
        from .sections import spacing
        metrics,info=spacing(inputs)
    elif k=="profile":
        from .sections import profile
        metrics,info=profile(inputs)
    elif k=="width":
        from .sections import width
        metrics,info=width(inputs)
    elif k=="lane":
        from .sections import lane
        metrics,info=lane(inputs)
    elif k=="consequence":
        from .sections import consequence
        metrics,info=consequence(inputs)
    elif k=="meander":
        metrics,info=meander(Meander.model_validate(inputs))
    elif k=="design":
        d=Design.model_validate(inputs)
        locked=(d.moved_drills+d.changed_drill_sizes+d.changed_via_spans+
                d.changed_pads+d.changed_tracks+d.moved_parts)
        metrics=dict(locked_changes=locked,
                     outside_method=int(d.automatic or d.copied or d.early_reference),
                     weakened_rules=d.weakened_rules,unassigned=d.unassigned)
    elif k=="closure":
        c=Closure.model_validate(inputs)
        metrics=dict(residual=int(not c.strict or not c.meets_limit or c.listed or
                                  c.refill_listed or c.missing_contacts>0))
    elif k=="view":
        v=View.model_validate(inputs)
        metrics=dict(wrong_object=int(v.selected!=v.shown),stale_layer=int(v.layer!=v.displayed_layer),
                     overclaim=int(v.ambiguous and not v.qualified))
    else:
        raise ValueError("choose edge_role, marker_proof, guard_body, ink_window, locked_repair, pad_window, tune_receipt, island_receipt, drill_change, object_delta, x16_return, x16_lane, fold_window, pathlock, corridor, fold, cross_section, plane, neck, steps, spacing, consequence, lane, width, profile, span, fanout, meander, design, closure or view")
    return dict(apply([(k,metrics)]),measurement=info)


def find(term=""):
    raw=SOURCE.read_bytes()
    entries=catalog(normalize(raw))
    words=term.casefold().split()
    hits=[r.model_dump() for r in entries if all(
        w in encode(r.model_dump()).decode().casefold() for w in words)]
    return dict(decision="PASS",production=False,revision=identify(raw),
                total=len(entries),matches=len(hits),entries=hits)


def proposal(entry, result):
    values = (ring_metrics(entry) if entry["kind"]=="ring" else
              ("court",{"unverified":int(result["action"]!="NOMINAL")}))
    check=apply([values])
    out=dict(result,experience=check)
    if check["decision"]!="PASS" and out["action"]!="HOLD":
        out.update(action="HOLD",decision="BLOCK",size=None,
                   reasons=["EXPERIENCE_"+k for k in check["avoid"]+check["unknown"]],
                   path=result["path"]+["experience","hold"])
        out.pop("half",None)
    return out


def assess_plan(plan,raw):
    return dict(annuli=apply([ring_metrics(x["measured"]) for x in plan["candidates"]],raw),
                court=apply([("court",{"unverified":int(plan["envelope"]["action"]!="NOMINAL")})],raw))


def measured_board(doc,raw_book):
    """Reconcile the graph against both native runs, not just a total count."""
    checks=assess_plan(doc["plan"],raw_book)
    rows=doc["rows"]["F"]
    observations=[]
    for raw,row in zip(doc["raw"]["F"],rows,strict=True):
        facts,ref=row["facts"],row["refs"]
        kind=raw["type"]
        meets=False
        if kind=="annular_width":
            meets=facts["after"]>=facts["limit"]
        elif kind=="courtyards_overlap":
            meets=facts["after"]["gap"]>0
        elif kind=="via_dangling":
            meets=len(facts["connected"])>=2
        elif kind in ("hole_clearance","copper_edge_clearance"):
            meets=facts["after"]>=facts["limit"]
        else:
            raise ValueError("unsupported issue")
        observations.append(("closure",{"residual":int(not meets or bool(ref["S"] or ref["Z"]))}))
    return dict(checks,closure=apply(observations,raw_book))


def on_board(result,doc,sides=None):
    require(result["decision"]=="BLOCK" and result["production"] is False,"unverified board outcome")
    raw_book=SOURCE.read_bytes()
    lessons=measured_board(doc,raw_book)
    counts=lessons["closure"]["counts"]["MEASURE_FIRST"]
    initial=(result.get("drc") or result)["initial"]
    require(counts["kept"]==initial["resolved"] and counts["rejected"]==initial["held"],
            "outcome disagrees with issue review")
    for name,board in (sides or {}).items():
        selected={}
        for row in board["paths"].values():
            case=row["facts"]
            if star(case):
                check=apply([branch(case)],raw_book)
                if row["route_action"]=="KEEP":
                    require(check["decision"]=="PASS","regression in retained branch")
                selected[case["net"]]=check
        lessons[name]=selected
    return dict(result,experience=lessons)
