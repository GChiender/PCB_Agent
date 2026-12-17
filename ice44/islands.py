"""Resolve point-only plane contacts and separately test two native pad/region reports."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import sqlite3
from . import assembly, continuity, layout, locate, reference as ref, refined, roundtrip, trace, widen
from .compare import rows, save
from .geometry import require

# Feeds are a second encoding of an already solid connection. They are not added conductor area.
FEEDS = {
    "P789951": (
        "L134.2",
        "A3583468",
        "XP1R8V_PCIE_MUX",
        2000002,
        ((164.7952, 250.19), (164.7952, 251.206)),
    ),
    "P85318": (
        "PR611.1",
        "A3692873",
        "XP3R3V_SMB_BST_R",
        2000003,
        ((33.556956, 248.939558), (32.540956, 248.939558)),
    ),
}
WIDTH = 0.381


def dry(geo, links):
    import shapely as sh

    contacts = defaultdict(set)
    only = defaultdict(set)
    points = {}
    for a, b, z in links:
        contacts[a].add(b)
        contacts[b].add(a)
        if not a.startswith("A") or not b.startswith("A"):
            continue
        g = geo[a].intersection(geo[b])
        if g.area > 0:
            continue
        require(not g.is_empty and g.geom_type in ("Point", "MultiPoint"), "unresolved boundary")
        key = " ".join(sorted((a, b)))
        require(key not in points, "duplicate pair")
        points[key] = dict(layer=z, touch=sorted(sh.get_coordinates(g).round(6).tolist()))
        only[a].add(b)
        only[b].add(a)
    fragments = {}
    for k in sorted(only):
        if only[k] != contacts[k]:
            continue
        p = geo[k]
        require(p.is_valid and p.area < 0.13 and not p.interiors, "nonlocal artwork")
        fragments[k] = dict(
            vertices=int(sh.get_num_coordinates(p)) - 1,
            area_mm2=round(p.area, 12),
            bounds=[round(x, 6) for x in p.bounds],
        )
    return points, fragments


def contained(pad, plane, endpoints, w):
    import shapely as sh

    track = sh.LineString(endpoints)
    require(track.length > w > 0 and pad.centroid.distance(sh.Point(endpoints[0])) < 1e-7, "not centred")
    shape = track.buffer(w / 2, quad_segs=32)
    require(
        plane.covers(shape) and plane.covers(pad) and not pad.covers(sh.Point(endpoints[-1])),
        "would create copper",
    )
    shrunk = [s.buffer(-0.0127) for s in (pad, shape, plane)]
    require(
        all(
            a.intersection(b).area > 0.01
            for a, b in ((shrunk[0], shrunk[1]), (shrunk[1], shrunk[2]), (shrunk[0], shrunk[2]))
        ),
        "weak attachment",
    )
    return shape, dict(
        contact_mm2=round(plane.intersection(pad).area, 10),
        new_mm2=round((shape - plane).area, 10),
        reduced_contact_mm2=round(shrunk[0].intersection(shrunk[-1]).area, 10),
        feed_width_mm=w,
        length_mm=round(track.length, 8),
        reduced_feed_mm2=round(shrunk[0].intersection(shrunk[1]).area, 10),
    )


def focus(info, points):
    count = 0
    for row in info["findings"]:
        if row["at"] is not None:
            continue
        pair = sorted(
            info["objects"][o if o in info["objects"] else str(o)]["key"]
            for side in row["sides"]
            for o in side
        )
        record = points.get(" ".join(pair))
        require(
            len(pair) == 2
            and row["kind"] == "broken net"
            and record
            and row["layer"] == record["layer"]
            and record["touch"],
            "no matching point contact",
        )
        row["at"] = record["touch"][0]
        row["points"] = record["touch"]
        count += 1
    return count


def review(verified, guide, faces, graph):
    import shapely as sh

    model = refined.model(verified, guide, faces, True)
    with closing(sqlite3.connect(trace.checked(graph, 6), uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        links = db.execute(
            "SELECT a,b,layer FROM joins WHERE a LIKE 'A%' OR b LIKE 'A%' ORDER BY rowid"
        ).fetchall()
    wanted = {name for a, b, z in links if a[0] == b[0] == "A" for name in (a, b)}
    wanted.update(r[1] for r in FEEDS.values())
    geo = {}
    level = {}
    for z, k, n, g, *_ in model.sheets():
        key = "A" + str(k)
        if key in wanted:
            geo[key] = g
            level[key] = z
    require(wanted == geo.keys(), "missing comparison region")
    points, drop = dry(geo, links)
    require(
        len(points) == 207
        and len(drop) == 141
        and all(set(key.split()) & drop.keys() for key in points),
        "unexpected point grouping",
    )
    for k in drop:
        drop[k]["layer"] = level[k]
    folder = verified / "tables"
    pad_mesh = continuity.Mesh(dict(rows(folder, "nets")))
    for k, part, n, label, xy, side, angle, profile, *_ in assembly.pins(folder):
        if "P" + k not in FEEDS:
            continue
        name, body, wire, _, _ = FEEDS["P" + k]
        require(
            label == name and not side and pad_mesh.names[n] == wire and level[body] == 1,
            "wrong terminal or zone",
        )
        model.mesh_pin(pad_mesh, k, n, 1, 1, xy, side, angle, profile, label)
    proof = {}
    for pin, pad in pad_mesh.faces[1]:
        name, region, wire, obj, endpoints = FEEDS[pin]
        pad = sh.set_precision(pad, 1e-6)
        zone = sh.set_precision(geo[region], 1e-6)
        _, detail = contained(pad, zone, endpoints, WIDTH)
        proof[name] = dict(detail, region=region, net=wire, key=pin, editor_id=obj)
    require(len(proof) == 2, "missing contact evidence")
    return dict(points=points, drop=drop, proof=proof)


def feeds():
    for name, region, wire, obj, endpoints in FEEDS.values():
        (a, b), (c, d) = endpoints
        yield (
            f"ha:line.{obj} {{ x1={layout.mm(b)}; y1={layout.mm(a)}; x2={layout.mm(d)}; y2={layout.mm(c)}; thickness={layout.mm(WIDTH)}; "
            f"clearance=0mm; ha:flags {{ clearline=0; }} ha:attributes {{ s44_net={wire}; s44_source=FEED11; }} }}\n"
        )


def apply(lines, drop):
    pending = set(drop)
    z = None
    title = placed = False
    for row in lines:
        if row.startswith("ha:meta "):
            require(not title and "title={S44-R10 |" in row, "expected R10")
            row = row.replace("S44-R10 |", "S44-R11 |")
            title = True
        if m := locate.LAYER.match(row):
            z = int(m[1])
        if row.startswith("ha:polygon."):
            key = "A" + dict(roundtrip.ATTR.findall(row[-340:]))["s44_region"][1:]
            if key in drop:
                require(
                    key in pending
                    and z == drop[key]["layer"]
                    and len(roundtrip.RING.findall(row)) == drop[key]["vertices"] + 1,
                    "invalid island address",
                )
                pending.remove(key)
                continue
        yield row
        if row.startswith("ha:Cu01_TOP "):
            require(title and not placed, "duplicate top")
            placed = True
            yield from feeds()
    require(not pending and placed, "unverified island removal")


def draw(verified, guide, faces, graph, origin, output):
    model = widen.evidence("model10")
    require(
        ref.digest(origin) == model["source"] == widen.evidence("balance")["source"]
        and model["release"] == "BLOCKED",
        "wrong source",
    )
    result = review(verified, guide, faces, graph)
    drop = result["drop"]
    output.mkdir()
    save(output / "points.json", result)
    board = output / "S44-R11.lht"
    with origin.open() as src, board.open("x") as target:
        target.writelines(apply(src, drop))
    model.pop("verified_prototypes")
    model.pop("roundtrip")
    model.update(revision="S44-R11", predecessor=model["source"], source=ref.digest(board))
    for r in drop.values():
        item = model["layers"][r["layer"] - 1]
        item["regions"] -= 1
        item["vertices"] -= r["vertices"]
    model["layers"][0]["feed_lines"] = len(FEEDS)
    report = dict(
        revision=model["revision"],
        parent=model["predecessor"],
        reference_graph=ref.digest(graph),
        source=model["source"],
        markers=ref.digest(output / "points.json"),
        removed_faces=len(drop),
        point_only=len(result["points"]),
        layers=Counter(v["layer"] for v in drop.values()),
        removed_area_mm2=round(sum(v["area_mm2"] for v in drop.values()), 10),
        removed_vertices=sum(v["vertices"] for v in drop.values()),
        feeds=result["proof"],
        release="BLOCKED",
        electrical_signoff=False,
    )
    save(output / "model.json", model)
    save(output / "islands.json", report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("verified", "guide", "faces", "graph", "origin", "output"):
        p.add_argument(name, type=Path)
    print(draw(**vars(p.parse_args())))
