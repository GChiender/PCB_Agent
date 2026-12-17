"""Test R9 against the R8 contact graph and adjacent return regions."""

import argparse
from collections import defaultdict
from itertools import groupby
from pathlib import Path

from . import balance, continuity, pcicheck, reference as ref, separation, trace, widen
from .compare import save, segments
from .geometry import require
from .trunk import section


def openings(area, paths, *, permit_exterior=False):
    import shapely as sh
    import numpy as np

    outline = sh.Polygon(area.exterior)
    sh.prepare(outline)
    holes = sh.polygons(sh.get_interior_ring(area, np.arange(len(area.interiors))))
    tree = sh.STRtree(holes)
    result = {}
    for name, (a, b) in paths.items():
        out = [shape - outline if not outline.covers(shape) else sh.Polygon() for shape in (a, b)]
        require(permit_exterior or all(item.is_empty for item in out), "outside plane boundary")
        first, second = [set(map(int, tree.query(p, predicate="intersects"))) for p in (a, b)]
        change = b - a
        gain = [change.intersection(holes[i]).area for i in sorted(second)]
        result[name] = dict(
            prior=sorted(first),
            new=sorted(second - first),
            lost=sorted(first - second),
            extra_mm2=round(sum(gain), 10),
            outer_before_mm2=round(out[0].area, 10),
            outer_after_mm2=round(out[1].area, 10),
        )
    return result


def gap(rows, owners, keys, radius=0.4):
    import shapely as sh

    require(keys and keys <= {k for k, s in rows}, "missing modified net")
    names, shapes = zip(*separation.pieces(rows))
    tree = sh.STRtree(shapes)
    result = {}
    for k, shape in rows:
        if k not in keys:
            continue
        others = [
            int(i)
            for i in tree.query(shape, predicate="dwithin", distance=radius)
            if owners[names[i]] != owners[k]
        ]
        d, other = min(
            (
                (float(val), names[i])
                for i, val in zip(others, sh.distance(shape, tree.geometries[others]))
            ),
            default=(radius, None),
        )
        require(d > separation.LIMIT + separation.BAND, "unsafe neighbour")
        result[k] = (round(d, 9), other)
    return result


def install(mesh, verified, chains, patch=None):
    import shapely as sh

    design = {}
    for index, batch in groupby(segments(verified / "tables"), key=lambda row: row[0]):
        k = "W" + str(index)
        if k not in chains:
            continue
        sections = [section(row) for row in batch]
        updated = widen.profile(sections)
        if patch and k == balance.PATH:
            updated = balance.sections(updated, patch)
        design[k] = (continuity.paths(sections), continuity.paths(updated))
    require(chains.keys() == design.keys(), "missing path")
    groups = defaultdict(dict)
    owners = {k: n for k, (n, a, b, p) in mesh.members.items()}
    for z in sorted(widen.SCOPE):
        items = mesh.faces[z]
        for i, (k, shape) in enumerate(items):
            if k not in design:
                continue
            a, b = design[k]
            require(
                chains[k] == (z, mesh.names[owners[k]])
                and sh.equals_exact(a, shape, 1e-10)
                and b.is_valid
                and b.geom_type == "Polygon"
                and b.area > a.area,
                "changed line or incorrect registration",
            )
            items[i] = (k, b)
            groups[z][k] = (a, b)
    require(sum(map(len, groups.values())) == len(chains), "missing width change")
    result = {}
    for z, changes in sorted(groups.items()):
        nearest = gap(mesh.faces[z], owners, set(changes))
        touched = {}
        for n in (z - 1, z + 1):
            planes = [
                (body, g)
                for body, g in mesh.faces[n]
                if body.startswith("A") and mesh.names[owners[body]] == "SG"
            ]
            key, plane = max(planes, key=lambda kv: kv[1].area)
            require(
                plane.area > 70000 and all(g.area < 1 for body, g in planes if body != key),
                "unknown reference regions",
            )
            touched[n] = dict(sg=key, projection=openings(plane, changes, permit_exterior=True))
        result[z] = dict(gaps=nearest, adjacent=touched)
        print(z, len(nearest), min(d for d, k in nearest.values()), flush=True)
    return result


def measure(layers):
    stats = {}
    for z, group in layers.items():
        items = [c for plane in group["adjacent"].values() for c in plane["projection"].values()]
        gaps = group["gaps"]
        delta = sum(i["outer_after_mm2"] - i["outer_before_mm2"] for i in items)
        stats[z] = dict(
            paths=len(gaps),
            min_mm=min(d for d, other in gaps.values()),
            within_040=sum(other is not None for d, other in gaps.values()),
            extra_outside_mm2=round(delta, 10),
            prior_exterior=sum(i["outer_before_mm2"] > 0 for i in items),
            after_exterior=sum(i["outer_after_mm2"] > 0 for i in items),
            extra_open_mm2=round(sum(i["extra_mm2"] for i in items), 10),
            prior=sum(len(i["prior"]) for i in items),
            newly_touched=sum(len(i["new"]) for i in items),
            lost=sum(len(i["lost"]) for i in items),
        )
    return stats


def run(verified, guide, faces, graph, prior, parents, candidate, output, profile=False, balanced=False):
    report = widen.evidence("widen")
    require(
        ref.digest(candidate / "S44-R9.lht") == report["source"]
        and report["parent"] == widen.evidence("model8")["source"]
        and ref.digest(parents) == report["parents"],
        "wrong candidate or width parent",
    )
    _, chains = widen.read(parents)
    patch = None
    if balanced:
        parent = report
        report = widen.evidence("balance")
        patch = balance.route(verified)
        require(
            parent["source"] == report["parent"]
            and ref.digest(balanced / "S44-R10.lht") == report["source"],
            "changed balanced file",
        )
        import json

        require(json.loads(json.dumps(patch)) == report["proof"], "different candidate")
    prev = trace.record(8, profile)
    uri = trace.checked(graph, 8, profile)
    _, data = pcicheck.read(prior)
    mesh = pcicheck.foundation(verified, guide, faces, profile)
    pcicheck.install(mesh, data["paths"])
    layers = install(mesh, verified, chains, patch)
    if balanced:
        require(
            all(
                d["newly_touched"] == d["lost"] == d["after_exterior"] == 0
                for d in measure(layers).values()
            ),
            "new window",
        )
        current = layers[28]["gaps"][balance.PATH]
        require(current == (min(patch["after_mm"]), patch["vias"][0]), "different closest gap")
    output.mkdir()
    save(output / "controls.json", layers)
    print(measure(layers), flush=True)
    stats = pcicheck.verify_mesh(mesh, verified, output, uri, prev, report)
    require(stats["near"] == prev["near"], "new near-clearance set")
    result = dict(
        stats,
        controls=ref.digest(output / "controls.json"),
        widths=measure(layers),
        impedance_verified=False,
    )
    save(output / ("balanced.json" if balanced else "wcheck.json"), result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("verified", "guide", "faces", "graph", "prior", "parents", "candidate", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--balanced", type=Path)
    run(**vars(parser.parse_args()))
