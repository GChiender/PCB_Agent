"""Post-freeze, revision-aware LangGraph checks. All dimensions are in millimetres."""
from functools import lru_cache
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import Field, ValidationError, model_validator

from .flow import (Case, Evidence, HARD, Label, Mm, Pin, branches, checks, direct,
                   route, step, terminals, width)

Count = Annotated[int, Field(ge=0)]
Positive = Annotated[int, Field(gt=0)]
Distance = Annotated[float, Field(allow_inf_nan=False)]
Length = Annotated[float, Field(ge=0, allow_inf_nan=False)]
# This post-freeze exercise requests two explicit, distinct track paths, even
# though the common power zones are intentionally left in the physical design.
ASSIGNMENT = {"U5.2": ["J5.2"], "U5.3": ["J1.1"]}
LANDS = {"J1.1": 4, "J5.2": 1}


class Bare(Evidence):
    pads: dict[Pin, Positive]
    reached: dict[Pin, list[Pin]]
    partial: dict[Pin, list[Pin]]
    joined: list[list[Pin]]
    tracks: dict[Pin, list[Label]]
    vias: dict[Pin, list[Label]]


class Rail(Evidence):
    copper: Distance
    drill: Distance
    edge: Distance


class Study(Evidence):
    total: Length
    vias: Count
    length: Mm | None = None
    reference: Mm | None = None
    drawn_length: Mm | None = None
    drawn_reference: Mm | None = None
    stub: Length | None = None
    outside: Length | None = None
    other: Length | None = None
    skew: Length | None = None
    ref_skew: Length | None = None
    pair_gap: Distance | None = None
    ground: Length | None = None
    far_return: Length | None = None
    plane_layers: Count | None = None


class Inspection(Evidence):
    errors: dict[Label, Positive]
    warnings: dict[Label, Positive]
    drill_pairs: Count
    stroke_faults: dict[Label, Positive]
    annuli: Count
    bored: list[Label]
    bare: Bare | None
    plane_loss: dict[Label, list[Pin]]
    rail: Rail | None
    study: Study | None


class Revision(Case):
    inspection: Inspection

    @model_validator(mode="after")
    def consistent(self):
        i = self.inspection
        def distinct(items):
            return len(items) == len(set(items))

        for values in (self.root, self.pins, self.expected, self.planes, i.bored, *i.plane_loss.values()):
            if not distinct(values):
                raise ValueError("repeated physical evidence key")
        if set(self.planes) != {k for k, v in i.plane_loss.items() if set(v) == set(self.pins)}:
            raise ValueError("plane-removal measurements disagree")
        if any(v > i.errors.get(k, 0) + i.warnings.get(k, 0) for k, v in i.stroke_faults.items()):
            raise ValueError("stroke reports exceed net totals")
        if self.net == "VBATT":
            if (self.role != "supply" or self.rule != "star" or set(self.root) != set(ASSIGNMENT)
                    or set(self.expected) != set(LANDS) or self.ref_max != .2
                    or self.min_mm != .0889 or not i.study or not i.rail or not i.bare or i.bare.pads != LANDS):
                raise ValueError("VBATT profile mismatch")
        elif i.rail:
            raise ValueError("misplaced battery measurements")
        if self.rule == "star" and len(self.refs) > 1 and not i.bare:
            raise ValueError("star missing copper-only test")
        if any(not v or not set(v) <= set(self.pins) for v in i.plane_loss.values()):
            raise ValueError("unknown affected pin")
        b = i.bare
        if b:
            if set(b.pads) != set(self.pins) or any(set(d) != set(self.root)
                    for d in (b.reached, b.partial, b.tracks, b.vias)):
                raise ValueError("incomplete copper-only inventory")
            for root in self.root:
                if not all(distinct(d[root]) for d in (b.reached, b.partial, b.tracks, b.vias)):
                    raise ValueError("repeated branch evidence key")
                if set(i.bored) & set(b.tracks[root]):
                    raise ValueError("erased segment counted as a copper contact")
                full, partial = set(b.reached[root]), set(b.partial[root])
                if full & partial or not (full | partial) <= set(self.pins):
                    raise ValueError("inconsistent readback")
            if any(len(pair) != 2 or len(set(pair)) != 2 or not set(pair) <= set(self.root) for pair in b.joined):
                raise ValueError("unknown common root")
        return self


class State(TypedDict, total=False):
    raw: dict
    facts: Revision
    path: list[str]
    reasons: list[str]
    issues: list[str]
    decision: str
    production: bool
    route_action: str


def validate(s):
    try:
        c = Revision.model_validate(s["raw"])
    except ValidationError as exc:
        desc = [".".join(map(str, e["loc"])) + " " + e["msg"]
                for e in exc.errors(include_input=False, include_url=False)[:6]]
        return dict(path=["input"], reasons=["BAD_INPUT"], issues=desc)
    return dict(facts=c, path=["input"], reasons=[], issues=[])


def manufacturing(s):
    i = s["facts"].inspection
    flags = [(i.errors, "DRC_ERROR"), (i.warnings, "DRC_WARNING"),
             (i.annuli, "ANNULUS"), (i.drill_pairs, "DRILL_PAIR")]
    if i.stroke_faults:
        flags.append((True, "STROKE_FAULT"))
    if i.bored:
        flags.append((True, "NO_COPPER"))
    return step(s, "fabrication", *[code for active, code in flags if active])


def no_zones(s):
    c = s["facts"]
    i = c.inspection
    b = i.bare
    why = []
    if i.plane_loss:
        why.append("SINGLE_PLANE_LOSS")
    if any(b.partial.values()):
        why.append("PARTIAL_LAND")
    if set(c.pins) - {p for pins in b.reached.values() for p in pins}:
        why.append("PLANE_ONLY")
    if c.net == "VBATT":
        up, down = ASSIGNMENT
        if b.reached != ASSIGNMENT:
            why.append("WRONG_OUTLET")
        if b.joined or any(set(d[up]) & set(d[down]) for d in (b.tracks, b.vias)):
            why.append("BRANCH_CONTACT")
        if not all(b.tracks.values()) or not all(b.vias.values()):
            why.append("MISSING_BRANCH")
        traced = set().union(*b.tracks.values())
        used = set().union(*b.vias.values())
        if len(traced) != len(c.widths) or len(used) != i.study.vias:
            why.append("UNACCOUNTED_OBJECT")
    return step(s, "no_zones", *why)


def rail(s):
    c = s["facts"]
    r = c.inspection.rail
    flags = [(any(w > c.ref_max for w in c.widths), "RAIL_WIDTH"),
             (r.drill < .25, "RAIL_HOLE"), (r.copper < .0889, "RAIL_GAP"), (r.edge < .5, "RAIL_EDGE")]
    return step(s, "battery", *[code for bad, code in flags if bad])


def electrical(s):
    c = s["facts"]
    m = c.inspection.study
    flags = []
    if c.expected and c.role in {"return", "supply", "controlled", "differential"} and not m:
        flags.append("MISSING_STUDY")
    if m:
        if c.role in {"controlled", "differential"}:
            if not m.length or not m.reference or m.outside is None:
                flags.append("MISSING_STUDY")
            elif m.length != m.reference:
                flags.append("TIMING_DELTA")
            if ((m.drawn_length is not None and m.length != m.drawn_length)
                    or (m.drawn_reference is not None and m.reference != m.drawn_reference)):
                flags.append("VOID_PROJECTION")
            if m.stub:
                flags.append("STUB")
            if m.outside:
                flags.append("RETURN_GAP")
            if m.other:
                flags.append("UNKNOWN_REFERENCE")
        if c.role == "differential":
            if None in (m.skew, m.ref_skew, m.pair_gap):
                flags.append("MISSING_PAIR")
            elif m.skew > m.ref_skew:
                flags.append("PAIR_SKEW")
            if m.pair_gap is not None and m.pair_gap < 0:
                flags.append("PAIR_CONTACT")
        if c.role == "supply" and m.plane_layers:
            flags.append("SHARED_SUPPLY")
        if c.role == "return" and not m.ground:
            flags.append("RETURN_UNMEASURED")
    result = checks(s)
    result["reasons"] = list(dict.fromkeys(result["reasons"] + flags))
    return result


ROUTE = {"STROKE_FAULT", "UNACCOUNTED_OBJECT", "NO_COPPER", "PLANE_ONLY", "PARTIAL_LAND", "WRONG_OUTLET", "BRANCH_CONTACT", "MISSING_BRANCH",
         "SINGLE_PLANE_LOSS", "RAIL_WIDTH", "RAIL_HOLE", "RAIL_GAP", "RAIL_EDGE",
         "INCOMPLETE", "NO_ROOT", "NO_TRACK"} | HARD
STOP = HARD | {"STROKE_FAULT", "DRC_ERROR", "ANNULUS", "DRILL_PAIR", "PAIR_CONTACT", "PARTIAL_LAND"}


def outcome(s):
    reasons = set(s["reasons"])
    if s["facts"].net == "VBATT" and ROUTE & reasons:
        return "rework"
    if STOP & reasons:
        return "block"
    return "review" if reasons else "accept"


def finish(node, decision):
    def close(s):
        action = "OBSERVE"
        if node == "invalid":
            action = "HOLD"
        elif s["facts"].net == "VBATT":
            action = "REWORK" if node == "rework" else "KEEP"
        return {**step(s, node), "decision":decision, "route_action":action, "production":False}
    return close


@lru_cache(maxsize=1)
def detailed_graph():
    g = StateGraph(State)
    for name, fn in [("input",validate), ("terminals",terminals), ("topology",branches),
                     ("fabrication",manufacturing), ("no_zones",no_zones), ("width",width),
                     ("battery",rail), ("electrical",electrical)]:
        g.add_node(name,fn)
    kinds = ["open","plane","internal","single"]
    for name in kinds:
        g.add_node(name,lambda s, n=name: direct(s,n))
    g.add_edge(START,"input")
    g.add_conditional_edges("input",lambda s: "invalid" if s["issues"] else "terminals",
                            ["invalid","terminals"])
    g.add_conditional_edges("terminals",route,[*kinds,"topology"])
    for name in [*kinds,"topology"]:
        g.add_edge(name,"fabrication")
    g.add_conditional_edges("fabrication",lambda s: "no_zones" if s["facts"].inspection.bare
                            else "width", ["no_zones","width"])
    g.add_edge("no_zones","width")
    g.add_conditional_edges("width",lambda s: "battery" if s["facts"].net == "VBATT"
                            else "electrical",["battery","electrical"])
    g.add_edge("battery","electrical")
    g.add_conditional_edges("electrical",outcome,["rework","block","review","accept"])
    for name, code in [("rework","BLOCK"), ("block","BLOCK"), ("review","REVIEW"),
                       ("accept","PASS"), ("invalid","INVALID")]:
        g.add_node(name,finish(name,code))
        g.add_edge(name,END)
    return g.compile()


def evaluate(case):
    result = detailed_graph().invoke({"raw":case},config={"recursion_limit":16})
    return {k:result[k] for k in ("path","decision","reasons","issues","route_action","production")}


def diagram():
    graph = detailed_graph().get_graph()
    return {"nodes":list(graph.nodes), "edges":sorted([e.source,e.target] for e in graph.edges)}
