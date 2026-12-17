"""Screen tentative backdrill envelopes against the registered R11 retained copper.
Keep the uniform and layer-specific envelopes separate. No z depths, manufacturing files or machine instructions.
"""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3

from . import (
    backdrill,
    continuity,
    drillcheck,
    finalcheck,
    ledger,
    pcicheck,
    reference as ref,
    separation,
    trace,
    wcheck,
    widen,
)
from .compare import save
from .geometry import require


def diameter(mark):
    first = mark["direction"][0]
    require(first in (1, 26, 44), "unknown table group")
    return 1200 if first == 26 else 1300


def envelope(holes, marks, previous):
    """Overbound by projecting the larger recess over the entire span, including the protected side."""
    expanded = [replace(h, diameter=diameter(marks[h.key])) if h.key in marks else h for h in holes]
    totals, pairs = drillcheck.screen(expanded)
    require(
        not totals["shared_layer"] and not totals["slot_projection"],
        "intersecting tools need separate resolution",
    )

    def key(r):
        return tuple(sorted((r["a"], r["b"])))

    baseline = {key(p) for p in previous}
    current = {key(p) for p in pairs}
    require(
        baseline <= current and len(previous) == len(baseline) and len(current) == len(pairs),
        "projection change",
    )
    extra = [p for p in pairs if key(p) not in baseline]
    overlap = backdrill.pairing(extra, marks)
    require(overlap["marked"] == len(extra), "new projections not caused by implicated vias")
    for pair in pairs:
        pair["additional"] = key(pair) not in baseline
    return pairs, dict(
        original=len(previous),
        expanded=len(pairs),
        additional=len(extra),
        new_tsc=overlap["tsc"],
        new_at_interface=overlap["interface"],
        new_different_net=overlap["different_net"],
        shared_layer=totals["shared_layer"],
    )


def recesses(holes, marks):
    by_layer = defaultdict(list)
    seen = set()
    for hole in holes:
        key = hole.key
        if key not in marks:
            continue
        m = marks[key]
        start, stop, keep = m["direction"]
        require(
            key not in seen
            and [hole.first, hole.last] == m["span"]
            and start in m["span"]
            and hole.first <= keep <= hole.last
            and abs(keep - stop) == 1
            and abs(start - stop) < abs(start - keep)
            and not hole.half_run
            and diameter(m) > hole.diameter,
            "different via or direction",
        )
        for z in range(min(start, stop), max(start, stop) + 1):
            by_layer[z].append((key, hole.x * ref.UNIT, hole.y * ref.UNIT, diameter(m) * ref.UNIT / 2))
        seen.add(key)
    require(seen == marks.keys(), "missing via locations")
    return by_layer


# Report all closest neighbours within the band. Outside that band provide a lower bound only.
BAND = 0.25


def clearance(rows, centres, rays=None):
    """Distance to all other copper, including same-net. Requires no pre-existing centre enclosure."""
    import shapely as sh
    import numpy as np

    keys, shapes = zip(*separation.pieces(rows))
    shapes = np.asarray(shapes)
    labels = np.asarray(keys, dtype=object)
    ids, x, y, radii = zip(*centres)
    require(len(set(ids)) == len(ids) and set(ids) <= set(keys), "unregistered bore")
    pts = sh.points(x, y)
    x, y, r = np.asarray(x), np.asarray(y), np.asarray(radii)
    envelope = sh.box(x - r - BAND, y - r - BAND, x + r + BAND, y + r + BAND)
    i, j = sh.STRtree(shapes).query(envelope)
    accept = labels[j] != np.asarray(ids, dtype=object)[i]
    i, j = i[accept], j[accept]
    gaps = sh.distance(pts[i], shapes[j]) - r[i]
    result = {}
    selected = {}
    for pos in np.nonzero(gaps <= BAND)[0]:
        key = ids[i[pos]]
        value = (float(gaps[pos]), keys[j[pos]])
        if (
            key not in result
            or value < result[key]
            or (value == result[key] and j[pos] < j[selected[key]])
        ):
            result[key] = value
            selected[key] = pos
    if rays is not None and result:
        take = np.asarray(list(selected.values()))
        probes = sh.shortest_line(pts[i[take]], shapes[j[take]])
        xy = sh.get_coordinates(probes).reshape(len(probes), 2, 2)
        delta = xy[:, 1] - xy[:, 0]
        size = np.linalg.norm(delta, axis=1)
        require(np.all(size > 0), "centre covered")
        xy[:, 0] += delta * (r[i[take]] / size)[:, None]
        require(
            np.allclose(
                np.linalg.norm(xy[:, 1] - xy[:, 0], axis=1), np.abs(gaps[take]), atol=1e-9, rtol=0
            ),
            "wrong probe length",
        )
        rays.update(zip(selected, xy.round(9).tolist(), strict=True))
    return result


def reduced(before, after):
    def flatten(items):
        ans = {}
        for k, layers in items.items():
            require(layers, "empty proximity set")
            for z, name, gap in layers:
                require((k, z) not in ans and name != k and 0 < gap <= BAND, "invalid proximity row")
                ans[k, z] = (name, gap)
        return ans

    larger = flatten(before)
    smaller = flatten(after)
    require(
        smaller.keys() <= larger.keys() and all(v[1] >= larger[k][1] for k, v in smaller.items()),
        "shrinking a pad reduced the clearance",
    )
    stable = sum(larger[k] == v for k, v in smaller.items())
    return dict(unchanged=stable, changed=len(smaller) - stable, outside_band=len(larger) - len(smaller))


def copper(verified, guide, faces, pcie, parents, board, graph, profile=False):
    """Bind the preflight to the same R11 contacts and registered artwork, without editing it."""
    candidate = widen.evidence("islands")
    require(
        ref.digest(board / "S44-R11.lht") == candidate["source"]
        and ref.digest(board / "points.json") == candidate["markers"],
        "different R11 cleanup",
    )
    mesh = pcicheck.foundation(verified, guide, faces, profile)
    pcicheck.install(mesh, pcicheck.read(pcie)[1]["paths"])
    wcheck.install(mesh, verified, widen.read(parents)[1], widen.evidence("balance")["proof"])
    finalcheck.install(mesh, ledger.read(board / "points.json"))
    mesh.solve()
    require(
        not mesh.conflicts and continuity.summary(mesh) == trace.record(11, profile)["normal"],
        "changed connectivity",
    )
    with closing(sqlite3.connect(trace.checked(graph, 11, profile), uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        require(
            db.execute("SELECT a,b,layer FROM joins ORDER BY rowid").fetchall() == mesh.bridges,
            "changed contacts",
        )
    return mesh


def run(verified, guide, faces, pcie, parents, board, graph, drills, mapping, output, control=None):
    ref.checked_tables(verified)
    summary = widen.evidence("backdrill")
    require(
        ref.digest(mapping) == summary["marks"]
        and ref.digest(drills) == widen.evidence("drills")["pairs_sha256"],
        "different inputs",
    )
    marks = ledger.read(mapping)
    holes = list(drillcheck.records(verified / "tables"))
    pairs, counts = envelope(holes, marks, ledger.read(drills))
    plan = recesses(holes, marks)
    require(sum(map(len, plan.values())) == summary["compared_layers"], "missing levels")
    print(counts, flush=True)
    mesh = copper(verified, guide, faces, pcie, parents, board, graph, control is not None)
    # No via has an existing copper connection in this interval. Along with the no-conflict
    # mesh check this rules out centre enclosures when we split long polygon perimeters.
    protected = {(k, z) for z, rows in plan.items() for k, *_ in rows}
    require(
        not any((k, z) in protected for a, b, z in mesh.bridges for k in (a, b)),
        "unexpected electrical tap",
    )
    by_layer = []
    nearby = {}
    closest = {}
    rays = {}
    count = Counter()
    for z, centres in sorted(plan.items()):
        layer_rays = {}
        near = clearance(mesh.faces[z], centres, layer_rays)
        title = min((d for d, _ in near.values()), default=None)
        print(z, len(centres), len(near), title, flush=True)
        by_layer.append(
            dict(
                layer=z,
                marks=len(centres),
                within_band=len(near),
                min_mm=None if title is None else round(title, 9),
            )
        )
        for k, (d, part) in sorted(near.items()):
            gap = round(d, 9)
            nearby.setdefault(k, []).append([z, part, gap])
            if k not in closest or gap < closest[k][0]:
                closest[k] = (gap, z, part)
                rays[k] = dict(layer=z, other=part, endpoints=layer_rays[k])
            count[part[0]] += 1
    output.mkdir()
    save(output / "expanded.json", pairs)
    save(output / "copper.json", nearby)
    save(output / "rays.json", rays)
    values = [v[0] for v in closest.values()]
    result = dict(
        model="S44-R11",
        rays=ref.digest(output / "rays.json"),
        mode="uniform",
        source=summary["source"],
        input_marks=summary["marks"],
        projections=counts,
        expanded=ref.digest(output / "expanded.json"),
        copper=ref.digest(output / "copper.json"),
        layers=by_layer,
        band_mm=BAND,
        closest_kinds_by_layer=dict(count),
        in_band=sum(count.values()),
        min_mm=min(values),
        below_or_touching=sum(v <= 0 for v in values),
        no_nearby=len(marks) - len(closest),
        within_010=sum(v <= 0.1 for v in values),
        within_005=sum(v <= 0.05 for v in values),
        machining_approved=False,
        release="BLOCKED",
    )
    if control is not None:
        require(ref.digest(control) == widen.evidence("sweep")["copper"], "wrong uniform baseline")
        result.update(
            mode="layer profile",
            comparison=reduced(ledger.read(control), nearby),
            control=ref.digest(control),
        )
    save(output / "sweep.json", result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in (
        "verified",
        "guide",
        "faces",
        "pcie",
        "parents",
        "board",
        "graph",
        "drills",
        "mapping",
        "output",
    ):
        p.add_argument(name, type=Path)
    p.add_argument("--control", type=Path)
    print(run(**vars(p.parse_args()))["min_mm"])
