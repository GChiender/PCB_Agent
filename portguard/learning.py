"""Append one reviewed, scoped rule. The caller cannot choose a path or supply code."""
import json
import os
import re
import tempfile
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from .audit import require, unique
from .experience import SOURCE, METRICS, Lesson, apply, catalog, encode, identify, normalize


class Update(TypedDict, total=False):
    expected: str
    event: dict
    before: bytes
    after: bytes
    mode: str
    effect: dict
    result: dict


def stage(s):
    require(re.fullmatch("[0-9a-f]{64}",s["expected"] or ""), "expected revision required")
    old=normalize(SOURCE.read_bytes())
    rows=catalog(old)
    entry=Lesson.model_validate(s["event"])
    for prior in rows:
        if prior.id == entry.id:
            require(prior == entry,"ID already has different evidence")
            return dict(before=old, after=old, mode="unchanged")
        require(prior.model_dump(exclude={"id"}) != entry.model_dump(exclude={"id"}),
                "same evidence under another name")
    require(identify(old)==s["expected"], "stale lesson revision")
    data=json.loads(old,object_pairs_hook=unique)
    data["entries"].append(entry.model_dump())
    return dict(before=old, after=encode(data), mode="test")


def regress(s):
    # Check each witness against the new policy, including all previous positives.
    raw=s["after"]
    checks=catalog(raw)
    for r in checks:
        for example,expected in [(r.good,"keep"),(r.bad,"avoid")]:
            values=dict.fromkeys(METRICS[r.group],0)
            values[r.metric]=example.value
            result=apply([(r.group,values)],raw=raw)
            require(r.id in result[expected],"wrong decision for "+r.id)
            if expected=="keep":
                require(result["decision"]=="PASS","prior success rejected: "+r.id)
            else:
                require(result["decision"]!="PASS" and result["repair"].get(r.id)==r.repair,
                        "missing correction for "+r.id)
    # A new witness may only confirm an existing decision. Report the change
    # on that isolated adverse metric separately from the storage operation.
    last=checks[-1]
    values=dict.fromkeys(METRICS[last.group],0)
    values[last.metric]=last.bad.value
    record=[(last.group,values)]
    known=any(r.group==last.group for r in catalog(s["before"]))
    before=apply(record,raw=s["before"])["decision"] if known else None
    after=apply(record,raw=raw)["decision"]
    return {"mode":"save","effect":dict(before=before,after=after,changed=None if before is None else before!=after)}


def save(s):
    # One writer, one replace. A changed file or an uncleared lock needs inspection.
    dest=SOURCE
    lock=dest.with_suffix(".lock")
    with lock.open("xb"):
        pass
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="wb",dir=dest.parent,prefix=".lesson-",
                                         delete=False) as stream:
            temp=dest.parent/stream.name
            stream.write(s["after"])
            stream.flush()
            os.fsync(stream.fileno())
        require(temp.read_bytes()==s["after"],"staging mismatch")
        require(not dest.is_symlink() and normalize(dest.read_bytes())==s["before"],
                "lesson store changed, reread it")
        os.replace(temp,dest)
        require(dest.read_bytes()==s["after"],"lesson commit uncertain, inspect before continuing")
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
        lock.unlink()
    return {"mode":"saved"}


def report(s):
    current=normalize(SOURCE.read_bytes())
    require(current==s["after"],"concurrent edit, reread it")
    return {"result": dict(decision="PASS",production=False,changed=s["mode"]=="saved",
                           effect_on_bad=s.get("effect"),id=s["event"]["id"],total=len(catalog(current)),
                           previous=identify(s["before"]),revision=identify(current))}


def remember(event,expected):
    g=StateGraph(Update)
    for node in (stage,regress,save,report):
        g.add_node(node.__name__,node)
    g.add_edge(START,"stage")
    g.add_conditional_edges("stage",lambda s:s["mode"],{"unchanged":"report","test":"regress"})
    g.add_edge("regress","save")
    g.add_edge("save","report")
    g.add_edge("report",END)
    with tracing_context(enabled=False,parent=False):
        return g.compile().invoke(dict(event=event,expected=expected))["result"]
