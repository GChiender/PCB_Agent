"""Paired decisions for S44. A case is one observation with two preserved branches."""

from hashlib import sha256
import json
from urllib.parse import urlsplit

from .. import flow, reference as ref, search as cards, verdict
from ..geometry import require
from .index import build as build, memory as memory, open_index as open_index, search as search

HERE = ref.HERE / "cases"
DATA = "20f917b5c1ed75d6e41d84a507cba12792bce84c0d0efe49251cef2cff9a8df3"
SUPPORT = "52c97fbbbd6f87f85577c8528fdd8af1578a7f3f9a221380a87a22f341ead441"
KINDS = {"observed": "实测问题", "control": "对照试验", "inference": "易错推断"}
EDGES = {
    "start": ("observe",),
    "observe": ("wrong", "correct", "missing"),
    "missing": ("stop",),
    "wrong": ("repair",),
    "repair": ("verify", "stop"),
    "verify": ("correct", "stop"),
    "correct": ("stop",),
    "stop": (),
}
# One decision can need more than one independent check. Keep the history in order.
LINKS = {
    "ISOLATE_SHORTS": ["C030", "C029"],
    "MOVE_PAIR": ["C035", "C038"],
    "REINFORCE_RETURN": ["C047", "C046"],
    "RESPACE_PCIE": ["C048", "C049"],
    "RESIZE_CONTROL": ["C050", "C051"],
    "BALANCE_CONTROL": ["C052", "C051"],
    "REMOVE_POINT_CONTACTS": ["C053", "C054"],
    "VERIFY_LAYER_RINGS": ["C062", "C063"],
    "REVIEW_DRILL_DEPTH": ["C086", "C036", "C060", "C068"],
}


def validate(rows):
    ids = {f"C{n:03}" for n in range(1, 101)}
    require(len(rows) == len(ids) and {c["id"] for c in rows} == ids, "missing or duplicate case")
    for c in rows:
        key = c["id"]
        n = int(key[1:])
        require(c["card"] == (f"ICE{n:02}" if n <= 89 else None), "case and note differ")
        require(c["kind"] in KINDS and c["stage"].strip(), "unknown source or stage")
        for field in ("wrong", "right", "title", "cause", "repair", "test", "limit", "tags", "evidence"):
            require(isinstance(c.get(field), str) and c[field].strip(), key + " missing " + field)
        require(c["wrong"].strip() != c["right"].strip(), "identical alternatives")
        neighbors = c["related"]
        require(
            neighbors and len(neighbors) == len(set(neighbors)) and set(neighbors) <= ids - {key},
            "invalid links",
        )
        require(c["refs"], "missing source")
        for r in c["refs"]:
            u = urlsplit(r["url"])
            require(r["label"] and r.get("source"), "missing reference name")
            if r["kind"] == "lab":
                require(u.path.startswith("../ice44/") and not (u.scheme or u.netloc), "foreign path")
                path = ref.HERE / u.path[len("../ice44/") :]
                require(path.resolve() == path and path.is_file(), "missing local source")
            else:
                require(
                    r["kind"] in ("doc", "video")
                    and u.scheme == "https"
                    and u.hostname
                    and not (u.username or u.password),
                    "bad source",
                )
    return {c["id"]: c for c in rows}


def load():
    path = HERE / "scenarios.json"
    require(path.resolve() == path and ref.digest(path) == DATA, "case file differs")
    rows = json.loads(path.read_bytes())
    notes = {n["id"]: n for n in cards.notes()}
    require({r["card"] for r in rows if r["card"]} == set(notes), "incomplete note coverage")
    extra = sorted({name for r in rows for name in r.get("proof", [])})
    hashes = []
    for name in extra:
        evidence = ref.HERE / "evidence" / (name + ".json")
        require(evidence.resolve() == evidence, "unregistered path")
        hashes.append(f"{ref.digest(evidence)}  {name}\n")
    require(sha256("".join(hashes).encode()).hexdigest() == SUPPORT, "edited supplementary evidence")
    for row in rows:
        if row["card"]:
            note = notes[row["card"]]
            row.update(
                title=note["title"],
                evidence=note["evidence"],
                refs=note["refs"],
                tags=row["tags"] + " " + note["tags"],
            )
        else:
            row["refs"] = [
                dict(source=k, kind="lab", label="复核记录 · " + k, url=f"../ice44/evidence/{k}.json")
                for k in row.pop("proof")
            ]
        row["incoming"] = [other["id"] for other in rows if row["id"] in other["related"]]
    return validate(rows)


def decide(bank, key, branch, retest=None, engine="auto"):
    require(key in bank and branch in ("wrong", "right", "unknown"), "unknown case or observation")
    require(retest is None or (branch == "wrong" and retest in ("matched", "failed")), "invalid recheck")
    c = bank[key]

    def advance(stage, state):
        report = dict(state["report"], steps=state["report"]["steps"] + [stage])
        route = EDGES[stage][0] if EDGES[stage] else "end"
        if stage == "start":
            report.update(
                scenario=c,
                branch=branch,
                retest=retest,
                signoff=False,
                scope="after-submission",
                claim="PRACTICE_ONLY",
                status="HOLD",
            )
        elif stage == "observe":
            route = {"wrong": "wrong", "right": "correct", "unknown": "missing"}[branch]
        elif stage == "wrong":
            report.update(status="REWORK", reason=c["cause"])
        elif stage == "repair":
            report.update(action_required=c["repair"], verify=c["test"])
            route = "verify" if retest else "stop"
        elif stage == "verify":
            route = "correct" if retest == "matched" else "stop"
            if retest == "failed":
                report["action_required"] = "保留失败副本，退回重查。" + c["repair"]
        elif stage == "missing":
            report.update(action_required="先核原件、版本和测量依据。" + c["test"])
        elif stage == "correct":
            report.update(status="REVIEW", action_required=c["right"], verify=c["test"])
        elif stage == "stop":
            report.update(limit=c["limit"])
        require(route in EDGES[stage] or (stage == "stop" and route == "end"), "invalid transition")
        return flow.State(route=route, report=report)

    return flow.drive("cases", flow.select(engine), EDGES, advance, 12)


def replay(bank, through=12):
    """Replay the frozen DRC, preserving equal counts without assuming equal geometry."""
    require(type(through) is int and 4 <= through <= 12, "revision out of range")
    verdict.seal(ref.HERE)
    history = []
    for n in range(4, through + 1):
        record = verdict.inspect(ref.HERE, n, history)
        ids = LINKS[record["decision"]]
        require(all(k in bank for k in ids), "no case for revision")
        record.update(
            cases=ids,
            delta=(record["total"] - history[-1]["total"]) if history else None,
            correction=bank[ids[0]]["repair"],
            recheck=bank[ids[0]]["test"],
        )
        history.append(record)
    return dict(
        history=history,
        scope="after-submission",
        signoff=False,
        release="BLOCKED",
        status="HOLD" if through == 12 else "REWORK",
        claim="HISTORICAL_EVIDENCE_ONLY",
    )
