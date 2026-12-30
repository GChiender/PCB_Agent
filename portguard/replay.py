"""Re-evaluate the sealed facts in an offline report. Never execute HTML or load a PCB."""
from collections import Counter
import hashlib
import json
from pathlib import Path

from . import POLICY_SHA256, approved_policy
from .flow import decide, diagram

HERE = Path(__file__).resolve().parent
START = '<script type="application/json" id="portEvidence">'
END = '</script>'


def check(ok, name):
    if not ok:
        raise ValueError("inconsistent evidence: " + name)


def verify(data):
    check(data["schema"] == 1 and data["engine"] == "langgraph", "schema")
    graph = diagram()
    check(graph["nodes"] == data["graph"]["nodes"] and
          sorted(graph["edges"]) == sorted(data["graph"]["edges"]), "graph")
    check(data["production"] is False, "release flag")
    approved_policy(HERE / "orangecrab.json")
    check(data["policy"] == POLICY_SHA256, "policy version")
    rows = data["nets"]
    check(len({n["id"] for n in rows}) == len(rows) > 0, "net identifiers")
    runs = trials = 0
    for side in ("current", "original"):
        info = data[side]
        all_decisions, external = Counter(), Counter()
        native = data["native"][side]
        check(native["sha256"] == info["board"] and native["kicad"] == info["kicad"],
              side + " native inputs")
        probes = native["results"]
        check(set(probes) == {str(n["id"]) for n in rows if n[side]["isolation"]},
              side + " trial targets")
        for n in rows:
            s = n[side]
            facts = s["facts"]
            check(n["name"] == facts["net"], "net identity")
            actual = decide(facts)
            check(all(s[k] == v for k, v in actual.items()), side + " " + n["name"])
            check([x["w"] for x in s["items"]] == facts["widths"], "track widths")
            runs += 1
            all_decisions[actual["decision"]] += 1
            if n["ports"]:
                external[actual["decision"]] += 1
            if not s["isolation"]:
                continue
            record = probes[str(n["id"])]
            check(record["start"]["outlets"] == facts["pins"] and
                  record["start"]["missing_links"] == 0, "trial baseline")
            # The profile verifies one filled island per tested zone.
            cases = record["cases"]
            names = [key.split(".")[0] for key in s["isolation"]]
            check(len(set(names)) == len(names) and set(names) == set(cases), "trial keys")
            for key, expected in s["isolation"].items():
                check(cases[key.split(".")[0]]["outlets"] == expected, key)
                trials += 1
        check(info["decisions"] == all_decisions and
              info["port_decisions"] == external, side + " totals")
    cur = data["current"]
    hard = cur["errors"] or cur["unconnected"] or cur["decisions"].get("BLOCK")
    review = cur["warnings"] or cur["decisions"].get("REVIEW")
    decision = "BLOCK" if hard else "REVIEW" if review else "PASS"
    check(decision == data["decision"], "board verdict")
    return dict(mode="replay", engine=data["engine"], net_runs=runs, trials=trials,
                current=cur, original=data["original"], production=False, decision=decision)


def focus(n):
    def evidence(s):
        facts = s["facts"]
        keys = [leg["item"] for leg in facts["shared"]] + facts["planes"]
        return {**{k: s[k] for k in ("decision", "path", "reasons", "peak", "wide", "drc")},
                **{k: facts[k] for k in ("root", "pins", "cuts", "shared", "planes", "rule", "role")},
                "lost_pins": {k: sorted(set(facts["pins"]) - set(s["isolation"][k])) for k in keys},
                "tracks": [t for t in s["items"] if t["key"] in keys]}

    return dict(name=n["name"], id=n["id"], ports=n["ports"],
                current=evidence(n["current"]), original=evidence(n["original"]))


def replay(page, net=None, *, historical=False, fifth=False, sixth=False, seventh=False, eighth=False):
    check(sum((fifth, historical, sixth, seventh, eighth)) <= 1, "contradictory revisions")
    if not (fifth or historical or sixth or seventh or eighth):
        from .widthstudy import latest
        return latest(page,net)
    if eighth:
        from .sweep import latest
        return latest(page,net)
    if seventh:
        from .center import latest
        return latest(page,net)
    if sixth:
        from .strict import verify_latest
        return verify_latest(page, net)
    if not historical:
        from .current import sealed, verify as verify_current
        return verify_current(sealed(page), net)
    html = page.read_bytes()
    check(html.count(START.encode()) == 1, "one report")
    block, end, _ = html.split(START.encode(), 1)[1].partition(END.encode())
    check(end and hashlib.sha256(block).hexdigest() ==
          (HERE / "evidence.sha256").read_text(encoding="ascii").strip(), "report digest")
    data = json.loads(block)
    result = verify(data)
    result["blocked_interfaces"] = [n["name"] for n in data["nets"] if n["ports"] and
                                     n["current"]["decision"] == "BLOCK"]
    if net is not None:
        matches = [n for n in data["nets"] if n["name"] == net]
        check(len(matches) == 1, "unknown net name")
        result["focus"] = focus(matches[0])
    return result
