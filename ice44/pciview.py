"""Overlay R8 native line coordinates and dimension the nearest paired copper boundaries."""

from collections import defaultdict
from itertools import pairwise
from math import dist

from . import maplink, pcicheck, pcie
from .geometry import require


def annotate(case, left, right, stats):
    import numpy as np
    import shapely as sh

    def by_width(r, field):
        groups = defaultdict(list)
        for w, points in zip(r["widths"], pairwise(r[field]), strict=True):
            groups[w].append(points)
        return [(w, sh.MultiLineString(chain)) for w, chain in groups.items()]

    def paths(field):
        return [
            [w, maplink.precise(part.coords)]
            for r in (left, right)
            for w, L in by_width(r, field)
            for part in L.geoms
        ]

    def span(field):
        a, b = by_width(left, field), by_width(right, field)
        d, w1, w2, result = min(
            (
                (p.distance(q) - (w1 + w2) / 2, w1, w2, sh.shortest_line(p, q))
                for w1, p in a
                for w2, q in b
            ),
            key=lambda r: r[0],
        )
        first, last = sh.get_coordinates(result)
        axis = (last - first) / dist(first, last)
        p = first + axis * w1 / 2
        q = last - axis * w2 / 2
        require(abs(dist(p, q) - d) < 1e-9, "invalid ruler")
        return round(d, 9), [p.tolist(), q.tolist()]

    after, marks = span("points")
    before, old = span("old_points")
    require(after == stats["after_mm"] and before == stats["before_mm"], "wrong closest point")
    center = np.mean(marks, axis=0)
    entry = dict(
        before=before,
        after=after,
        marks=marks,
        oldMarks=old,
        previous=paths("old_points"),
        current=paths("points"),
        movement=max(leg["movement_mm"] for leg in stats["legs"]),
        length=max(abs(leg["change_mm"]) for leg in stats["legs"]),
        originalHint=case["xy"],
        currentHint=center.tolist(),
        priorHint=np.mean(old, axis=0).tolist(),
    )
    case.update(pcie=entry, xy=entry["currentHint"])


def promote(data, folder):
    report, changes = pcicheck.read(folder)
    require(
        data["mode"] == "R7"
        and data["hash"] == report["parent"]
        and data["patch"]
        and report["source"] == pcie.evidence("model8")["source"],
        "wrong R8 input",
    )
    with (folder / "S44-R8.lht").open() as f:
        areas, lines, counts = maplink.copper(f, experiment=True)
    n = report["edited"]
    require(
        counts == dict(GUIDED=660076, PCIE8=n, BRD=175975 - n, areas=8131, E99=1)
        and lines.keys() == data["conductors"].keys(),
        "missing native geometry",
    )
    wires = defaultdict(lambda: defaultdict(list))
    for records in lines.values():
        for z, w, path in records:
            wires[z][w].append(path)
    for z, layer in enumerate(data["layers"], 1):
        require(layer["owners"] == areas[z], "zone ownership changed")
        layer["wires"] = [[width, "".join(p)] for width, p in wires[z].items()]
    by_name = {r["net"]: r for r in changes["paths"].values()}
    by_pair = {tuple(sorted(r["names"])): r for r in report["pairs"]}
    for r in data["margins"]:
        if r["kind"] != "pci":
            continue
        left, right = r["label"], r["mate"]
        stats = by_pair.pop(tuple(sorted([left, right])))
        require(stats["layer"] == r["layer"], "wrong pair layer")
        annotate(r, by_name[left], by_name[right], stats)
    require(not by_pair, "missing study cases")
    data.update(mode="R8", hash=report["source"], conductors=lines)
    data.pop("alerts", None)
    data.pop("drc", None)
