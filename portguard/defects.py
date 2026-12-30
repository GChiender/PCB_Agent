"""Re-evaluate the exact OrangeCrab comparison, offline.

The versioned receipt covers every native row, including multiplicity. A
missing marker is never proof of a repair. Nothing here invokes a model or
writes a KiCad file. Export is used when assembling the single-page view.
"""
from collections import Counter, defaultdict, deque
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import TypedDict

from langsmith import tracing_context
from langgraph.graph import START, END, StateGraph

from .annuli import BOARD, PROJECT, SOURCE, ORIGIN
from .audit import require, unique
from .remedy import evaluate

DATA_PIN = "2d4392d9ceb33e7d2ece5951a55744e423a1f27f4896edf85383e01a5b81a061"
CANDIDATE = "2f5a82c17a49472d8c82e4bc13948334b90656c9f12bb006cfe61aeefe1f0f5c"
REFILL = "7483d4071cc42bd2bf80860174320184a148e63597f0178f0ece1e200e484925"
PROFILE = "7dfe63ed291c8d03b9950e66c09a1b8539491fe2eb71a59b74978a0e144555d5"
MARK = b'<script type="application/json" id="drcEvidence">'
PREFIX = {"F": BOARD, "B": BOARD, "K": BOARD, "O": ORIGIN, "N": ORIGIN,
          "R": ORIGIN, "S": CANDIDATE, "Z": REFILL, "M": CANDIDATE}


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode()


def read_receipt(page):
    data = page.read_bytes().replace(b"\r\n", b"\n")
    pin = Path(__file__).with_name("revision.sha256").read_text("ascii").strip()
    require(sha256(data).hexdigest() == pin, "wrong page")
    require(data.count(MARK) == 1, "missing DRC ledger")
    value, close, _ = data.split(MARK, 1)[1].partition(b"</script>")
    require(close, "incomplete ledger")
    return json.loads(value, object_pairs_hook=unique)


def fingerprint(row):
    # Import UUID and diagnostic order are not stable across 5.x/9.x.
    objects = sorted((v["description"], v["pos"]["x"], v["pos"]["y"])
                     for v in row["items"] if not v["description"].startswith("Rule Area on "))
    return row["type"], row["severity"], row["description"], tuple(objects)


def match(left, right):
    buckets = defaultdict(deque)
    for i, row in enumerate(right, 1):
        buckets[fingerprint(row)].append(i)
    for row in left:
        q = buckets[fingerprint(row)]
        yield q.popleft() if q else 0


class Audit(TypedDict, total=False):
    receipt: dict
    selected: str
    path: list
    actions: dict
    physical: dict
    rows: dict
    summary: dict


def inputs(state):
    doc = state["receipt"]
    require(sha256(canonical(doc)).hexdigest() == DATA_PIN, "unverified receipt")
    require(doc["version"] == "9.0.9" and doc["schema"] == 1, "unsupported capture")
    raw, reports = doc["raw"], doc["reports"]
    require(set(raw) == set(reports) == set(PREFIX) | {"A"}, "missing control")
    for tag, rows in raw.items():
        report = reports[tag]
        severity = Counter(v["severity"] for v in rows)
        require(report["types"] == Counter(v["type"] for v in rows) and
                severity == {"error": report["errors"], "warning": report["warnings"]} and
                report["unc"] == 0 and report["code"] == 5, "incomplete native report")
        if tag == "A":
            require(report["project"] == SOURCE, "archive provenance")
        else:
            require(report["project"] == PROJECT and report["board"] == PREFIX[tag],
                    "unexpected project or board")
            require(report["profile"] == (PROFILE if tag in "KMN" else None), "changed strict rules")
    for side in "FSZ":
        evidence = doc["rows"][side]
        require(len(raw[side]) == len(evidence), "missing row")
        for other, rows in raw.items():
            require([r["refs"][other] for r in evidence] == list(match(raw[side], rows)),
                    "incorrect cross-reference")
    return {"path": ["inputs"]}


def invariants(state):
    doc = state["receipt"]
    lock, trial = doc["proof"]["lock"], doc["proof"]["trial"]
    require((lock["tracks"], lock["vias"], lock["pads"], lock["drills"],
             lock["footprints"], lock["filled"]) == (3285, 441, 1097, 512, 163, 35),
            "changed geometry")
    require(not trial["changes"] and not trial["baseline"] and trial["nets"] == 170 and
            trial["trials"] == 3761 and trial["proofs"][0] == trial["proofs"][1] and
            trial["boards"] == [BOARD, CANDIDATE] and lock["native"] == {"91": 24, "107": 33},
            "connectivity not verified")
    return {"path": state["path"] + ["invariants"],
            "physical": dict(lock, unchanged_cuts=trial["trials"])}


def remedy(state):
    doc = state["receipt"]
    plan = doc["plan"]
    require(plan["engine"] == "langgraph" and plan["source"] == BOARD and
            plan["checks"]["openings"] == state["physical"]["openings"] == 967, "missing mask test")
    rows = doc["rings"]
    actions, edits = {}, {}
    for p, (name, before, after, drill, _) in zip(plan["candidates"], rows, strict=True):
        m = p["measured"]
        verdict = evaluate(m)
        require((m["key"], m["diameter"], m["hole"], m["source"]) == (name, before, drill, BOARD)
                and verdict == p["verdict"] and name not in actions, "proposal or geometry mismatch")
        require(m["extra_contacts"] == p["proof"]["unresolved"] and
                m["exposed"] == p["proof"]["new_openings"], "missing mask or contact evidence")
        if verdict["action"] == "PROPOSE":
            require(after == verdict["size"] and (round((after-drill)/2, 6) >= m["ring_min"]),
                    "failed ring repair")
            edits[p["uid"]] = [before, after]
        else:
            require(verdict["action"] == "HOLD" and after == before, "changed held via")
        actions[name] = verdict
    require(len(actions) == 441 and edits == doc["proof"]["edits"], "edits differ from plan")
    envelope = evaluate(dict(kind="court", part="TLV62569DRLR", body=[1.6,1.6],
                             half_lands=[1.1,.7], clearance=.25, complete=True))
    require(envelope == plan["envelope"] and envelope["half"] == [1.35,1.05] and
            {p["ref"] for p in doc["courts"].values()} == {"U1","U2","U7"}, "courtyard scope")
    return {"path": state["path"] + ["remedy"], "actions": actions,
            "physical": dict(state["physical"], rings_fixed=len(edits),
                             rings_held=len(actions)-len(edits))}


def classify(tag, number, native, row, actions):
    facts, ref = row["facts"], row["refs"]
    typ = native["type"]
    origin = "EXACT" if ref["O"] else facts.get("comparison", "SAME_GEOMETRY")
    reasons = []
    change = None
    if typ == "annular_width":
        recommendation = actions[facts["keys"][0]]
        require(facts["before"] == facts["original"] < facts["limit"], "wrong original ring")
        if recommendation["action"] == "PROPOSE":
            require(facts["after"] >= facts["limit"], "undersize")
            change = "ANNULUS"
        else:
            require(facts["after"] == facts["before"], "annulus drift")
            reasons = recommendation["reasons"]
    elif typ == "courtyards_overlap":
        a = facts["after"]
        require(facts["before"] == facts["original"], "courtyard control")
        if a["gap"] > 0 and not a["overlap"] and not a["shared"]:
            require(set(facts["keys"]) == {"U7", "R38"}, "unsupported envelope change")
            change = "COURTYARD"
        else:
            reasons = ["CONTACT" if a["shared"] else "ASSEMBLY"]
    elif typ in ("hole_clearance", "copper_edge_clearance"):
        require(facts["before"] == facts["after"] < facts["limit"], "unverified distance")
        if typ == "hole_clearance":
            require(not ref["O"] or facts["comparison"] == "SAME_PAIR", "false physical match")
            require(facts["witnesses"] and all(
                w["layers"] == facts["layers"] and abs(w["mm"]-facts["after"]) <= 1e-7 and
                bool(w["pair"]) == (facts["comparison"] == "SAME_PAIR")
                for w in facts["witnesses"]), "inconsistent drill directions")
            reasons = [{"v": "VIA", "t": "TRACE", "p": "PAD"}[facts["keys"][1][0]]]
        else:
            reasons = ["OUTLINE"]
    elif typ == "via_dangling":
        require(facts["connected"] == facts["original_layers"] == [1], "unknown termination")
        reasons = ["ONE_LAYER"]
    else:
        raise ValueError("unclassified DRC type")
    if change:
        require(tag == "F" and not ref["S"] and not ref["Z"] and not ref["M"], "still reported")
    require(bool(reasons) != bool(change), "uncertain row")
    return dict(id=f"{tag}{number:03d}", origin=origin, type=typ, change=change, reasons=reasons,
                status="RESOLVED" if change else "HOLD", relisted=bool(ref["S"]))


def reconcile(state):
    doc = state["receipt"]
    rows = {t: [classify(t, i, native, ev, state["actions"])
                for i, (native, ev) in enumerate(zip(doc["raw"][t], doc["rows"][t], strict=True), 1)]
            for t in "FSZ"}
    resolved = Counter(x["change"] for x in rows["F"] if x["change"])
    for side in "SZ":
        require(all(x["status"] == "HOLD" for x in rows[side]), "open item marked fixed")
        require(doc["reports"][side]["types"]["annular_width"] == state["physical"]["rings_held"],
                "missing annulus markers")
    require(state["physical"]["rings_fixed"] >= resolved["ANNULUS"], "unverified fixes")
    return {"path": state["path"] + ["reconcile"], "rows": rows}


def withhold(state):
    doc, rows = state["receipt"], state["rows"]["F"]
    def counts(side):
        r = doc["reports"][side]
        return dict(errors=r["errors"], warnings=r["warnings"], unconnected=r["unc"])
    source = Counter(q["origin"] for q in rows)
    changes = Counter(q["change"] for q in rows if q["change"])
    initial = dict(counts("F"), exact=source["EXACT"], origin=dict(source), fixes=dict(changes),
                   resolved=sum(changes.values()), held=len(rows)-sum(changes.values()),
                   not_relisted=sum(q["status"] == "HOLD" and not q["relisted"] for q in rows))
    # The comparison never confers production approval, even for one repaired marker.
    result = dict(initial=initial, strict=counts("S"), original=counts("O"), refill=counts("Z"),
                  physical=state["physical"], decision="BLOCK", production=False,
                  path=state["path"] + ["withhold"])
    name = state.get("selected")
    if name:
        side, i = name[0], int(name[1:])-1
        result["item"] = {**state["rows"][side][i], **doc["rows"][side][i],
                          "native": doc["raw"][side][i]}
    return {"summary": result}


@lru_cache(maxsize=1)
def audit_graph():
    g = StateGraph(Audit)
    last = START
    for step in (inputs, invariants, remedy, reconcile, withhold):
        g.add_node(step.__name__, step)
        g.add_edge(last, step.__name__)
        last = step.__name__
    g.add_edge(last, END)
    return g.compile()


def review(doc, item=None):
    if item is not None:
        require(re.fullmatch(r"[FSZ][0-9]{3}", item) and
                1 <= int(item[1:]) <= len(doc["raw"][item[0]]), "expected F001, S001 or Z001 in range")
    with tracing_context(enabled=False, parent=False):
        return audit_graph().invoke({"receipt": doc, "selected": item})


def replay(page, item=None):
    from .experience import on_board
    doc=read_receipt(page)
    return on_board(review(doc,item)["summary"],doc)
