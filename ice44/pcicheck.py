"""Evaluate the isolated PCIe experiment against the full R7 geometry."""

import argparse
from collections import Counter
from contextlib import closing
from itertools import pairwise
from pathlib import Path
import sqlite3

from . import continuity, guided, ledger, necks, pcie, reference as ref
from . import refined, separation, stitch, trace, viafaces
from .compare import rows, save
from .geometry import require


def project(old, new, planes):
    """Projected copper beyond the adjacent SG region, including launch windows."""
    import shapely as sh

    require(planes, "no adjacent SG area")
    bbox = sh.envelope(sh.union_all([old.envelope, new.envelope])).buffer(0.1).envelope
    sg = sh.union_all([g.intersection(bbox) for g in planes if g.intersects(bbox)])
    a, b = old - sg, new - sg
    return dict(
        before_mm2=round(a.area, 10),
        after_mm2=round(b.area, 10),
        newly_outside_mm2=round((b - a).area, 10),
    )


def preserved(before, actual):
    require(before == actual, "changed witness vertices or layers")
    return len(before)


def read(board):
    data = pcie.evidence("pcie")
    require(
        data["parent"] == pcie.evidence("model7")["source"]
        and ref.digest(board / "S44-R8.lht") == data["source"]
        and ref.digest(board / "adjustment.json") == data["changes"],
        "wrong experiment",
    )
    return data, ledger.read(board / "adjustment.json")


def install(mesh, paths):
    import shapely as sh

    projections = {}
    scopes = Counter()
    for z, items in mesh.faces.items():
        for i, (k, shape) in enumerate(items):
            if k not in paths:
                continue
            path = paths[k]
            name = path["net"]
            require(mesh.names[mesh.members[k][0]] == name and z == path["layer"], "wrong body")

            def make(key):
                return continuity.paths(
                    [(pair, w) for pair, w in zip(pairwise(path[key]), path["widths"], strict=True)]
                )

            old = make("old_points")
            new = make("points")
            require(
                old.is_valid
                and new.is_valid
                and new.geom_type == "Polygon"
                and sh.hausdorff_distance(old, shape) < 0.00001,
                "registration error on " + k,
            )
            items[i] = (k, new)
            scopes[z] += 1
            projections[name] = {}
            for n in [z - 1, z + 1]:
                planes = [
                    g
                    for body, g in mesh.faces[n]
                    if body.startswith("A") and mesh.names[mesh.members[body][0]] == "SG"
                ]
                projections[name][n] = project(old, new, planes)
    require(scopes == {5: 4, 9: 4, 11: 4} and len(projections) == 12, "incomplete PCIe replacements")
    return projections


def screen(near, expected):
    keys = {item for pair in expected for item in pair}
    gaps = {}
    for z, batch in near.items():
        for a, b, d in batch:
            require(d > separation.LIMIT + separation.BAND, "unresolved near limit")
            if a in keys or b in keys:
                key = tuple(sorted((a, b)))
                require(
                    expected.get(key) == z and key not in gaps and d > 0.080,
                    "unexpected neighbour of changed path",
                )
                gaps[key] = d
    require(gaps.keys() == expected.keys(), "missing coupled pair")
    return sorted(gaps.values())


def foundation(verified, guide, faces, profile):
    require(ledger.guide_check(guide) == "R6", "wrong TSC")
    prev = trace.record(7, profile)
    mesh = continuity.read(verified, guide, refined.model(verified, guide, faces, True))
    if profile:
        marks = {
            k: (absent, x * ref.UNIT, y * ref.UNIT, d * ref.UNIT)
            for k, n, code, x, y, a, b, d, w, absent in viafaces.apertures(verified / "tables")
            if absent
        }
        require(viafaces.replace(mesh, marks) == 94360, "wrong layer profile")
    require(stitch.attach(mesh, *stitch.sites(verified)) == prev["local"], "E99 drift")
    return mesh


def verify_mesh(mesh, verified, output, uri, prev, report):
    mesh.solve()
    normal = continuity.summary(mesh)
    require(not mesh.conflicts and normal == prev["normal"], "new overlap or missing join")
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        count = preserved(
            db.execute("SELECT a,b,layer FROM joins ORDER BY rowid").fetchall(), mesh.bridges
        )
    print("joins", count, flush=True)
    dest = output / "contacts.sqlite"
    continuity.export(mesh, dest, candidate=True, corrected=True)
    with closing(sqlite3.connect(dest)) as db, db:
        db.execute("INSERT INTO sources VALUES (?,?)", (report["revision"] + ".lht", report["source"]))
    anchors = {"P" + k for k, code, *rest in rows(verified / "tables", "pads") if code == "S001X001-NSM"}
    reduced, delta = necks.offset(mesh, guided.RULES["shrink"] / 2, anchors=anchors)
    proof, details = necks.findings(mesh, reduced, delta, dest)
    save(output / "separated.json", details)
    require(
        prev["sensitivity"] == proof and ref.digest(output / "separated.json") == prev["details"],
        "new sensitivity",
    )
    print("inward test", proof["summary"]["joined"], flush=True)
    nets = {k: v[0] for k, v in mesh.members.items()}
    near = {}
    for z, items in sorted(mesh.faces.items()):
        radius = 0.082
        found = separation.sweep(items, nets, radius)
        near[z] = [[a, b, round(d, 10)] for (a, b), d in sorted(found.items())]
        if found:
            print(z, len(found), min(found.values()), flush=True)
    save(output / "near.json", near)
    require(
        all(d > separation.LIMIT + separation.BAND for batch in near.values() for _, _, d in batch),
        "near-clearance violation",
    )
    return dict(
        model=report["revision"],
        source=report["source"],
        graph=ref.digest(dest),
        previous=prev["graph"],
        mode=prev["mode"],
        contacts_preserved=count,
        normal=normal,
        sensitivity=proof,
        details=ref.digest(output / "separated.json"),
        near=ref.digest(output / "near.json"),
        pairs_within_082=sum(map(len, near.values())),
        min_gap_mm=min(d for batch in near.values() for a, b, d in batch),
        below_rule=0,
        release="BLOCKED",
        electrical_signoff=False,
    )


def run(verified, guide, faces, graph, board, output, profile=False):
    report, data = read(board)
    prev = trace.record(7, profile)
    require(ledger.guide_check(guide) == "R6", "wrong TSC")
    uri = trace.checked(graph, 7, profile)
    mesh = foundation(verified, guide, faces, profile)
    windows = install(mesh, data["paths"])
    output.mkdir()
    save(output / "windows.json", windows)
    print(
        "reference projection",
        sum(v["newly_outside_mm2"] for row in windows.values() for v in row.values()),
        flush=True,
    )
    stats = verify_mesh(mesh, verified, output, uri, prev, report)
    near = {int(k): v for k, v in ledger.read(output / "near.json").items()}
    by_name = {rec["net"]: key for key, rec in data["paths"].items()}
    affected = {tuple(sorted(by_name[n] for n in rec["names"])): rec["layer"] for rec in report["pairs"]}
    gaps = screen(near, affected)
    r = dict(
        stats,
        clearances=gaps,
        windows=ref.digest(output / "windows.json"),
        newly_outside_mm2=round(
            sum(v["newly_outside_mm2"] for row in windows.values() for v in row.values()), 10
        ),
    )
    save(output / "pcicheck.json", r)
    return r


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("verified", "guide", "faces", "graph", "board", "output"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--profile", action="store_true")
    print(run(**vars(ap.parse_args())))
