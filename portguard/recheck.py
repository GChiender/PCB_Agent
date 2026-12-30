"""Re-assess sealed exports from one PCB workspace. This module has no writer or router."""
from collections import Counter, defaultdict
from importlib.metadata import version
import json
from pathlib import Path

from . import POLICY_SHA256, approved_policy
from .audit import digest, load_board, net_side, peak, read_pinned, require, summary, unique
from .copper import drill_trees
from .flow import decide
from .revision import diagram
from .metrology import measurements, verify_report
from .signals import compute, drawn_projection
from .controls import controls

HERE = Path(__file__).resolve().parent
PREVIOUS = "521b22b57008e008483e3796e5d0000b275f0921eedf4b7f8515f336c61e24f8"
ORIGINAL = "f29c6a8f0b10f793b01845f205b22e7b684c135563b4eee20637b401fea8c9b1"
PROJECT = "09852868c2a1113c801bc525bdb714a8a346ccdbff562b5ff152a13d17d754b5"
FILES = {"Check.kicad_pcb", "Check.kicad_pro", "snapshot.json", "DRC.json", "DRC.proof.json",
         "gaps.json", "measurement.json", "native.json", "split.json"}


EXTRA = {"before":{"Refilled.kicad_pcb","refill.json"},
         "after":{"Refilled.kicad_pcb","refill.json","scope.json","hand.json"}}


def verify_pins(d, manifest):
    require(set(manifest) in (FILES, FILES | EXTRA.get(d.name,set())), "unexpected or missing input")
    for k, h in manifest.items():
        require(digest(d/k) == h, d.name + " " + k + " changed")


def indexed(d, pin, policy, side):
    verify_pins(d, pin)

    def read(key):
        return read_pinned(d/key, pin[key], f"{side} {key}")

    binding = {**policy, "versions": {side: dict(extract=pin["snapshot.json"], proof=pin["DRC.proof.json"])}}
    stats, nets, parts, issues = load_board(d/"snapshot.json", d, binding, side)
    require(stats["project"] == PROJECT and stats["kicad"] == "9.0.9" and stats["drills"] == 512,
            "different profile")
    require(stats["board"] == {"before": PREVIOUS,"original": ORIGINAL}.get(side, pin["Check.kicad_pcb"]),
            "unexpected board")
    snapshot, report = read("snapshot.json"), read("DRC.json")
    require(set(report["included_severities"]) == {"warning","error","exclusion"}
            and not report["schematic_parity"], "incomplete report")
    proof = read("DRC.proof.json")
    require(proof["rows"] == len(report["violations"]) and
            proof["types"] == Counter(item["type"] for item in report["violations"]) and
            proof["code"] == (5 if report["violations"] or report["unconnected_items"] else 0),
            "strict DRC receipt inconsistent")
    native, probe = read("native.json"), read("split.json")
    require(native["sha256"] == probe["board"] == stats["board"]
            and probe["version"] == native["kicad"] == stats["kicad"]
            and probe["ratsnest"] == stats["unconnected"], "native source")
    require(set(native["results"]) == set(probe["results"]) == {"91","107"}, "native coverage")
    uid_net = {}
    for field in ("pads","tracks","vias","filled"):
        for p in snapshot[field]:
            require(p["uid"] not in uid_net, "object id collision")
            uid_net[p["uid"]] = p["net"]
    linked = defaultdict(lambda: dict(error=Counter(), warning=Counter()))
    stroke_faults = defaultdict(Counter)
    tracks = {t["uid"] for t in snapshot["tracks"]}
    omissions = Counter()
    for q in report["violations"] + report["unconnected_items"]:
        require(q["severity"] in ("error","warning"), "unclassified DRC")
        numbers = {uid_net.get(p["uuid"]) for p in q["items"]} - {None,0}
        for n in {uid_net[p["uuid"]] for p in q["items"] if p["uuid"] in tracks}:
            stroke_faults[n][q["type"]] += 1
        if not numbers:
            omissions[q["type"]] += 1
        for n in numbers:
            linked[n][q["severity"]][q["type"]] += 1
    stats["board_only"] = dict(omissions)
    gaps = measurements(snapshot)
    require(gaps == read("gaps.json"), "foreign drill scan mismatch")
    require(not verify_report(gaps, report), "unmatched native geometry violation")
    profiles = json.loads(json.dumps(compute(snapshot), allow_nan=False))
    saved = read("measurement.json")
    require(profiles == saved, "signal measurement mismatch")
    pairs, rings = Counter(), Counter()
    for p in gaps["drills"]:
        pairs.update(set(p["nets"]))
    rings.update(p["net"] for p in gaps["rings"])
    stats["drill_pairs"], stats["rings"] = len(gaps["drills"]), len(gaps["rings"])
    verify_pins(d,pin)
    return dict(stats=stats, nets=nets, parts=parts, issues=issues, profile=profiles,
                linked=linked, stroke_faults=stroke_faults, pairs=pairs, rings=rings, rail=gaps["rail"], drills=drill_trees(snapshot),
                native=native["results"], probe=probe["results"], snapshot=snapshot, gaps=gaps, report=report)


def study(n, profiles, refs, layers):
    key = str(n)
    if key not in profiles:
        return None
    m, ref = profiles[key], refs[key]
    info = dict(total=m["total"], vias=m["vias"], outside=m["outside"], other=m["other"],
                far_return=max((r["mm"] for r in m["returns"]), default=None), plane_layers=len(layers))
    if m.get("ground_area"):
        info["ground"] = round(sum(m["ground_area"].values()),5)
    if m["length"]:
        info.update(length=m["length"]["length"],reference=ref["length"]["length"],
                    drawn_length=m["drawn_length"],drawn_reference=ref["drawn_length"],
                    stub=max(m["length"]["extra"].values(), default=0.))
    if n in (168,169,117,118):
        def skew(data):
            def distance(i):
                return data[str(i)]["length"]["length"]
            return round(abs((distance(168)+distance(117))-(distance(169)+distance(118))),5)
        info.update(skew=skew(profiles),ref_skew=skew(refs),pair_gap=m["pair"]["gap"])
    return info


def cross_check(side, n, row, native, probe):
    start, trials = native["start"], native["cases"]
    require(start["outlets"] == row["facts"]["pins"] and start["missing_links"] == 0, "native endpoints")
    cuts = {k.split(".")[0]:v for k,v in row["isolation"].items()}
    require(len(cuts) == len(row["isolation"]) and cuts == probe["cuts"]
            and cuts == {k:v["outlets"] for k,v in trials.items()}, f"{side} {n} cut mismatch")
    # KiCad may label a centreline wholly inside a finished drill as a track.
    # It is reported as NO_COPPER and cannot be used to prove continuity.
    # Retain exact equality on every remaining track, via, pad and cut.
    bare = probe["bare"]
    surviving = {pin:[t for t in tracks if t not in row["bored"]]
                 for pin,tracks in bare["tracks"].items()}
    require(dict(bare, tracks=surviving) == row["bare"], f"{side} {n} copper-only mismatch")


def inspected(row, issues, drill_count, ring_count, profile, rail, stroke_faults=None):
    lost = {k:sorted(set(row["facts"]["pins"]) - set(v)) for k,v in row["isolation"].items()
            if k.startswith("f") and set(row["facts"]["pins"]) != set(v)}
    detail = dict(stroke_faults=dict(stroke_faults or {}), errors=dict(issues["error"]), warnings=dict(issues["warning"]),
                  drill_pairs=drill_count, annuli=ring_count, bored=row["bored"], bare=row["bare"],
                  plane_loss=lost, study=profile, rail=None)
    if rail is not None:
        require(len(rail) == len(row["items"]) > 0, "missing rail measurement")
        detail["rail"] = dict(drill=min(x["drill"]["mm"] for x in rail),
                              copper=min(x["copper"]["mm"] for x in rail),
                              edge=min(x["edge"] for x in rail))
    facts = dict(**row["facts"], inspection=detail)
    result = decide(facts)
    require(result["decision"] != "INVALID", facts["net"] + " " + str(result["issues"]))
    over = sum(w > facts["ref_max"] for w in facts["widths"]) if facts["ref_max"] else None
    return dict(row, **result, over_net=over, facts=facts)


def preserve_design(d, source, reference, candidate):
    """Check the real pad/hole inventory and the exact edit boundary, not counts alone."""
    import re

    def inventory(s, field, keys):
        return Counter(json.dumps([t[k] for k in keys],separators=(",",":")) for t in s[field])

    for field, keys in (("pads",("ref","pin","xy","layers","drill","plated","net")),
                        ("vias",("xy","layers","drill","d","net"))):
        require(inventory(source,field,keys)==inventory(reference,field,keys),
                "placement or drill mismatch vs original")
    scope = dict(drills=len(source["vias"])+sum(bool(x["hole"]) for x in source["pads"]),
                 fixed_pads=len(source["pads"]), vias=len(source["vias"]),
                 other_tracks=sum(t["net"]!=107 for t in source["tracks"]))
    if not candidate:
        return scope
    require(all(candidate[key]==source[key] for key in ("pads","vias","filled","netnames")),
            "fixed layout, pour, drill or net changed")
    a,b = ({t["uid"]:t for t in s["tracks"]} for s in (source,candidate))
    removed,added = a.keys()-b.keys(), b.keys()-a.keys()
    require(added and removed and all(a[k]==b[k] for k in a.keys()&b.keys())
            and all(a[k]["net"]==107 for k in removed) and all(b[k]["net"]==107 for k in added),
            "change outside VBATT or reused id")
    def chord(t):
        return t["layer"], tuple(sorted((tuple(t["a"]),tuple(t["b"]))))
    ref = {chord(t) for t in reference["tracks"] if t["net"]==107}
    new = [chord(b[k]) for k in added]
    require(not ref.intersection(new) and len(set(new))==len(new), "copied or repeated battery stroke")
    def residual(side, strip):
        raw = (d/side/"Check.kicad_pcb").read_bytes()
        seen = set()
        def remove(m):
            u = re.findall(rb'\(uuid "([0-9a-f-]+)"\)',m[0])
            if len(u)==1 and u[0].decode() in strip:
                seen.add(u[0].decode())
                return b""
            return m[0]
        remainder = re.sub(rb'(?ms)^(?P<i>[ \t]+)\(segment\r?\n.*?^(?P=i)\)\r?\n',remove,raw)
        require(seen==strip,"raw item missing")
        return remainder
    prior = residual("before",removed)
    require(prior==residual("after",added),"non-segment data changed")
    return dict(scope,added=len(added),removed=len(removed),retained=len(a.keys()&b.keys()),
                identical_bytes=len(prior))


def run(manifest, expected):
    pins = read_pinned(manifest,expected,"revision manifest")
    full = {"before","original","after","refilled"}
    require(set(pins) in ({"before","original"}, full), "missing comparison or refill")
    for side, pin in pins.items():
        required = FILES | (EXTRA.get(side,set()) if set(pins) == full else set())
        require(set(pin) == required, "incomplete board inputs " + side)
    policy = json.loads(approved_policy(HERE/"orangecrab.json"),object_pairs_hook=unique)
    boards = {s:indexed(manifest.parent/"versions"/s,pin,policy,s) for s,pin in pins.items()}
    def raw(s):
        return read_pinned(manifest.parent/"versions"/s/"snapshot.json", pins[s]["snapshot.json"], "drift")
    scope = preserve_design(manifest.parent/"versions", raw("before"), raw("original"),
                            raw("after") if "after" in pins else None)
    ref = boards["original"]
    require(set(ref["nets"]) == set(range(1,171)) and all(
            d["nets"] == ref["nets"] for d in boards.values()), "different net lists")
    baseline = ref["stats"]["worst"]
    # Derive the copper that survives drilling on both sides first. In particular,
    # a nominally equal line in the reference may itself contain a swallowed stroke.
    for side, d in boards.items():
        d["paths"] = {}
        for n, name in sorted(ref["nets"].items()):
            q = net_side(name,d["parts"][n],policy,d["issues"][n],d["stats"]["min_mm"],
                         peak(ref["parts"][n]),baseline,drills=d["drills"])
            if str(n) in d["probe"]:
                cross_check(side,n,q,d["native"][str(n)],d["probe"][str(n)])
            else:
                require(q["bare"] is None, "untested multi-port net")
            d["paths"][n] = q
            measured = d["profile"].get(str(n))
            if measured and measured["length"]:
                measured["drawn_length"] = measured["length"]["length"]
                if q["bored"]:
                    measured["length"] = drawn_projection(d["snapshot"],n,set(q["bored"]))
    rows = []
    for n, name in sorted(ref["nets"].items()):
        entries = {}
        for side, d in boards.items():
            q = d["paths"][n]
            info = study(n,d["profile"],ref["profile"],q["zones"])
            entries[side] = inspected(q,d["linked"][n],d["pairs"][n],d["rings"][n],info,
                                      d["rail"] if n == 107 else None,d["stroke_faults"][n])
            if info:
                entries[side]["projection"] = d["profile"][str(n)]["length"]
        ports = sorted({pin.split(".")[0] for t in entries.values() for pin in t["facts"]["pins"]})
        rows.append(dict(id=n,name=name,ports=ports,**entries))
    summaries = {s:summary(d["stats"],rows,s) for s,d in boards.items()}
    trials = sum(len(r[s]["isolation"]) for r in rows for s in pins)
    checks = controls(manifest.parent/"versions", pins, boards, rows) if set(pins)==full else None
    for s in pins:
        verify_pins(manifest.parent/"versions"/s, pins[s])
    current = summaries.get("after",summaries["before"])
    blocked = current["errors"] or current["unconnected"] or current["decisions"].get("BLOCK")
    if checks:
        blocked = (blocked or summaries["refilled"]["errors"] or checks["filled_open"] or
                   summaries["refilled"]["decisions"].get("BLOCK") or
                   any(x["delta"] for x in checks["objects"].values()))
    return dict(schema=2,controls=checks,engine="langgraph",version=version("langgraph"),policy=POLICY_SHA256,
                manifest=expected,scope=scope,net_runs=len(rows)*len(pins),trials=trials,graph=diagram(),
                baseline=baseline,rows=rows,summary=summaries,production=False,
                decision="BLOCK" if blocked else "REVIEW")
