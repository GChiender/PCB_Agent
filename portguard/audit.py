"""Bind KiCad exports to their sources, then execute one graph per net on each board."""
from collections import Counter, defaultdict
import hashlib
import json
from importlib.metadata import version
from pathlib import Path
import math

from . import POLICY_SHA256, approved_policy
from .copper import measure, pad_name
from .flow import decide, diagram


def require(flag, what):
    if not flag:
        raise ValueError(what)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def unique(pairs):
    d = {}
    for k, v in pairs:
        require(k not in d, "duplicate JSON key " + k)
        d[k] = v
    return d


def read_pinned(path, sha, name):
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == sha, name)
    return json.loads(raw, object_pairs_hook=unique)


def load_board(path, folder, policy, side):
    pin = policy["versions"][side]
    capture = read_pinned(path, pin["extract"], side + " snapshot mismatch")
    pcb, pro = folder / "Check.kicad_pcb", folder / "Check.kicad_pro"
    proof, drc = folder / "DRC.proof.json", folder / "DRC.json"
    receipt = read_pinned(proof, pin["proof"], side + " receipt mismatch")
    require(receipt["pcb"] == capture["sha256"] == digest(pcb), "board changed")
    project = read_pinned(pro, receipt["pro"], "rule mismatch")
    report = read_pinned(drc, receipt["report"], "DRC changed")
    require(receipt["dru"] is None and not (folder / "Check.kicad_dru").exists(),
            "use the reviewed strict profile")
    require(capture["schema"] == 1 and capture["unit"] == "mm" and
            capture["layer_count"] == policy["layers"], "unreviewed board stack")
    require(report["kicad_version"] == receipt["version"] == capture["version"] and
            report["coordinate_units"] == "mm" and report["source"] == pcb.name,
            "unpaired board and DRC")
    severity = Counter(v["severity"] for v in report["violations"])
    require(severity == Counter(receipt["severity"]) and
            len(report["unconnected_items"]) == receipt["unconnected"] == capture["ratsnest"],
            "report totals changed")
    require({"error", "warning"} <= set(report["included_severities"]), "partial DRC")
    minimum = project["board"]["design_settings"]["rules"]["min_track_width"]
    nets = {int(k): v for k, v in capture["netnames"].items()}
    require(nets and len(nets) == len(set(nets.values())), "net index")
    parts = {n: dict(pads=[], tracks=[], vias=[], filled=[]) for n in nets}
    uids, issues = {}, defaultdict(set)
    for field in ("pads", "tracks", "vias", "filled"):
        for i, obj in enumerate(capture[field], 1):
            n = obj["net"]
            if field == "pads" and not n:
                require(not obj["pin"] or obj["ref"] not in policy["connectors"],
                        "unassigned named port")
                continue
            require(n in nets, "unassigned copper")
            if field == "pads" and obj["ref"].startswith("J"):
                require(obj["ref"] in policy["connectors"], "connector missing from policy")
            obj["key"] = field[0] + str(i)
            parts[n][field].append(obj)
            uids[obj["uid"]] = n
    for issue in report["violations"] + report["unconnected_items"]:
        for item in issue.get("items", []):
            if item["uuid"] in uids:
                issues[uids[item["uuid"]]].add(issue["type"])
    summary = dict(tracks=len(capture["tracks"]), vias=len(capture["vias"]),
                   drills=sum(bool(p["hole"]) for p in capture["pads"]) + len(capture["vias"]),
                   pads=len(capture["pads"]), zones=len(capture["filled"]), min_mm=minimum,
                   worst=max(t["w"] for t in capture["tracks"]), errors=severity["error"],
                   warnings=severity["warning"], unconnected=capture["ratsnest"],
                   board=capture["sha256"], snapshot=pin["extract"], drc=receipt["report"],
                   project=receipt["pro"], kicad=receipt["version"],
                   drc_types=dict(Counter(x["type"] for x in report["violations"])))
    return summary, nets, parts, issues


def classify(name, policy):
    if name in policy["bindings"]:
        return policy["bindings"][name]
    match = [role for role, nets in policy["internal"].items() if name in nets]
    require(len(match) <= 1, "ambiguous role")
    role = match[0] if match else ("controlled" if name.startswith("RAM_") else "signal")
    return dict(role=role, rule="internal", root=[], expected=[])


def peak(items):
    return max((t["w"] for t in items["tracks"]), default=None)


def net_side(name, parts, policy, drc, minimum, ref_max, baseline, *, drills=None):
    config = classify(name, policy)
    targets = sorted({pad_name(p) for p in parts["pads"] if p["ref"] in policy["connectors"]})
    topo = measure(parts, config["root"], targets, check_split=config["rule"] != "plane",
                   drills=drills)
    if config["rule"] == "open" and (len(parts["pads"]) != 1 or parts["vias"] or parts["filled"]):
        topo["unknown"].append("UNEXPECTED_OPEN_COPPER")
    faults = sorted(drc & {"shorting_items", "tracks_crossing", "unconnected_items",
                           "track_width", "track_dangling", "via_dangling", "clearance"})
    facts = dict(net=name, pins=targets, **config, min_mm=minimum, ref_max=ref_max,
                 widths=[t["w"] for t in parts["tracks"]], faults=faults,
                 limit_mm=policy["limits_mm"].get(name),
                 **{k:topo[k] for k in ("complete","reach","unknown","cuts","shared","planes")})
    if topo["unknown"]:
        facts["complete"] = False
    result = decide(facts)
    require(result["decision"] != "INVALID", name + ": " + str(result["issues"]))
    items = [{k:t[k] for k in ("key","w","a","b","layer","uid")} for t in parts["tracks"]]
    wide = [t for t in items if t["w"] > baseline]
    return dict(**result, facts=facts, bare=topo["bare"], tests=topo["tested"], isolation=topo["isolation"], bored=topo["bored"], islands=topo["components"],
                fragments=topo["fragments"], contacts=topo["contacts"], lost=topo["missing"],
                drc=sorted(drc), items=items, peak=peak(parts), wide=len(wide),
                wide_length=round(sum(math.dist(t["a"], t["b"]) for t in wide), 6),
                zones=sorted({z["layer"] for z in parts["filled"] if z["points"]}),
                vias=len(parts["vias"]))


def summary(stats, rows, side):
    nets = [r[side] for r in rows]
    ports = [r[side] for r in rows if r["ports"]]
    return dict(**stats, over=sum(n["wide"] for n in nets),
                ports=len(ports), port_tracks=sum(len(n["items"]) for n in ports),
                port_over=sum(n["wide"] for n in ports),
                port_wide_nets=sum(n["wide"] > 0 for n in ports),
                wide_nets=sum(n["wide"] > 0 for n in nets),
                wide_length=round(sum(r["wide_length"] for r in nets), 4),
                decisions=dict(Counter(n["decision"] for n in nets)),
                port_decisions=dict(Counter(n["decision"] for n in ports)))


def inspect(args):
    policy = json.loads(approved_policy(args.policy), object_pairs_hook=unique)
    require(policy["schema"] == 1 and policy["bindings"] and policy["connectors"], "policy")
    current = load_board(args.current, args.current_dir, policy, "current")
    original = load_board(args.original, args.original_dir, policy, "original")
    require(current[0]["project"] == original[0]["project"], "different project rules")
    require(current[1] == original[1], "net lists differ")
    require(set(policy["bindings"]) <= set(current[1].values()), "missing interface net")
    normal = original[0]["worst"]
    rows = []
    for n, name in sorted(current[1].items()):
        pair = {}
        for side, (stats, _, parts, issues) in [("current", current), ("original", original)]:
            pair[side] = net_side(name, parts[n], policy, issues[n], stats["min_mm"],
                                  peak(original[2][n]), normal)
        ports = sorted({pin.split(".", 1)[0] for entry in pair.values()
                        for pin in entry["facts"]["pins"]})
        rows.append(dict(id=n, name=name, ports=ports, **pair))
    actual = summary(current[0],rows,"current")
    ref = summary(original[0],rows,"original")
    hard = actual["errors"] or actual["unconnected"] or actual["decisions"].get("BLOCK")
    hold = actual["warnings"] or actual["decisions"].get("REVIEW")
    return dict(schema=1, engine="langgraph", version=version("langgraph"), graph=diagram(),
                baseline=normal, nets=rows, current=actual, original=ref,
                decision="BLOCK" if hard else "REVIEW" if hold else "PASS",
                policy=POLICY_SHA256, project=policy["project"], production=False)
