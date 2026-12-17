"""R10 trial. Restore the adjacent reference on L28, balancing two opposing via clearances."""

import argparse
from itertools import pairwise
from math import dist, fsum
from pathlib import Path
from . import assembly, layout, locate, reference as ref, roundtrip, widen
from .compare import segments, save
from .geometry import require

TARGET = "TH6_IPROC_G_MDC_7"
PATH = "W1210779"
IDS = range(132692, 132697)
GRID = round(ref.UNIT * 1e6)
PINS = ("272527", "787336")


def steps(a, b, grid):
    require(0 < a < b and grid > 0, "wrong direction or grid")
    lower = (b - a) // (2 * grid)
    best = max((min(a + n * grid, b - n * grid), -n) for n in (lower, lower + 1))
    require(best[0] > a, "no improvement")
    return -best[1]


def translate(points, d):
    require(len(points) == 6 and d > 0, "wrong control range")
    start, *interior, end = points
    alt = [start, *[(x - d, y - d) for x, y in interior], end]
    left, right = points[:2], points[-2:]
    for (x, y), (u, v) in (left, right):
        require(u - x == v - y > 0, "not 45 degree")
    for (a, b), (c, e) in zip(pairwise(points), pairwise(alt)):
        u, v = b[0] - a[0], b[1] - a[1]
        s, t = e[0] - c[0], e[1] - c[1]
        require(u * t == v * s and u * s + v * t > 0, "collapsed or rotated")

    def length(pts):
        return fsum(dist(*pair) for pair in pairwise(pts))

    require(abs(length(alt) - length(points)) < 1e-6, "length mismatch")
    return alt


def route(verified):
    ref.checked_tables(verified)
    folder = verified / "tables"
    entries = [r for r in segments(folder) if "W" + str(r[0]) == PATH]
    require(
        len(entries) == 10 and all(r[3] == 27 and r[10] == 0 and r[5] * GRID == 76200 for r in entries),
        "unexpected parent route",
    )
    pts = [(r[6] * GRID, r[7] * GRID) for r in entries] + [
        (entries[-1][8] * GRID, entries[-1][9] * GRID)
    ]
    for point, row in zip(pts[1:], entries, strict=True):
        require(point == (row[8] * GRID, row[9] * GRID), "broken path")
    vias = {
        k: (x * GRID, y * GRID, w * GRID)
        for k, n, x, y, a, b, d, w, *rest in assembly.holes(folder)
        if k in PINS and a == 1 and b == 44
    }
    require(len(vias) == 2, "no bounding vias")

    def distances(p):
        result = []
        for side, (u, v), k in zip((1, -1), ((7, 8), (5, 6)), PINS, strict=True):
            x, y, w = vias[k]
            a, b = p[u], p[v]
            require(a[0] < x < b[0] and a[1] == b[1], "projection off horizontal track")
            result.append(side * (y - a[1]) - (w + widen.NEW) // 2)
        return result

    initial = distances(pts)
    delta = steps(*initial, GRID) * GRID
    adjusted = pts[:4] + translate(pts[4:10], delta) + pts[10:]
    final = distances(adjusted)
    require(
        final == [initial[0] + delta, initial[1] - delta] and abs(final[0] - final[1]) <= GRID,
        "not balanced",
    )
    info = dict(
        net=TARGET,
        path=PATH,
        layer=28,
        grid_nm=GRID,
        delta_per_axis_nm=delta,
        old_nm=pts,
        new_nm=adjusted,
        before_mm=[u / 1e6 for u in initial],
        after_mm=[u / 1e6 for u in final],
        vias=["V" + k for k in PINS],
        length_mm=round(fsum(dist(*pair) for pair in pairwise(adjusted)) / 1e6, 9),
        endpoints_preserved=True,
    )
    return info


def sections(original, proof):
    result = []
    for (points, w), pair, next_pair in zip(
        original, pairwise(proof["old_nm"]), pairwise(proof["new_nm"]), strict=True
    ):
        require(
            tuple([round(v * 1e6) for v in point] for point in points) == tuple(list(p) for p in pair)
            and round(w * 1e6) == widen.NEW,
            "different source coordinates",
        )
        result.append(([(x / 1e6, y / 1e6) for x, y in next_pair], w))
    return result


def move(row, before, after, z):
    attrs = dict(roundtrip.ATTR.findall(row))
    require(
        z == 28
        and attrs["s44_net"] == TARGET
        and attrs["s44_source"] == "WIDTH9"
        and roundtrip.nm(attrs["thickness"]) == widen.NEW,
        "unverified line",
    )
    for i, (old, new) in enumerate(zip(before, after, strict=True), 1):
        for key, x, y in zip(("y" + str(i), "x" + str(i)), old, new, strict=True):
            require(roundtrip.nm(attrs[key]) == x, "old position changed")
            prior = key + "=" + attrs[key] + ";"
            require(row.count(prior) == 1, "ambiguous position")
            row = row.replace(prior, key + "=" + layout.mm(y / 1e6) + ";")
    return row.replace("s44_source=WIDTH9;", "s44_source=BALANCE10;")


def apply(lines, patch):
    z = None
    title = False
    changes = {k: (patch["old_nm"][i : i + 2], patch["new_nm"][i : i + 2]) for i, k in enumerate(IDS, 4)}
    for row in lines:
        if row.startswith("ha:meta "):
            require(not title and "title={S44-R9 |" in row, "wrong predecessor")
            row = row.replace("S44-R9 |", "S44-R10 |")
            title = True
        if m := locate.LAYER.match(row):
            z = int(m[1])
        if row.startswith("ha:line.") and (i := int(roundtrip.START.match(row)[2])) in IDS:
            require(i in changes, "duplicated parent")
            row = move(row, *changes.pop(i), z)
        yield row
    require(title and not changes, "missing original line")


def draw(verified, origin, output):
    m = widen.evidence("model9")
    require(
        ref.digest(origin) == m["source"] == widen.evidence("widen")["source"]
        and m["release"] == "BLOCKED",
        "expected width experiment",
    )
    patch = route(verified)
    output.mkdir()
    path = output / "S44-R10.lht"
    with origin.open() as src, path.open("x") as final:
        final.writelines(apply(src, patch))
    m.pop("roundtrip")
    m.pop("verified_prototypes")
    m.update(predecessor=m["source"], source=ref.digest(path), revision="S44-R10")
    m["layers"][27]["balance_edits"] = len(IDS)
    m["layers"][27]["width_edits"] -= len(IDS)
    report = dict(
        parent=m["predecessor"],
        source=m["source"],
        revision=m["revision"],
        modified=list(IDS),
        proof=patch,
        release="BLOCKED",
        timing_signoff=False,
    )
    save(output / "model.json", m)
    save(output / "balance.json", report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("verified", "origin", "output"):
        p.add_argument(arg, type=Path)
    print(draw(**vars(p.parse_args())))
