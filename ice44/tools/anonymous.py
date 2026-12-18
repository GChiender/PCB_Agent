"""Reconcile S44's unlabelled conductors across BRD records, R12, the contact graph and PinMap.

This file is used after disclosure. It never assigns a function or waives an ERC warning.
Coordinates are integer nm in the original BRD frame, with the transposition into LHT undone.
"""

from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
from math import atan2, fsum, hypot, sin, tau
from pathlib import Path
import re
import sqlite3

from ice44 import ledger, pinmap, planes, pinlegend, reference as ref, roundtrip, trace, verdict
from ice44.geometry import require
from ice44.tools import kicad_sections as sections

FILENAME = "S44-anonymous.json"
SLOT = "A1328295"
FORM = {"P": 230, "PV": 328, "PW": 69, "PVW": 28}


def evidence(name):
    return ledger.read(ref.HERE / "evidence" / (name + ".json"))


def contact_form(objects, edges):
    form = "".join(sorted(k[0] for k in objects))
    require(form in FORM, "not a single-terminal group")
    for k, (a, b) in objects.items():
        require(re.fullmatch(r"[PVW][0-9]+", k) and 1 <= a <= b <= 44, "invalid object")
        require(k.startswith("V") or a == b, "unexpected layer span")
    seen = set()
    reached = {k for k in objects if k[0] == "P"}
    for a, b, z in edges:
        edge = (*sorted((a, b)), z)
        require(edge not in seen and a != b, "invalid contact")
        require(all(k in objects and objects[k][0] <= z <= objects[k][1] for k in [a, b]), "wrong layer")
        seen.add(edge)
    for _ in objects:
        for a, b, _ in seen:
            if reached.intersection([a, b]):
                reached.update((a, b))
    require(reached == objects.keys(), "no path to the terminal")
    return form


def area2(rings):
    """Exact twice-area of the registered R12 polygons, in square nanometres."""
    total = 0
    for n, ring in enumerate(rings):
        twice = abs(sum(x * v - y * u for (x, y), (u, v) in zip(ring, ring[1:] + ring[:1])))
        require(len(ring) >= 3 and twice > 0, "empty contour")
        total += twice if not n else -twice
    require(total > 0, "nonpositive copper")
    return total


def cutout(key, layer, original, revised):
    if key == SLOT:
        require((layer, original, revised) == (44, 0, 1), "changed slot opening")
        return True
    require(original == revised, "unexpected inner contour change")
    return False


def keys(data):
    result = {}
    for wire, terminal in data["terminals"].items():
        for label in [wire, terminal["terminal"], *terminal["objects"]]:
            require(label not in result and label == label.upper(), "non-unique terminal key")
            result[label] = [wire]
    for key, body in data["regions"].items():
        wire = body["wire"]
        require(key not in result and wire not in data["terminals"], "regrouped island")
        result[key] = [key]
        result.setdefault(wire, []).append(key)
    return result


def curve_area(rows):
    """Green's theorem on each BRD edge and its circular segment. One BRD unit is 254 nm."""
    total = []
    for a, b in zip(rows, rows[1:] + rows[:1]):
        require(a[5] == 0 and a[8:10] == b[6:8], "open or stroked BRD contour")
        x, y, u, v, turn, h, k, r = a[6:]
        total.append(x * v - y * u)
        if turn:
            require(abs(turn) == 1 and r > 0, "invalid arc")
            require(
                max(abs(hypot(px - h, py - k) - r) for px, py in [(x, y), (u, v)]) < 0.0001, "arc radius"
            )
            angle = (-turn * (atan2(v - k, u - h) - atan2(y - k, x - h))) % tau
            if (x, y) == (u, v):
                angle = tau
            total.append(-turn * r * r * (angle - sin(angle)))
    require(total and abs(fsum(total)) > 0, "empty BRD contour")
    return abs(fsum(total)) * ref.UNIT**2 / 2


def raw_regions(db, region_ids):
    """Retain parent identities. A cutout's subtype field carries its source parent ID."""
    groups = {}
    for table in ("regions", "cutouts"):
        paths = defaultdict(list)
        for row in db.execute(
            f"SELECT * FROM raw.{table} WHERE net IN (SELECT id FROM network WHERE pins=0) ORDER BY rowid"
        ):
            paths[row[0]].append(row)
        for boundary, rows in paths.items():
            _, net, parent, z = rows[0][:4]
            require(all(r[1:4] == (net, parent, z) for r in rows), "mixed BRD contours")
            area = curve_area(rows)
            if table == "regions":
                groups[boundary] = dict(
                    net=net, layer=z + 1, outer=area, cuts=[], source_edges=len(rows), paths=[rows]
                )
            else:
                base = groups[parent]
                require(base["net"] == net and base["layer"] == z + 1, "foreign cutout")
                base["cuts"].append(area)
                base["paths"].append(rows)
                base["source_edges"] += len(rows)
    require(set(groups) == region_ids, "missing original copper")
    return groups


def position(v):
    return round(v * 1_000_000)


def point(attrs, suffix=""):
    return [sections.length(attrs, k + suffix) for k in ("y", "x")]


def projected(paths, rings):
    canonical = sections.cycle
    for tol in (500, 100, 10):
        values = [
            canonical([[position(x), position(y)] for x, y in planes.contour(path, tol * 1e-6)[:-1]])
            for path in paths
        ]
        if values[0] == canonical(rings[0]) and sorted(values[1:]) == sorted(map(canonical, rings[1:])):
            return tol
    raise ValueError("boundary differs from the decoded BRD path")


def region_data(line, z, declared, areas):
    raw, extra = line.split(" } ha:flags { } ha:attributes { ")
    fields = dict(roundtrip.ATTR.findall(extra))
    identity = fields["s44_region"]
    require(re.fullmatch("R[0-9]+", identity), "unregistered region key")
    key = "A" + identity[1:]
    record = areas[int(identity[1:])]
    wire = fields["s44_net"]
    require(
        declared[key] == (wire, z) and record["layer"] == z and wire == "ANON_" + str(record["net"]),
        "misplaced anonymous copper",
    )
    shell = raw.split("li:geometry { ", 1)[1]
    rings = [[[y, x] for x, y in loop] for loop in sections.contours(shell)]
    slot = cutout(key, z, len(record["cuts"]), len(rings) - 1)
    try:
        tolerance = projected(record["paths"], rings[:1] if slot else rings)
    except ValueError as exc:
        raise ValueError(key + " contour mismatch") from exc
    twice = area2(rings)
    base = record["outer"] - fsum(record["cuts"])
    require(base > 0, "missing original area")
    x, y = zip(*rings[0])
    body = dict(
        wire=wire,
        layer=z,
        sagitta_nm=tolerance,
        source_edges=record["source_edges"],
        source_windows=len(record["cuts"]),
        original_mm2=round(base, 9),
        copper_mm2=round(twice / 2e12, 9),
        slot=slot,
        id=int(roundtrip.START.match(line)[2]),
        box=[min(x), min(y), max(x), max(y)],
        rings=rings,
    )
    if slot:
        changes = evidence("revision")["study_only"]["edge_changes"]
        (original,) = (row for row in changes if row["region"] == identity[1:])
        require(
            original["layer"] == z and round(area2([rings[1]]) / 2e12, 6) == original["removed_mm2"],
            "slot trim",
        )
        body["trim_mm2"] = original["removed_mm2"]
    return key, body


def expect_pins(index, windows):
    """Register every ERC UUID against the original topology, never assume warnings are sorted."""
    parts = pinmap.read(index)
    got = {}
    for page, cards in enumerate(pinmap.paginate(parts), 2):
        for card in cards:
            for pin in card.pins:
                wire = parts[card.refdes]["pins"][pin]
                if wire.startswith("ANON_"):
                    key = pinmap.uid(f"map/{card.refdes}/{card.unit}/net/{pin}")
                    require(key not in got, "duplicate pin address")
                    got[key] = (wire, page, card.refdes + "." + pin, card.unit)
    proof = evidence("win_station")["outputs"]["PinMap"]
    path = windows / "PinMap"
    for key in ("net.xml", "erc.json"):
        require(ref.digest(path / key) == proof[key], "unregistered Windows netlist or ERC")
    warn = ledger.read(path / "erc.json")
    require(
        pinmap.verify_xml((path / "net.xml").read_bytes(), pinmap.expected(parts)) == 34292,
        "different XML",
    )
    require(pinmap.check_erc(warn, parts) == len(got) == 655, "wrong warnings")
    found = {}
    for sheet in warn["sheets"]:
        for item in sheet["violations"]:
            (mark,) = item["items"]
            key = mark["uuid"]
            wire, page, terminal, unit = got.pop(key)
            require(
                mark["description"] == f"Global Label '{wire}'" and wire not in found, "wrong ERC label"
            )
            found[wire] = dict(erc=key, terminal=terminal, pinmap_page=page, unit=unit)
    require(not got, "unaccounted ERC")
    return found


def inventory(db, labels, pins):
    """Compare all 668 source networks with the final two databases and the anonymous terminal list."""
    expected = set(
        db.execute("""
    SELECT id, name, pins, groups_with_pins,other FROM network WHERE pins<=1""")
    )
    require(len(expected) == 668 and sum(n[2] for n in expected) == 655, "wrong anonymous scope")
    direct = set(
        db.execute("""
        SELECT CAST(g.id AS INTEGER),'ANON_'||g.id,g.pins,g.groups_with_pins,g.other
        FROM graph.nets g JOIN raw.nets r ON CAST(g.id AS INTEGER)=r.id
        WHERE r.name='' AND g.name='' AND r.id!=0""")
    )
    require(
        expected == direct
        and all(name == f"ANON_{i}" and n == groups for i, name, n, groups, _ in expected),
        "anonymous inventory",
    )
    singles = {n for _, n, t, _, _ in expected if t}
    require(singles == labels.keys() == pins.keys(), "legend coverage")
    nodes = db.execute("""
      SELECT b.k,b.net,b.first,b.last,b.root,n.name,n.pins,g.pin
      FROM body b JOIN network n ON n.id=b.net JOIN graph.node g
      ON g.k=b.k AND CAST(g.net AS INTEGER)=b.net AND g.first=b.first AND g.last=b.last AND g.root=b.root
      WHERE n.pins<=1 ORDER BY b.k""")
    owners = {}
    regions = {}
    records = {}
    for key, number, z, end, group, name, n, source_pin in nodes:
        require(key not in owners, "duplicate key")
        owners[key] = name
        if not n:
            require(
                key.startswith("A") and z == end and key == group and not source_pin,
                "expected an isolated region",
            )
            regions[key] = (name, z)
            continue
        record = records.setdefault(
            name, dict(**pins[name], symbol=labels[name], group=group, objects={}, edges=[], segments=[])
        )
        require(
            record["group"] == group
            and record["terminal"] == labels[name]["terminal"]
            and labels[name]["status"] == "REVIEW",
            "merged group",
        )
        record["objects"][key] = [z, end]
        if source_pin:
            r = db.execute(
                """
              SELECT l.label,l.page,l.unit,l.side,l.x,l.y,p.label,p.part FROM legend l
              JOIN raw.pins p ON 'P'||p.id=l.k JOIN raw.pin_xy a ON p.id=a.id
              WHERE l.k=? AND l.wire=? AND p.net=? AND a.x_mm=l.x AND a.y_mm=l.y
              AND l.side=1+43*a.side""",
                (key, name, number),
            ).fetchone()
            require(
                r
                and r[6] == source_pin
                and r[:4] == (record["terminal"], record["pinmap_page"], record["unit"], z),
                "wrong terminal identity",
            )
            physical = "ANONPART" + str(r[7]) + r[6][1:] if r[6].startswith("?.") else r[6]
            require(physical == record["terminal"] and key.startswith("P"), "terminal name")
            record.update(pad=key, side=z, point=list(map(position, r[4:6])))
    require(
        len(regions) == 845 and set(records) == singles and len(owners) == 1953,
        "missing anonymous objects",
    )
    for a, b, z in db.execute("SELECT a,b,layer FROM graph.joins"):
        if a not in owners and b not in owners:
            continue
        require(
            a in owners and b in owners and owners[a] == owners[b] and owners[a] in records,
            "foreign contact",
        )
        records[owners[a]]["edges"].append([a, b, z])
    for row in records.values():
        row["edges"].sort()
        row["form"] = contact_form(row["objects"], row["edges"])
        require(row["group"] in row["objects"] and row["pad"] in row["objects"], "missing root")
    return records, regions


def expected_copper(db, pins):
    vias = {}
    tracks = {}
    for i, n, x, y, key, d, first, last in db.execute("""
        SELECT v.id,n.name,v.x,v.y,v.template,v.drill,s.first_layer,s.last_layer
        FROM raw.vias v JOIN raw.via_span s USING(id) JOIN network n ON n.id=v.net WHERE n.pins=1"""):
        k = "V" + str(i)
        require(k not in vias and pins[n]["objects"][k] == [first, last], "wrong via span")
        vias[k] = (n, dict(key=k, xy=[x * 254, y * 254], template=key, source_drill_nm=d * 254))
    for i, n, z, b, w, x, y, u, v, d, chain, segment in db.execute("""
        SELECT p.obj,n.name,p.layer,t.layer,t.width,t.x1,t.y1,t.x2,t.y2,t.dir,p.chain,p.segment
        FROM parent p JOIN network n ON p.wire=n.name JOIN raw.traces t
        ON p.segment=t.segment AND p.chain=t.body AND n.id=t.net AND p.width_nm=254*t.width
        WHERE n.pins=1"""):
        require(
            i not in tracks and not d and z == b + 1 and pins[n]["objects"]["W" + str(chain)] == [z, z],
            "wrong trace",
        )
        tracks[i] = (
            n,
            dict(
                id=i,
                chain="W" + str(chain),
                original=segment,
                layer=z,
                a=[x * 254, y * 254],
                b=[u * 254, v * 254],
                width_nm=w * 254,
            ),
        )
    require((len(vias), len(tracks)) == (356, 98), "missing physical routes")
    return vias, tracks


def scan(board, pins, declared, areas, vias, tracks):
    left = {r["pad"]: n for n, r in pins.items()}
    regions = {}
    z = 0
    with board.open(encoding="ascii") as stream:
        for line in stream:
            if line.startswith("ha:Cu"):
                z = int(line[5:7])
            if "s44_pin=P" in line:
                fields = dict(roundtrip.ATTR.findall(line))
                pad = fields["s44_pin"]
                if pad in left:
                    row = pins[left.pop(pad)]
                    require(
                        fields["term"] == row["terminal"].split(".")[-1]
                        and point(fields) == row["point"],
                        "pin position " + pad,
                    )
            if "s44_net=ANON_" not in line:
                continue
            if line.startswith("ha:polygon."):
                key, body = region_data(line, z, declared, areas)
                require(key not in regions, "duplicate region")
                regions[key] = body
                continue
            fields = dict(roundtrip.ATTR.findall(line))
            if line.startswith("ha:padstack_ref."):
                wire, via = vias.pop(fields["s44_id"])
                require(
                    fields["s44_net"] == wire and point(fields) == via["xy"] and "via" not in pins[wire],
                    "misplaced via",
                )
                pins[wire]["via"] = via
            else:
                require(line.startswith("ha:line."), "unexpected object")
                wire, track = tracks.pop(int(roundtrip.START.match(line)[2]))
                require(
                    fields["s44_net"] == wire
                    and track["layer"] == z
                    and sections.length(fields, "thickness") == track["width_nm"]
                    and point(fields, "1") == track["a"]
                    and point(fields, "2") == track["b"],
                    "changed trace",
                )
                pins[wire]["segments"].append(track)
    require(not (left or tracks or vias) and regions.keys() == declared.keys(), "incomplete master")
    return regions


def summarize(data):
    regions = data["regions"]
    named = data["terminals"]
    forms = Counter()
    erc = set()
    for key, r in named.items():
        require(
            r["symbol"]["terminal"] == r["terminal"] and r["symbol"]["status"] == "REVIEW", "wrong label"
        )
        form = contact_form(r["objects"], r["edges"])
        require(
            form == r["form"]
            and ("V" in form) == bool(r.get("via"))
            and ("W" in form) == bool(r["segments"]),
            "lost physical object",
        )
        forms[form] += 1
        erc.add(r["erc"])
    require(forms == FORM and len(erc) == 655, "wrong singleton inventory")
    for key, r in regions.items():
        rings = r["rings"]
        require(
            r["slot"] is cutout(key, r["layer"], r["source_windows"], len(rings) - 1), "unexpected slot"
        )
        require(r["copper_mm2"] == round(area2(rings) / 2e12, 9), "changed area")
    raw = fsum(r["original_mm2"] for r in regions.values())
    total = fsum(r["copper_mm2"] for r in regions.values())
    slot = regions[SLOT]["trim_mm2"]
    out = dict(
        terminals=len(erc),
        forms=dict(forms),
        regions=len(regions),
        region_networks=len({r["wire"] for r in regions.values()}),
        source_windows=sum(r["source_windows"] for r in regions.values()),
        holes=sum(len(r["rings"]) - 1 for r in regions.values()),
        corners=sum(len(s) for r in regions.values() for s in r["rings"]),
        raw_mm2=round(raw, 6),
        copper_mm2=round(total, 6),
        slot_mm2=slot,
        chord_delta_mm2=round(total + slot - raw, 6),
        max_sagitta_nm=max(r["sagitta_nm"] for r in regions.values()),
        segments=sum(len(r["segments"]) for r in named.values()),
        vias=sum("via" in r for r in named.values()),
        contacts=sum(len(r["edges"]) for r in named.values()),
        index_keys=len(keys(data)),
        region_by_layer=dict(Counter(str(v["layer"]) for v in regions.values())),
        pin_by_side=dict(Counter(str(v["side"]) for v in named.values())),
        by_symbol={
            k: dict(Counter(v["form"] for v in named.values() if v["symbol"]["type"] == k))
            for k in sorted({r["symbol"]["type"] for r in named.values()})
        },
    )
    require(
        (out["regions"], out["region_networks"], out["source_windows"], out["holes"], out["corners"])
        == (845, 13, 543, 544, 211587),
        "region totals",
    )
    return out


def create(catalog, graph, index, labels, windows):
    verdict.seal(ref.HERE)
    master = windows / "S44-R12.lht"
    expected = evidence("catalog12")
    for path in (catalog, graph, index, labels, master):
        require(path.is_file() and not path.is_symlink(), "missing registered input")
    require(
        ref.digest(catalog) == expected["sha256"] and ref.digest(master) == expected["sources"]["R12"],
        "wrong edition",
    )
    with closing(sqlite3.connect(catalog.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("ATTACH ? AS raw", (ledger.registered(index, "R6")[1],))
        db.execute("ATTACH ? AS graph", (trace.checked(graph, 12),))
        meta = dict(db.execute("SELECT * FROM meta"))
        require(
            (meta["contacts"], meta["index"], meta["R12"])
            == (ref.digest(graph), ref.digest(index), ref.digest(master)),
            "edition mismatch",
        )
        pins, declared = inventory(db, pinlegend.read(labels), expect_pins(index, windows))
        areas = raw_regions(db, {int(k[1:]) for k in declared})
        regions = scan(master, pins, declared, areas, *expected_copper(db, pins))
    result = dict(
        source=meta["R12"],
        contact=meta["contacts"],
        index=meta["index"],
        catalog=expected["sha256"],
        labels=ref.digest(labels),
        release="BLOCKED",
        signoff=False,
        terminals=pins,
        regions=regions,
    )
    result["summary"] = summarize(result)
    return result


def serialize(data):
    return (
        json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        + "\n"
    ).encode("utf-8")


def build(catalog, graph, index, labels, windows, dest):
    data = create(catalog, graph, index, labels, windows)
    raw = serialize(data)
    with dest.open("xb") as f:
        f.write(raw)
    return dict(
        source=data["source"],
        release="BLOCKED",
        signoff=False,
        sha256=hashlib.sha256(raw).hexdigest(),
        bytes=len(raw),
        summary=data["summary"],
    )


def reopen(path):
    record = evidence("anonymous")
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size == record["bytes"],
        "missing or changed anonymous data",
    )
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == record["sha256"], "anonymous register mismatch")
    data = json.loads(raw)
    require(
        data["source"] == record["source"] == evidence("model12")["source"]
        and data["release"] == record["release"] == "BLOCKED"
        and data["signoff"] is False
        and record["signoff"] is False
        and data["summary"] == record["summary"] == summarize(data),
        "wrong review data",
    )
    return data


def query(path, term):
    data = reopen(path)
    target = term.strip().upper()
    points = keys(data).get(target)
    require(points, "exact terminal, ANON_, P, A, V or W key required")
    result = []
    for k in points:
        if k.startswith("ANON_"):
            result.append(dict(kind="single_terminal", key=k, **data["terminals"][k]))
        else:
            record = data["regions"][k]
            summary = {field: v for field, v in record.items() if field != "rings"}
            result.append(
                dict(kind="unassigned_copper", key=k, windows=len(record["rings"]) - 1, **summary)
            )
    return dict(
        source=data["source"],
        coordinate_unit="nm",
        frame="BRD",
        status="REVIEW",
        signoff=False,
        release="BLOCKED",
        matches=result,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    create_index = sub.add_parser("build")
    for k in ("catalog", "graph", "index", "labels", "windows", "dest"):
        create_index.add_argument(k, type=Path)
    get = sub.add_parser("find")
    get.add_argument("file", type=Path)
    get.add_argument("term")
    args = vars(parser.parse_args())
    command = args.pop("cmd")
    try:
        result = build(**args) if command == "build" else query(args["file"], args["term"])
    except (ValueError, OSError, KeyError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
