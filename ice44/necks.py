"""Sensitivity to lost overlaps on R6. A geometric counterfactual, not an etch model."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import sqlite3

from . import continuity, guided, ledger, reference as ref, refined, trace, viafaces
from .compare import rows, save
from .geometry import require


def offset(mesh, d, *, quadrants=8, anchors=frozenset()):
    """Erode *each* object face before connecting. Preserve only real vertical links."""

    require(0 < d < 0.05 and 4 <= quadrants <= 32, "unsupported sensitivity range")
    reduced = continuity.Mesh(mesh.names)
    shared = {}
    split = {}
    vanished = []
    substituted = set()
    for z, objects in mesh.faces.items():
        for key, shape in objects:
            net, a, b, pin = mesh.members[key]
            cache = id(shape)
            surface = shared.get(cache)
            if surface is None:
                surface = shape.buffer(-d, quad_segs=quadrants)
                if a != b:
                    shared[cache] = surface
            if key in anchors:
                require(
                    key[0] == "P" and a == b and pin and surface.area < 1e-15 and key not in substituted,
                    "not a collapsed marker",
                )
                substituted.add(key)
                surface = shape.centroid
            contiguous = key in anchors or not surface.is_empty and surface.geom_type == "Polygon"
            if not contiguous:
                require(key[0] in "AW" and a == b and pin is None, "terminal or barrel broken")
                if surface.is_empty:
                    vanished.append(key)
                    continue
                split[key] = len(surface.geoms)
            for j, item in enumerate([surface] if contiguous else surface.geoms):
                new = key if contiguous else f"{key}:{j}"
                if new not in reduced.members:
                    reduced.parent[new] = new
                    reduced.members[new] = (net, a, b, pin)
                reduced.faces[z].append((new, item))
    reduced.solve()
    require(not reduced.conflicts, "new inter-net contact after contraction")
    require(substituted == anchors, "omitted collapsed terminal")
    sites = defaultdict(list)
    for a, b, z in reduced.bridges:
        if a in anchors and b not in anchors:
            sites[a].append(b)
        if b in anchors and a not in anchors:
            sites[b].append(a)
        require(not (a in anchors and b in anchors), "coincident marker pair")
    return reduced, dict(
        split=split, vanished=sorted(vanished), covered=sites, uncovered=sorted(anchors - set(sites))
    )


def lost(before, after):
    known = set(before)
    survivors = {(a.split(":")[0], b.split(":")[0], z) for a, b, z in after}
    require(survivors <= known, "apparent added contact after contraction")
    return sorted(known - survivors)


def findings(source, reduced, delta, graph):
    names = source.names
    with closing(sqlite3.connect(graph.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        removed = lost(db.execute("SELECT a,b,layer FROM joins"), reduced.bridges)
    report = continuity.summary(reduced)
    broken = {
        v["name"]: v["pin_groups"] for v in reduced.nets().values() if v["name"] and v["pin_groups"] > 1
    }
    pins = defaultdict(lambda: defaultdict(list))
    for k, (n, a, b, pin) in reduced.members.items():
        if pin and names[n] in broken:
            pins[names[n]][reduced.find(k)].append(pin)
    critical = Counter(names[source.members[a][0]] for a, b, z in removed)
    results = dict(removed=removed, pin_groups=pins, **delta)
    return dict(
        summary=report,
        removed=len(removed),
        markers_covered=len(delta["covered"]),
        markers_uncovered=len(delta["uncovered"]),
        covering_objects=dict(
            Counter("".join(sorted(set(k[0] for k in obj))) for obj in delta["covered"].values())
        ),
        separated_nets=len(broken),
        affected_named=len(set(critical) - {""}),
        affected_tsc=len(set(critical) & ref.expected()),
        lost_types=dict(Counter(a[:1] + b[:1] for a, b, z in removed)),
        types_split=dict(Counter(k[:1] for k in delta["split"])),
        vanished=len(delta["vanished"]),
    ), results


def run(verified, guide, faces, graph, output, profile=False):
    require(ledger.guide_check(guide) == "R6", "only R6")
    model = refined.model(verified, guide, faces, True)
    if profile:
        require(
            ref.digest(graph) == ledger.read(ref.HERE / "evidence/viafaces.json")["graph"],
            "wrong profile mesh",
        )
    else:
        trace.checked(graph, 6)
    mesh = continuity.read(verified, guide, model)
    if profile:
        marks = {
            k: (absent, x * ref.UNIT, y * ref.UNIT, d * ref.UNIT)
            for k, n, code, x, y, a, b, d, w, absent in viafaces.apertures(verified / "tables")
            if absent
        }
        require(viafaces.replace(mesh, marks) == 94360, "profile mismatch")
    d = guided.RULES["shrink"] / 2
    anchors = {"P" + k for k, code, *dims in rows(verified / "tables", "pads") if code == "S001X001-NSM"}
    require(len(anchors) == 1595, "unexpected terminal group")
    reduced, delta = offset(mesh, d, anchors=anchors)
    report, details = findings(mesh, reduced, delta, graph)
    output.mkdir()
    save(output / "separated.json", details)
    report.update(
        graph=ref.digest(graph),
        model="R6",
        mode="barrel" if profile else "uniform",
        inward_per_object_mm=d,
        quad_segs=8,
        details=ref.digest(output / "separated.json"),
        release="BLOCKED",
    )
    save(output / "necks.json", report)
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("verified", "guide", "faces", "graph", "output"):
        ap.add_argument(key, type=Path)
    ap.add_argument("--profile", action="store_true")
    print(run(**vars(ap.parse_args())))
