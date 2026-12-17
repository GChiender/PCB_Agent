"""Verify only the requested conductivity changes on the R11 practice board."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
from . import (
    continuity,
    guided,
    islands,
    ledger,
    necks,
    pcicheck,
    reference as ref,
    separation,
    trace,
    wcheck,
    widen,
)
from .compare import rows, save
from .geometry import require


def retained(before, after, dots, added):
    gone = {(*sorted(k.split()), p["layer"]) for k, p in dots.items()}
    old = [(a, b, z) for a, b, z in before if (*sorted((a, b)), z) not in gone]
    new = set(added)
    require(
        len(old) + len(gone) == len(before) and len(new) == len(added) and not new.intersection(old),
        "incomplete expected graph",
    )
    require(
        [r for r in after if r not in new] == old
        and len(after) == len(old) + len(new)
        and new.issubset(after),
        "changed contact outside cleanup scope",
    )
    return len(old)


def compare(prior, current, removed):
    expected = {
        int(z): [r for r in rows if not removed.intersection(r[:2])] for z, rows in prior.items()
    }
    require(expected == current, "unexplained near-neighbour change")
    return sum(map(len, current.values()))


def install(mesh, proof):
    import shapely as sh

    drops = proof["drop"]
    adjacent = {}
    for z, items in mesh.faces.items():
        mesh.faces[z] = [(k, s) for k, s in items if k not in drops]
        near = [(k, p) for k, p in items if k in drops]
        if not near:
            continue
        for k, shape in near:
            require(
                drops[k]["layer"] == z
                and abs(drops[k]["area_mm2"] - shape.area) < 1e-10
                and not shape.interiors,
                "different copper",
            )
            limit = shape.envelope
            for side in (z - 1, z + 1):
                for name, g in mesh.faces[side]:
                    if name.startswith("W") and limit.intersects(g) and shape.intersects(g):
                        net = mesh.names[mesh.members[name][0]]
                        adjacent.setdefault(k, []).append(
                            dict(
                                path=name,
                                net=net,
                                layer=side,
                                area_mm2=round(shape.intersection(g).area, 10),
                            )
                        )
    for name in drops:
        require(
            mesh.parent.pop(name) == name and mesh.members.pop(name)[3] is None,
            "removed terminal or joined region",
        )
    front = dict(mesh.faces[1])
    added = []
    for pin, (label, region, net, obj, pts) in islands.FEEDS.items():
        n = mesh.members[region][0]
        require(mesh.members[pin][0] == n and mesh.names[n] == net, "feed net mismatch")
        shape, detail = islands.contained(
            sh.set_precision(front[pin], 1e-6), sh.set_precision(front[region], 1e-6), pts, islands.WIDTH
        )
        require(all(proof["proof"][label][key] == v for key, v in detail.items()), "inconsistent feed")
        wire = "W_FEED" + str(obj)
        for k, part in front.items():
            if shape.intersects(part):
                require(mesh.members[k][0] == n, "foreign touch")
                added.append((*sorted((k, wire)), 1))
        require({pin, region} <= {a for a, b, z in added if b == wire}, "incomplete connection")
        mesh.add(wire, n, 1, 1, shape)
    return adjacent, added


def run(verified, guide, faces, graph, pcie, parents, output, board, profile=False):
    candidate = widen.evidence("islands")
    prev = trace.record(10, profile)
    require(
        ref.digest(board / "S44-R11.lht") == candidate["source"]
        and ref.digest(board / "points.json") == candidate["markers"]
        and prev["source"] == candidate["parent"],
        "different R11 geometry",
    )
    proof = ledger.read(board / "points.json")
    uri = trace.checked(graph / "contacts.sqlite", 10, profile)
    require(ref.digest(graph / "near.json") == prev["near"], "different near list")
    _, data = pcicheck.read(pcie)
    mesh = pcicheck.foundation(verified, guide, faces, profile)
    pcicheck.install(mesh, data["paths"])
    layers = wcheck.install(mesh, verified, widen.read(parents)[1], widen.evidence("balance")["proof"])
    require(
        {str(z): v for z, v in wcheck.measure(layers).items()} == prev["widths"], "different width study"
    )
    crossings, added = install(mesh, proof)
    high = ref.expected()
    active = [p for items in crossings.values() for p in items if p["net"] in high]
    output.mkdir()
    save(output / "affected.json", crossings)
    print(
        "adjacent wire projections",
        len(crossings),
        "TSC",
        len(active),
        "new contacts",
        added,
        flush=True,
    )
    mesh.solve()
    normal = continuity.summary(mesh)
    require(
        not mesh.conflicts
        and normal["split"] == 0
        and normal["joined"] == 5182
        and normal["uncontacted_groups"] == prev["normal"]["uncontacted_groups"],
        "changed connectivity",
    )
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        before = db.execute("SELECT a,b,layer FROM joins ORDER BY rowid").fetchall()
        kept = retained(before, mesh.bridges, proof["points"], added)
        del before
        require(
            not [k for k, v in mesh.nets().items() if v["name"] and v["islands_without_pins"]],
            "new isolated named groups",
        )
    dest = output / "contacts.sqlite"
    continuity.export(mesh, dest, candidate=True, corrected=True)
    with closing(sqlite3.connect(dest)) as db, db:
        db.execute("INSERT INTO sources VALUES (?,?)", ("S44-R11.lht", candidate["source"]))
    print("retained", kept, "contacts", normal["contacts"], flush=True)
    anchors = {"P" + k for k, code, *rest in rows(verified / "tables", "pads") if code == "S001X001-NSM"}
    reduced, delta = necks.offset(mesh, guided.RULES["shrink"] / 2, anchors=anchors)
    sensitivity, details = necks.findings(mesh, reduced, delta, dest)
    require(
        sensitivity["summary"]["joined"] == 5182
        and not sensitivity["separated_nets"]
        and sensitivity["markers_uncovered"] == 0
        and not sensitivity["affected_tsc"],
        "lost robustness",
    )
    save(output / "separated.json", details)
    print("inward", sensitivity["removed"], flush=True)
    owners = {k: v[0] for k, v in mesh.members.items()}
    near = {}
    for z, items in sorted(mesh.faces.items()):
        found = separation.sweep(items, owners, 0.082)
        near[z] = [[a, b, round(gap, 10)] for (a, b), gap in sorted(found.items())]
        if found:
            print(z, len(found), min(found.values()), flush=True)
    count = compare(ledger.read(graph / "near.json"), near, set(proof["drop"]))
    save(output / "near.json", near)
    metrics = dict(
        model="S44-R11",
        source=candidate["source"],
        mode=prev["mode"],
        graph=ref.digest(dest),
        previous=prev["graph"],
        normal=normal,
        contacts_preserved=kept,
        removed=len(proof["points"]),
        added=added,
        projected_faces=len(crossings),
        projected_paths=sum(map(len, crossings.values())),
        projected_tsc=len(active),
        affected=ref.digest(output / "affected.json"),
        sensitivity=sensitivity,
        details=ref.digest(output / "separated.json"),
        min_gap_mm=min(g for batch in near.values() for a, b, g in batch),
        below_rule=0,
        pairs_within_082=count,
        near=ref.digest(output / "near.json"),
        release="BLOCKED",
        electrical_signoff=False,
    )
    require(metrics["min_gap_mm"] > separation.LIMIT + separation.BAND, "lost spacing")
    save(output / "finalcheck.json", metrics)
    return metrics


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("verified", "guide", "faces", "graph", "pcie", "parents", "output", "board"):
        p.add_argument(arg, type=Path)
    p.add_argument("--profile", action="store_true")
    run(**vars(p.parse_args()))
