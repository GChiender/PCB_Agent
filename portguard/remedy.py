"""Deterministic LangGraph decisions for the OrangeCrab repair envelope.

Measured JSON is evidence for review. The graph never emits routes, edits a board
or releases fabrication. Inspecting one diagnostic cannot change that verdict.
"""
from functools import lru_cache
from typing import Literal, TypedDict

from langsmith import tracing_context
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field


class Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Ring(Record):
    kind: Literal["ring"]
    key: str = Field(pattern=r"^v[1-9][0-9]*$")
    source: str = Field(min_length=1)
    net: int = Field(gt=0)
    fixed: bool
    layers: Literal[6]
    hole: Literal[0.15]
    diameter: Literal[0.28, 0.30]
    ring_min: Literal[0.10]
    copper_min: Literal[0.089]
    drill_min: Literal[0.25]
    edge_min: Literal[0.50]
    candidate: Literal[0.35]
    copper: float
    drill_gap: float
    edge: float
    extra_contacts: list[str]
    exposed: list[str]
    keepout: bool


class Court(Record):
    kind: Literal["court"]
    part: str
    body: list[float]
    half_lands: list[float]
    clearance: Literal[0.25]
    complete: bool


def court(s):
    r = s["record"]
    # TI TLV62569 Rev C, p.1 + DRL0006A outline. No fit to neighbor coordinates.
    supported = (r["part"] == "TLV62569DRLR" and r["body"] == [1.6,1.6] and
                 r["half_lands"] == [1.1,0.7] and r["complete"])
    return dict(path=s["path"]+["court"], reasons=[] if supported else ["NO_PACKAGE_EVIDENCE"])


def nominal(s):
    r=s["record"]
    half=[round(max(d/2,p)+r["clearance"], 3)
          for d,p in zip(r["body"],r["half_lands"],strict=True)]
    return {"verdict":dict(action="NOMINAL", decision="NOMINAL", half=half, production=False,
                           path=s["path"]+["nominal"], reasons=[])}


class Workflow(TypedDict, total=False):
    record: dict
    path: list[str]
    reasons: list[str]
    verdict: dict


def validate(s):
    obj = s["record"]
    if not isinstance(obj,dict):
        raise ValueError("one measured object required")
    r = (Court if obj.get("kind") == "court" else Ring).model_validate(obj)
    return {"record":r.model_dump(), "path":["validate"]}


def ring(s):
    r = s["record"]
    conditions = [
        (not r["fixed"], "LOCK"),
        (r["keepout"], "KEEPOUT"),
        (r["copper"] < r["copper_min"], "COPPER"),
        (r["drill_gap"] < r["drill_min"], "OTHER_DRILL"),
        (r["edge"] < r["edge_min"], "EDGE"),
        (r["extra_contacts"], "NEW_CONTACT"),
        (r["exposed"], "MASK"),
    ]
    return dict(path=s["path"]+["ring"], reasons=[label for bad,label in conditions if bad])


def terminal(name):
    def finish(s):
        proposal = name == "propose"
        return {"verdict":dict(action=name.upper(), decision="REVIEW" if proposal else "BLOCK",
                               production=False, reasons=s["reasons"], path=s["path"]+[name],
                               size=s["record"]["candidate"] if proposal else None)}
    return finish


@lru_cache(maxsize=1)
def repair_graph():
    g = StateGraph(Workflow)
    g.add_node("validate",validate)
    g.add_node("ring",ring)
    g.add_edge(START,"validate")
    g.add_node("court",court)
    g.add_node("nominal",nominal)
    g.add_edge("nominal",END)
    g.add_conditional_edges("validate", lambda s: s["record"]["kind"], ["ring","court"])
    g.add_conditional_edges("court", lambda s: "hold" if s["reasons"] else "nominal", ["hold","nominal"])
    g.add_conditional_edges("ring",lambda s: "hold" if s["reasons"] else "propose", ["hold","propose"])
    for end in ("hold","propose"):
        g.add_node(end, terminal(end))
        g.add_edge(end,END)
    return g.compile()


def evaluate(entry):
    with tracing_context(enabled=False, parent=False):
        return repair_graph().invoke({"record":entry})["verdict"]
