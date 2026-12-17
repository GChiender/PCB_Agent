"""Audit each barrel's actual layer mask alongside the native uniform via envelope."""

import argparse
from collections import Counter
from contextlib import closing
from pathlib import Path
import sqlite3

from . import assembly, continuity, lands, ledger, reference as ref, refined, trace
from .compare import rows, save
from .geometry import require


def profile(group, d, w, start, stop, flags):
    require(len(group) == stop - start + 1 and 1 <= start < stop <= 44 and 0 < d < w, "via stack bounds")
    missing = []
    for z, row in enumerate(group[::-1] if flags == 48 else group, start):
        require(row[1] == d, "drill mismatch")
        kind, width, height = row[7:10]
        if (kind, width, height) == (0, 0, 0):
            require(start < z < stop, "missing outer land")
            missing.append(z)
        else:
            require(kind == 2 and width == height == w, "nonuniform via shape")
    return tuple(missing)


def apertures(folder):
    catalog = lands.Catalog(folder)
    codes = {k: code for k, _, x, y, kind, flags, code, *rest in rows(folder, "vias")}
    for k, n, x, y, a, b, d, w, flags, _ in assembly.holes(folder):
        code = codes[k]
        omitted = profile(catalog.groups[code], d, w, a, b, flags)
        yield "V" + k, n, code, x, y, a, b, d, w, omitted


def replace(mesh, marks):
    import shapely as sh

    disks = {k: sh.Point(x, y).buffer(drill / 2, quad_segs=16) for k, (_, x, y, drill) in marks.items()}
    changed = 0
    for z, items in mesh.faces.items():
        for i, (k, poly) in enumerate(items):
            if k in marks and z in marks[k][0]:
                require(poly.contains(disks[k]) and poly.area > disks[k].area, "barrel outside land")
                items[i] = (k, disks[k])
                changed += 1
    require(
        changed == sum(len(row[0]) for row in marks.values()),
        "barrel on missing layer or duplicate entry",
    )
    return changed


def affected(marks, a, b, z):
    return (a in marks and z in marks[a][0]) or (b in marks and z in marks[b][0])


def audit(verified, guide, faces, original, output):
    require(ledger.guide_check(guide) == "R6", "R6 paths required")
    model = refined.model(verified, guide, faces, True)
    mesh = continuity.read(verified, guide, model)
    output.mkdir()
    marks = {}
    families = Counter()
    layers = Counter()
    per_layer = Counter()
    network = Counter()
    rings = Counter()
    with (output / "via_faces.tsv").open("x") as dst:
        dst.write("id\tnet\tprofile\tx\ty\tfirst\tlast\tdrill\tland\tabsent_layers\n")
        for k, n, code, x, y, a, b, d, w, missing in apertures(verified / "tables"):
            require(mesh.members[k][:3] == (n, a, b), "changed via identity")
            families[code] += 1
            per_layer.update(range(a, b + 1))
            rings[(w - d) // 2] += 1
            if missing:
                network[mesh.names[n] or "<anonymous>"] += 1
                marks[k] = (missing, x * ref.UNIT, y * ref.UNIT, d * ref.UNIT)
                layers.update(missing)
            print(k, n, code, x, y, a, b, d, w, ",".join(map(str, missing)), sep="\t", file=dst)
    omissions = replace(mesh, marks)
    require(
        len(families) == 17
        and sum(families.values()) == 55673
        and len(marks) == 9436
        and omissions == 94360
        and set(layers) == {3, 5, 7, 9, 11, 16, 18, 20, 22, 24},
        "unexpected via coverage",
    )
    with closing(sqlite3.connect(trace.checked(original, 6), uri=True)) as sql:
        before = set(sql.execute("SELECT a,b,layer FROM joins"))
        require(len(before) == 866607, "R6 topology")
    mesh.solve()
    graph = output / "contacts.sqlite"
    continuity.export(mesh, graph, True, True)
    after = set(mesh.bridges)
    diff = before - after
    require(
        not mesh.conflicts and after <= before and all(affected(marks, *r) for r in diff),
        "unexpected gains or losses",
    )
    save(output / "lost.json", sorted(diff))
    result = continuity.summary(mesh)
    # A limit case: remove every tap on a no-pad face, including taps to same-net copper.
    # The via itself remains continuous from its first to last layer.
    strict = continuity.Mesh(mesh.names)
    strict.members = mesh.members
    strict.parent = {k: k for k in mesh.members}
    strict.faces = mesh.faces
    touched = Counter()
    for a, b, z in sorted(before):
        if affected(marks, a, b, z):
            touched[a[0] + b[0]] += 1
        else:
            strict.link(a, b, z)
    minimum = continuity.summary(strict)
    return dict(
        model="S44-R6",
        vias=sum(families.values()),
        families=dict(families),
        lands=sum(per_layer.values()) - omissions,
        faces=sum(per_layer.values()),
        affected_vias=len(marks),
        profiles=ref.digest(verified / "tables/profiles.tsv"),
        missing=omissions,
        absent_by_layer=dict(layers),
        affected_nets=dict(network),
        annular_raw=dict(rings),
        native_contacts=len(before),
        native_contacts_on_omitted_faces=dict(touched),
        changed=len(diff),
        changed_by_kind=dict(Counter(a[0] + b[0] for a, b, z in diff)),
        changed_by_layer=dict(Counter(z for a, b, z in diff)),
        barrel_proxy=result,
        no_taps_bound=minimum,
        original=ref.digest(original),
        graph=ref.digest(graph),
        mapping=ref.digest(output / "via_faces.tsv"),
        removed=ref.digest(output / "lost.json"),
        release="BLOCKED",
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("verified", "guide", "faces", "original", "output"):
        ap.add_argument(name, type=Path)
    args = ap.parse_args()
    result = audit(**vars(args))
    save(args.output / "viafaces.json", result)
    print(result["changed"], result["barrel_proxy"]["joined"], result["no_taps_bound"]["joined"])
