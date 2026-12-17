"""Bind private native artwork to editable pin-map legends and a fast net lookup."""

from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
import sqlite3

from . import ledger, locate, pinmap, reference as ref, roundtrip, view
from .geometry import require

ATLAS = "0d3736e9a8b3a384a20c20f7571829c43f7d282c0de07209c1525a947fdc298c"


def fingerprint(data):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def pins(parts, plan, coords):
    table = {}
    identifiers = {rec["id"]: key for key, rec in parts.items()}
    for i, device, label, x, y, side in coords:
        refdes = identifiers[device]
        key = refdes + "." + label.partition(".")[2]
        require(
            key not in table and 0 <= x <= 370 and 0 <= y <= 265 and side in (0, 1), "duplicate contact"
        )
        table[key] = [x, y, 44 if side else 1]
    result = {}
    for page, cards in enumerate(plan, 2):
        for c in cards:
            for pin in c.pins:
                key = c.refdes + "." + pin
                require(key in table, "missing contact in ledger")
                result[key] = [parts[c.refdes]["pins"][pin], *table.pop(key), page, c.unit]
    require(not table, "unmapped contacts")
    return result


def precise(pts):
    return "M" + " ".join(f"{v:.6f}".rstrip("0").rstrip(".") or "0" for pair in pts for v in pair)


def copper(stream, experiment=False, revision=8):
    from . import later

    areas = defaultdict(list)
    paths = defaultdict(lambda: defaultdict(list))
    count = Counter()
    z = None
    high = ref.expected()
    for row in stream:
        if row.startswith("ha:Outline "):
            break
        if m := locate.LAYER.match(row):
            z = int(m[1])
            require(1 <= z <= 44, "missing copper layer")
        if not z:
            continue
        if row.startswith("ha:polygon."):
            attrs = dict(roundtrip.ATTR.findall(row[-260:]))
            areas[z].append(attrs["s44_net"])
            count["areas"] += 1
        if not row.startswith("ha:line."):
            continue
        if "s44_source=GUIDED;" in row:
            count["GUIDED"] += 1
            continue
        v = dict(roundtrip.ATTR.findall(row))
        name = v["s44_net"]
        source = v["s44_source"]
        count[source] += 1
        if experiment and source == "E99":
            require(
                z == 1 and name == "SG" and row.startswith("ha:line.2000001 "), "wrong reinforcement"
            )
            continue
        require(
            name not in high
            and (
                source == "BRD"
                or (experiment and source == "PCIE8" and (z, name) in locate.adjusted_pairs())
                or (experiment and revision >= 9 and later.known(v, row, z, revision))
            ),
            "unknown retained path",
        )
        a, b = ([roundtrip.nm(v[k + suffix]) / 1e6 for k in "yx"] for suffix in ("1", "2"))
        w = roundtrip.nm(v["thickness"]) / 1e6
        paths[name][z, w].append(precise((a, b)) if experiment else view.polyline((a, b)))
    return (
        dict(areas),
        {net: [[z, w, "".join(r)] for (z, w), r in group.items()] for net, group in paths.items()},
        dict(count),
    )


def plated(entries, barrels):
    pts = {tuple(size[:2]) for size, _ in barrels}
    require(len(pts) == len(barrels), "overlapping contact centres")
    through = [tuple(r[1:3]) in pts for r in entries.values()]
    require(
        sum(through) == len(pts) and {tuple(r[1:3]) for r in entries.values()} >= pts,
        "ambiguous plated contacts",
    )
    for r, t in zip(entries.values(), through):
        r.append(t)
    return sum(through)


def link(data, index, model, proof):
    meta = ledger.read(ref.HERE / "evidence/model6.json")
    require(
        meta["source"] == ref.digest(model) == data["hash"]
        and proof["ledger"] == ref.digest(index)
        and proof["native"] == meta["roundtrip"]["evidence"]["nets.tdx"]
        and proof["release"] == "BLOCKED",
        "unverified map",
    )
    parts = pinmap.read(index)
    plan = pinmap.paginate(parts)
    with closing(sqlite3.connect(ledger.registered(index, "R6")[1], uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        pin_data = pins(
            parts,
            plan,
            db.execute("""SELECT p.id,p.part,p.label,c.x_mm,c.y_mm,c.side
                FROM pins p JOIN pin_xy c ON p.id=c.id WHERE p.net!=0"""),
        )
    require(
        len(plan) + 1 == proof["pages"] and len(pin_data) == proof["pins"] == 34292, "pin-map coverage"
    )
    with model.open() as f:
        areas, lines, stats = copper(f)
    require(stats == dict(BRD=175975, GUIDED=660076, areas=8131), "wire counts")
    for z, layer in enumerate(data["layers"], 1):
        require(len(areas[z]) == layer["count"], "missing regions")
        layer["owners"] = areas[z]
    for pair in data["pairs"]:
        for sig in (pair["p"], pair["n"]):
            require(
                all(pin_data[k][0] == sig["net"] for k in [sig["a"], sig["b"]]), "pair endpoint changed"
            )
    require(plated(pin_data, data["plated"]) == 158, "missing plated terminals")
    data["terminals"] = pin_data
    data["conductors"] = lines
    data["pinMapPages"] = proof["pages"]
