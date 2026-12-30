"""Offline electrical review of the strict saved / refilled pair."""
from collections import Counter
import json

from . import POLICY_SHA256
from .audit import require, unique
from .current import digest, focused, sealed, verify
from .defects import canonical, review, read_receipt
from .flow import decide

NETS = b'<script type="application/json" id="d6Nets">'
PIN = "997da094603e1068b2482288042fa47164527bad8f32309c28d5de5362600d8a"


def verify_side(board, names, report, net, *, expected_trials=57):
    stats, paths, pins = board["summary"], board["paths"], board["pins"]
    require(stats["board"] == report["board"] == pins["Check.kicad_pcb"] and
            stats["project"] == report["project"] == pins["Check.kicad_pro"] and
            stats["drc"] == report["hash"] == pins["DRC.json"] and
            stats["snapshot"] == pins["snapshot.json"] and stats["drc_types"] == report["types"],
            "strict measurement inputs")
    require(tuple(stats[k] for k in ("errors", "warnings", "unconnected")) ==
            tuple(report[k] for k in ("errors", "warnings", "unc")), "mismatched DRC totals")
    require(set(paths) == set(names) and len(names) == 170, "incomplete network set")
    require(set(board["trials"]) == {"91","107"}, "missing KiCad probes")
    blocked, counts, ports = [], Counter(), Counter()
    times, focus = 0, None
    for n, row in paths.items():
        facts = row["facts"]
        require(facts["net"] == names[n], "different net")
        item = decide(facts)
        require(item["decision"] != "INVALID" and item["production"] is False and
                all(item[k] == row[k] for k in ("decision", "path", "route_action", "reasons")),
                "changed route assessment " + names[n])
        counts[item["decision"]] += 1
        if facts["pins"]:
            ports[item["decision"]] += 1
            if item["decision"] == "BLOCK":
                blocked.append(names[n])
        if n in board["trials"]:
            trial = board["trials"][n]
            require(trial["start"]["outlets"] == facts["pins"] and
                    not trial["start"]["missing_links"], "disconnected control")
            cuts = {k.split(".")[0]:v for k,v in row["isolation"].items()}
            require(cuts and len(cuts) == len(row["isolation"]) and
                    cuts == {k:v["outlets"] for k,v in trial["cases"].items()},
                    "different cut outcome")
            times += len(cuts)
        if net == names[n]:
            focus = focused(row)
    require(counts == stats["decisions"] and ports == stats["port_decisions"] and
            sum(ports.values()) == 45 and times == expected_trials and times > 0, "incomplete review")
    return focus, sorted(blocked), times


def verify_latest(page, net=None):
    old = sealed(page)
    fifth = verify(old, net)
    doc = read_receipt(page)
    receipt = review(doc)["summary"]
    html = page.read_bytes().replace(b"\r\n", b"\n")
    require(html.count(NETS) == 1, "missing latest nets")
    block, end, _ = html.split(NETS, 1)[1].partition(b"</script>")
    require(end, "truncated net review")
    latest = json.loads(block, object_pairs_hook=unique)
    require(digest(canonical(latest)) == PIN and latest["policy"] == POLICY_SHA256 and
            not latest["production"] and latest["decision"] == "BLOCK", "different net review")
    require(fifth["current"]["board"] == doc["reports"]["F"]["board"] and
            fifth["original"]["board"] == doc["reports"]["O"]["board"], "wrong baseline")
    result = dict(mode="replay", schema=3, engine="langgraph", revision=6,
                  production=False, decision=receipt["decision"], drc=receipt,
                  previous=fifth["current"], original=fifth["original"],
                  scope=receipt["physical"], revision_runs=0, revision_trials=0,
                  baseline_runs=fifth["net_runs"], baseline_trials=fifth["trials"])
    if net is not None:
        prior = fifth["focus"]
        result["focus"] = dict(name=net, id=prior["id"], ports=prior["ports"],
                               previous=prior["current"], original=prior["original"])
    for key, tag in (("current","S"), ("refilled","Z")):
        board = latest["boards"][key]
        focus, blocked, trials = verify_side(board, old["names"], doc["reports"][tag], net)
        result[key] = board["summary"]
        result["revision_runs"] += len(board["paths"])
        result["revision_trials"] += trials
        if net is not None:
            require(focus is not None, "unknown network")
            result["focus"][key] = focus
        if key == "current":
            result["blocked_interfaces"] = blocked
        else:
            result["refill_trials"] = trials
            result["refill_blocked_interfaces"] = blocked
    result["net_runs"] = result["baseline_runs"] + result["revision_runs"]
    result["trials"] = result["baseline_trials"] + result["revision_trials"]
    from .experience import on_board
    return on_board(result,doc,latest["boards"])
