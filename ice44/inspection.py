"""Cross-link private R6 drawing, signal sheets, signal and return vias, and layer masks."""

import argparse
from collections import defaultdict
from contextlib import closing
from pathlib import Path
import sqlite3

from . import ledger, maplink, reference as ref, view
from .compare import rows
from .geometry import require


def catalog(barrels, table, names):
    result = []
    seen = set()
    for coords, row in zip(barrels, table, strict=True):
        key, n, code, x, y, a, b, d, w, mask = row
        a, b = int(a), int(b)
        expected = [
            view.scaled(int(x)),
            view.scaled(int(y)),
            a,
            b,
            view.scaled(int(d)),
            view.scaled(int(w)),
        ]
        require(list(coords) == expected and key not in seen and n in names, "unmatched via")
        seen.add(key)
        layers = [] if not mask else list(map(int, mask.split(",")))
        require(layers == sorted(set(layers)) and all(a < z < b for z in layers), "invalid omitted land")
        result.append([key, names[n] or "ANON_" + n, code, layers])
    return result


def projected(spans, overlaps):
    links = defaultdict(list)
    for r in overlaps:
        a, b = r["a"], r["b"]
        first, last = sorted([spans[a], spans[b]])
        require(
            not r["shared_layer"]
            and first[1] < last[0]
            and r["layers"] == [list(first), list(last)]
            and b not in links[a],
            "ambiguous overlap",
        )
        links[a].append(b)
        links[b].append(a)
    return dict(links)


def launches(side, record, names):
    keys = ["V" + str(record[k]) for k in ("via_a", "via_b", "sg_a", "sg_b")]
    require(
        len(set(keys)) == 4
        and [names.get(k) for k in keys] == [side["net"]] * 2 + ["SG"] * 2
        and record["asic"] == side["a"]
        and record["contact"] == side["b"]
        and record["label"] == side["net"],
        "signal/SG mismatch",
    )
    return keys


def enrich(drawing, index, folder, overlaps, output, model=None):
    def evidence(name):
        return ledger.read(ref.HERE / "evidence" / (name + ".json"))

    data = view.unpack(drawing)
    require(maplink.fingerprint(data) == maplink.ATLAS, "unverified or already extended atlas")
    board = evidence("model6")
    faces = evidence("viafaces")
    require(
        data["mode"] == "R6"
        and data["hash"] == board["source"]
        and ref.digest(folder / "via_faces.tsv") == faces["mapping"]
        and ref.digest(folder / "lost.json") == faces["removed"]
        and ref.digest(overlaps) == evidence("drills")["pairs_sha256"],
        "unverified R6 inputs",
    )
    _, uri = ledger.registered(index, "R6")
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.row_factory = sqlite3.Row
        names = {str(k): name for k, name in db.execute("SELECT id,name FROM nets")}
        routes = {r["label"]: dict(r) for r in db.execute("SELECT * FROM route")}
    table = rows(folder, "via_faces")
    next(table)
    info = catalog(data["barrels"], table, names)
    owners = {key: net for key, net, *_ in info}
    require(len(owners) == 55673, "missing vias")
    data["drillInfo"] = info
    data["projection"] = projected(
        {k[0]: v[2:4] for k, v in zip(info, data["barrels"], strict=True)}, ledger.read(overlaps)
    )
    for pair in data["pairs"]:
        for sig in ("p", "n"):
            part = pair[sig]
            record = routes.pop(part["net"])
            part["launch"] = launches(part, record, owners)
            require(
                part["fn"] == record["function"]
                and pair["z"] == record["layer"]
                and abs(part["length"] - record["final_mm"]) < 0.00001,
                "schematic/board divergence",
            )
        key = pair["p"]["b"].split(".")[0]
        pair["sheet"] = int(key[1:]) - 15
    changed = ledger.read(folder / "lost.json")
    require(
        len(changed) == 10 and len(set((a, b) for a, b, z in changed)) == 1 and not routes,
        "mismatched correction",
    )
    data["nonfunctional"] = changed[0][:2]
    data["tapSummary"] = [
        faces["native_contacts"],
        faces["barrel_proxy"]["contacts"],
        faces["no_taps_bound"]["contacts"],
    ]
    data["schematic"] = evidence("schematic")["pins"]
    for cue, case in zip(data["margins"][1:], evidence("arcs")["cases"], strict=True):
        require(
            [cue["label"], cue["mate"]] == case["pair"] and cue["layer"] == case["layer"],
            "wrong arc pair",
        )
        cue["arc"] = case["minimum_mm"]
    if (ref.HERE / "evidence/whole.json").exists():
        whole = evidence("whole")["R6"]
        require(
            whole["source"] == board["source"] and whole["release"] == "BLOCKED", "wrong DRC revision"
        )
        data["drc"] = {k: whole[k] for k in ("violations", "total", "rats")}
    if model:
        maplink.link(data, index, model, evidence("pinmap"))
    view.write(data, output)
    require(view.unpack(output) == data, "viewer data loss")
    return len(info)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("drawing", "index", "folder", "overlaps", "output"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--model", type=Path, help="verified S44-R6.lht for all terminal and net overlays")
    print(enrich(**vars(ap.parse_args())))
