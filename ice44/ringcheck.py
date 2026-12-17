"""Rebuild R12 connectivity under the stronger assumption of no contact on a ringless face."""

import argparse
from collections import Counter
from contextlib import closing
from pathlib import Path
import sqlite3

from . import closure, continuity, ledger, masks, reference as ref, return_paths, trace
from .compare import save
from .geometry import require


def difference(prior, current):
    require(
        prior["model"] == "S44-R11"
        and current["model"] == "S44-R12"
        and prior["profile"] == current["profile"]
        and prior["source"] != current["source"],
        "different base or coverage",
    )
    for r in (prior, current):
        require(
            r["group_and_layer"] is True
            and r["checked_twice"] is True
            and r["release"] == "BLOCKED"
            and r["objects"] == 90054
            and r["drill_faces"] == 1372286
            and r["slot_references"] == 2
            and r["copper_faces"] + r["omissions"] == 1402504,
            "runtime mask inconsistency",
        )
    require(prior["omissions"] == 0 and current["omissions"] == 94360, "incomplete copper deltas")
    return prior["copper_faces"] - current["copper_faces"]


def rebuild(names, members, edges, missing):
    """Omit all lateral contact to SG on each absent ring, including coincident copper fills."""
    mesh = continuity.Mesh(names)
    mesh.members = members
    mesh.parent = {k: k for k in members}
    mesh.faces.update({z: [] for z in range(1, 45)})
    removed = []
    for a, b, z in edges:
        require(
            a != b
            and all(k in members and 1 <= members[k][1] <= z <= members[k][2] <= 44 for k in (a, b)),
            "join outside object",
        )
        if z in missing.get(a, ()) or z in missing.get(b, ()):
            require(
                a.startswith("A")
                and b.startswith("V")
                and names[members[a][0]] == names[members[b][0]] == "SG",
                "unexplained ring contact",
            )
            removed.append((a, b, z))
        else:
            mesh.link(a, b, z)
    require(not mesh.conflicts, "foreign contacts")
    return mesh, removed


def paths(dest, layout):
    uri = dest.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("ATTACH DATABASE ? AS layout", (layout,))
        layers, pins, nets = closure.signal_paths(db)
        require(len(pins) == 4096 and len(nets) == 2048, "missing TSC")
        return return_paths.verify(db)


def run(verified, profile, graph, index, output):
    old, new = masks.facts("runtime11"), masks.facts("runtime12")
    prior, model = masks.facts("model11"), masks.facts("model12")
    require(
        prior["roundtrip"]["sha256"] == model["roundtrip"]["sha256"]
        and prior["verified_prototypes"] == model["verified_prototypes"]
        and prior["source"] == model["predecessor"] == old["source"]
        and model["source"] == new["source"]
        and new["profile"] == ref.digest(profile),
        "edits outside the mask scope",
    )
    diff = difference(old, new)
    _, omissions = masks.design(verified, profile)
    parent = trace.record(11, True)
    require(
        parent["source"] == old["source"] and not parent["normal"]["foreign_overlaps"],
        "not the signed profile",
    )
    with closing(sqlite3.connect(trace.checked(graph, 11, True), uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        names = dict(db.execute("SELECT id,name FROM nets"))
        prior_members = db.execute(
            "SELECT k,net,first,last,pin,root FROM node ORDER BY rowid"
        ).fetchall()
        members = {k: (n, a, b, p) for k, n, a, b, p, root in prior_members}
        mesh, removed = rebuild(
            names, members, db.execute("SELECT a,b,layer FROM joins ORDER BY rowid"), omissions
        )
        require(
            len(removed) == 36506 and len(mesh.bridges) + len(removed) == parent["normal"]["contacts"],
            "unexpected removed contacts",
        )
        require(
            all(mesh.find(k) == root for k, *_, root in prior_members),
            "changed isolation or connectivity",
        )
    normal = continuity.summary(mesh)
    require(normal == dict(parent["normal"], contacts=len(mesh.bridges)), "topology changed")
    output.mkdir()
    dest = output / "contacts.sqlite"
    continuity.export(mesh, dest, True, True)
    with closing(sqlite3.connect(dest)) as db, db:
        db.executemany(
            "INSERT INTO sources VALUES (?,?)",
            [
                ("S44-R12.lht", model["source"]),
                ("via_faces.tsv", new["profile"]),
                ("profile-contacts", parent["graph"]),
            ],
        )
    witnesses = paths(dest, ledger.registered(index, "R6")[1])
    save(output / "routes.json", witnesses)
    save(output / "removed.json", removed)
    require(
        ref.digest(output / "routes.json") == masks.facts("returns")["witnesses"],
        "a TSC return candidate changed",
    )
    result = dict(
        model="S44-R12",
        source=model["source"],
        graph=ref.digest(dest),
        previous=parent["graph"],
        normal=normal,
        mode="omit contact on absent rings",
        coverage=diff,
        excluded=len(removed),
        by_layer=dict(Counter(z for a, b, z in removed)),
        removed=ref.digest(output / "removed.json"),
        paths=2048,
        pins=4096,
        sg_vias=4096,
        direct_taps=12288,
        returns=ref.digest(output / "routes.json"),
        release="BLOCKED",
        electrical_signoff=False,
    )
    save(output / "ringcheck.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("verified", "profile", "graph", "index", "output"):
        parser.add_argument(name, type=Path)
    print(run(**vars(parser.parse_args())))
