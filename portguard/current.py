"""Recompute the displayed revision and the two comparison boards offline."""
import base64
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

from . import POLICY_SHA256, approved_policy
from .audit import unique, require
from .flow import decide
from .revision import diagram

HERE = Path(__file__).resolve().parent
MARK = b'<script type="application/json" id="vbData">'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def sealed(page):
    html = page.read_bytes().replace(b"\r\n", b"\n")
    expected = (HERE/"revision.sha256").read_text(encoding="ascii").strip()
    require(digest(html) == expected, "current report changed or missing, use --historical for the archive")
    require(html.count(MARK) == 1, "expected one current comparison")
    raw, end, _ = html.split(MARK,1)[1].partition(b"</script>")
    require(end, "incomplete comparison")
    return json.loads(raw, object_pairs_hook=unique)


def focused(record):
    facts = record["facts"]
    detail = facts["inspection"]
    affected = {k:sorted(set(facts["pins"])-set(v)) for k,v in record["isolation"].items()
                if set(facts["pins"]) != set(v)}
    return {**{k:record[k] for k in ("decision","path","reasons","route_action","over_net","peak","drc")},
            **{k:facts[k] for k in ("root","pins","rule","role","cuts","shared","planes")},
            **detail, "lost_pins":affected}


def verify(data, net=None):
    approved_policy(HERE/"orangecrab.json")
    require(data["schema"] == 2 and data["policy"] == POLICY_SHA256, "policy")
    require(data["workflow"] == diagram() and data["production"] is False, "current graph")
    require(data["decision"] == "BLOCK", "not a certified design")
    boards = data["boards"]
    require(set(boards) == {"after","before","original","refilled"}, "board roles")
    require(boards["after"]["summary"]["board"] != boards["before"]["summary"]["board"],"unchanged board")
    controls = data["controls"]
    require(controls["production"] is False and controls["reviewed"] == data["review"]
            and len(set(data["review"])) == 21, "inspection list")
    require(controls["filled_board"] == boards["refilled"]["summary"]["board"] and
            controls["filled_open"] == boards["refilled"]["summary"]["unconnected"] == 0,
            "refill not bound")
    require(controls["differential"] == data["drift"]["geometry"]["differential"],
            "zone delta")
    for role in ("after","refilled"):
        check = controls["objects"][role]
        require(check["before_digest"] == check["digest"] and not check["delta"]
                and check["drill_pairs"] == boards[role]["summary"]["drill_pairs"]
                and check["rings"] == boards[role]["summary"]["rings"], "fixed object audit")
    scope = data["scope"]
    for side in ("after", "before"):
        stats = boards[side]["summary"]
        changed = scope["added" if side == "after" else "removed"]
        require(scope["fixed_pads"] == stats["pads"] and scope["drills"] == stats["drills"]
                and scope["vias"] == stats["vias"] and scope["identical_bytes"] > 0,
                "layout or drill discrepancy")
        require(len(set(data["delta"][side])) == len(data["delta"][side]) == changed
                and stats["tracks"] == scope["retained"] + changed
                and stats["tracks"] - len(boards[side]["paths"]["107"]["facts"]["widths"]) == scope["other_tracks"],
                "inconsistent design scope")
    for item,key in zip(data["files"][:2], ("board","project"), strict=True):
        raw = gzip.decompress(base64.b64decode(item["gzip"],validate=True))
        require(digest(raw) == item["sha"] == boards["after"]["summary"][key]
                and len(raw) == item["size"], "download")
    runs = trials = 0
    focus = {}
    blocked = []
    ids = {str(i) for i in range(1,171)}
    require(set(data["names"]) == ids and len(set(data["names"].values())) == 170, "net identities")
    for side, board in boards.items():
        stats = board["summary"]
        all_nets, ports = Counter(), Counter()
        require(set(board["paths"]) == ids, "partial coverage")
        for n in data["review"]:
            require(board["paths"][str(n)]["facts"]["inspection"]["study"], "missing targeted review")
        for n,row in board["paths"].items():
            f = row["facts"]
            name = data["names"][n]
            require(f["net"] == name and "inspection" in f, "different version")
            if f["ref_max"] is not None:
                require(row["over_net"] == sum(w > f["ref_max"] for w in f["widths"]), "width count")
            detail = board["details"].get(n)
            if detail and detail["length"]:
                study = f["inspection"]["study"]
                require(study["length"] == detail["length"]["length"] and
                        not set(detail["length"]["keys"]).intersection(f["inspection"]["bored"]),
                        "trace erased by finished drill")
            result = decide(f)
            require(result["decision"] != "INVALID" and all(row[k]==v for k,v in result.items()),
                    side + " " + name)
            runs += 1
            all_nets[result["decision"]] += 1
            if f["pins"]:
                ports[result["decision"]] += 1
                if side == "after" and result["decision"] == "BLOCK":
                    blocked.append(name)
            if n in ("91","107"):
                trial = board["trial" if n=="107" else "supply"]
                require(trial["start"]["outlets"] == f["pins"] and not trial["start"]["missing_links"],
                        "invalid trial baseline")
                cuts = {k.split(".")[0]:v for k,v in row["isolation"].items()}
                require(len(cuts)==len(row["isolation"]) and cuts and
                        cuts=={k:v["outlets"] for k,v in trial["cases"].items()}, "cut mismatch")
                trials += len(cuts)
            if name == net:
                focus["current" if side == "after" else side] = focused(row)
                focus.update(name=name,id=int(n),ports=sorted({x.split(".")[0] for x in f["pins"]}))
        require(stats["decisions"] == all_nets and stats["port_decisions"] == ports
                and sum(ports.values()) == 45, side + " summary")
        require(sum(x[1]=="error" for x in board["raw"])==stats["errors"] and
                sum(x[1]=="warning" for x in board["raw"])==stats["warnings"],side+" DRC")
    require(trials == sum(data["trials"].values()) and runs == 680,"coverage")
    require(boards["after"]["paths"]["107"]["route_action"] == "KEEP" and
            boards["refilled"]["paths"]["107"]["route_action"] == "KEEP" and
            boards["before"]["paths"]["107"]["route_action"] == "REWORK","branch verdict")
    value = dict(mode="replay",engine="langgraph",schema=2,net_runs=runs,trials=trials,
                 refilled=boards["refilled"]["summary"], controls=controls, refill_trials=data["trials"]["refilled"],
                 scope=scope, manifest=data["binding"], audit=data["audit"],
                 current=boards["after"]["summary"],before=boards["before"]["summary"],
                 original=boards["original"]["summary"],production=False,
                 decision=data["decision"],blocked_interfaces=sorted(blocked))
    if net is not None:
        require(set(focus) >= {"current","original","before","refilled"},"unknown net name")
        value["focus"] = focus
    return value
