"""Executable split-path policy. No writes, routing or LLM calls."""
from functools import lru_cache
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Pin = Annotated[str, StringConstraints(pattern=r"^[^\s.]+\.[^\s]+$", max_length=140)]
Mm = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Cut(Evidence):
    via: Label
    lost: list[Label] = Field(min_length=1)


class Leg(Evidence):
    item: Label
    lost: list[Label] = Field(min_length=2)


RULES = {
    "signal": {"point", "star", "bus", "internal"},
    "supply": {"rail", "star", "internal"},
    "return": {"plane"},
    "differential": {"point", "internal"},
    "controlled": {"point", "internal"},
    "switch": {"internal"},
    "unused": {"open"},
}


class Case(Evidence):
    net: Label
    pins: list[Pin]
    expected: list[Pin]
    role: Literal["signal", "supply", "return", "differential", "controlled", "switch", "unused"]
    rule: Literal["point", "star", "rail", "plane", "open", "bus", "internal"]
    root: list[Pin]
    reach: bool
    complete: bool
    faults: list[Label]
    cuts: list[Cut]
    shared: list[Leg]
    planes: list[Label] = Field(default_factory=list)
    unknown: list[Label]
    widths: list[Mm]
    ref_max: Mm | None
    min_mm: Mm
    limit_mm: Mm | None = None

    @property
    def refs(self):
        return {x.split(".", 1)[0] for x in self.pins}

    @model_validator(mode="after")
    def valid(self):
        if self.rule not in RULES[self.role]:
            raise ValueError("rule does not match role")
        if self.rule == "internal":
            if self.expected:
                raise ValueError("internal net has external targets")
        elif not self.expected or not self.pins:
            raise ValueError("missing expected or measured interface")
        if self.limit_mm is not None and self.limit_mm < self.min_mm:
            raise ValueError("upper bound below design minimum")
        if {x.split(".", 1)[0] for x in self.root} & self.refs:
            raise ValueError("root cannot also be an outlet")
        if self.rule == "open" and len(set(self.pins)) != 1:
            raise ValueError("each documented open pin must stand alone")
        if self.rule == "bus" and len(self.refs) < 2:
            raise ValueError("a shared bus requires multiple outlets")
        for cut in self.cuts:
            if cut.via not in self.refs or not set(cut.lost) <= self.refs - {cut.via}:
                raise ValueError("impossible port removal")
        for leg in self.shared:
            if len(set(leg.lost)) < 2 or not set(leg.lost) <= self.refs:
                raise ValueError("impossible shared leg")
        return self


class State(TypedDict, total=False):
    raw: dict
    facts: Case
    path: list[str]
    reasons: list[str]
    issues: list[str]
    decision: str
    production: bool


HARD = {"PIN_MISMATCH", "DRC_FAULT", "OPEN_PATH", "MULTIPORT_SIGNAL", "PAD_CHAIN",
        "SHARED_LEG", "BELOW_MIN", "ABOVE_LIMIT", "UNUSED_COPPER", "SPLIT_DIFFERENTIAL"}


def step(s, name, *why):
    return {"path": s["path"] + [name], "reasons": s["reasons"] + list(why)}


def validate(s):
    try:
        c = Case.model_validate(s["raw"])
    except ValidationError as exc:
        errors = [".".join(map(str, x["loc"])) + " " + x["msg"]
                  for x in exc.errors(include_input=False, include_url=False)[:6]]
        return {"path": ["input"], "issues": errors, "reasons": ["BAD_INPUT"]}
    return {"facts": c, "path": ["input"], "reasons": [], "issues": []}


def terminals(s):
    c = s["facts"]
    why = []
    if set(c.expected) != set(c.pins):
        why.append("PIN_MISMATCH")
    if c.faults:
        why.append("DRC_FAULT")
    if not c.complete or c.unknown:
        why.append("INCOMPLETE")
    if not c.reach:
        why.append("OPEN_PATH")
    return step(s, "terminals", *why)


def route(s):
    c = s["facts"]
    if c.rule == "open":
        return "open"
    if c.rule == "plane":
        return "plane"
    if c.rule == "internal":
        return "internal"
    return "topology" if len(c.refs) > 1 else "single"


def branches(s):
    c = s["facts"]
    why = []
    if c.rule == "point":
        why.append("SPLIT_DIFFERENTIAL" if c.role == "differential" else "MULTIPORT_SIGNAL")
    if c.cuts:
        why.append("PAD_CHAIN")
    if c.shared:
        why.append("SHARED_LEG" if c.rule in ("star", "point") else "COMMON_COPPER")
    if c.planes:
        why.append("PLANE_DEPENDENCY")
    if c.rule == "bus":
        why.append("BUS_CHECK")
    return step(s, "topology", *why)


def direct(s, path):
    c = s["facts"]
    why = ["PLANE_DEPENDENCY"] if c.planes and c.rule != "open" else []
    return step(s, path, *why)


def width(s):
    c = s["facts"]
    why = []
    if c.rule == "open":
        if c.widths or c.root or c.planes:
            why.append("UNUSED_COPPER")
    else:
        if c.rule not in ("internal", "plane") and not c.root:
            why.append("NO_ROOT")
        if not c.widths and c.rule != "plane":
            why.append("NO_TRACK")
        if c.widths:
            if min(c.widths) < c.min_mm:
                why.append("BELOW_MIN")
            if c.limit_mm is not None and max(c.widths) > c.limit_mm:
                why.append("ABOVE_LIMIT")
            if c.ref_max is not None and max(c.widths) > c.ref_max:
                why.append("OVER_REFERENCE")
            if c.ref_max is None and c.limit_mm is None:
                why.append("NO_WIDTH_DATA")
    return step(s, "width", *why)


def checks(s):
    role = s["facts"].role
    checks = {"supply": "POWER_CHECK", "switch": "LOOP_CHECK", "return": "RETURN_CHECK",
              "differential": "PAIR_CHECK", "controlled": "TIMING_CHECK"}
    return step(s, "electrical", *([checks[role]] if role in checks else []))


def verdict(s):
    if HARD.intersection(s["reasons"]):
        return "block"
    return "review" if s["reasons"] else "accept"


def finish(name, code):
    def close(s):
        return {**step(s, name), "decision": code, "production": False}
    return close


@lru_cache(maxsize=1)
def workflow():
    graph = StateGraph(State)
    graph.add_node("input", validate)
    graph.add_edge(START, "input")
    graph.add_node("terminals", terminals)
    graph.add_conditional_edges("input", lambda s: "invalid" if s["issues"] else "terminals",
                                ["invalid", "terminals"])
    graph.add_node("topology", branches)
    for name in ["open", "plane", "internal", "single"]:
        graph.add_node(name, lambda s, n=name: direct(s, n))
    kinds = ["open", "plane", "internal", "single", "topology"]
    graph.add_conditional_edges("terminals", route, kinds)
    graph.add_node("width", width)
    for kind in kinds:
        graph.add_edge(kind, "width")
    graph.add_node("electrical", checks)
    graph.add_edge("width", "electrical")
    for name, code in [("block", "BLOCK"), ("review", "REVIEW"), ("accept", "PASS"),
                       ("invalid", "INVALID")]:
        graph.add_node(name, finish(name, code))
        graph.add_edge(name, END)
    graph.add_conditional_edges("electrical", verdict, ["block", "review", "accept"])
    return graph.compile()


def decide(case):
    # Evidence may contain unpublished board information, even in a traced parent process.
    with tracing_context(enabled=False, parent=False):
        if isinstance(case, dict) and "inspection" in case:
            from .revision import evaluate
            return evaluate(case)
        result = workflow().invoke({"raw": case}, config={"recursion_limit": 12})
    return {k: result[k] for k in ("path", "decision", "reasons", "issues", "production")}


def diagram():
    graph = workflow().get_graph()
    return {"nodes": list(graph.nodes), "edges": [[e.source, e.target] for e in graph.edges]}
