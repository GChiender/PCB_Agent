"""R3 study: constrained rerouting, retaining breakout and termination copper."""

from collections import Counter, defaultdict
import json
from math import dist
import time

from . import reference as ref
from .compare import rows, segments, save
from .geometry import require
from .trunk import candidates, interpolate, ordered, section, stretch, WIDE

# xy practice screens. They say nothing about impedance, delay or fab capability.
MAX_CHANGE = 0.8
MAX_SKEW_CHANGE = 0.004
SIGNAL_GAP = 0.15
OBSTACLE_GAP = 0.10


def flatten(path):
    return [p for pts, w in path for p in pts[:-1]] + [path[-1][0][-1]]


def portions(path, i, j, a, b):
    left, right = path[i], path[j]
    before = path[:i] + [([left[0][0], a], left[1])]
    after = [([b, right[0][-1]], right[1])] + path[j + 1 :]
    return before, after, [a] + [pt for pts, w in path[i:j] for pt in pts[1:]] + [b]


def changes(plus, minus, a, b, arms):
    """Only exit sections and tangent lengths enter the cubic solver."""
    paths = interpolate(a, b, arms)
    pairs = []
    for track, line, i, j in zip((plus, minus), paths, (a.i, a.j), (b.i, b.j)):
        before, after, old = portions(track, i, j, line[0], line[-1])
        pairs.append((line, stretch(line) - stretch(old), before, after, old))
    return pairs


def route_ok(delta_p, delta_n):
    return max(abs(delta_p), abs(delta_n)) <= MAX_CHANGE and abs(delta_p - delta_n) <= MAX_SKEW_CHANGE


def options(p, n):
    cuts = candidates(p, n)
    return sorted(
        (
            (a, b)
            for m, a in enumerate(cuts)
            for b in cuts[m + 1 :]
            if a.i < b.i and a.j < b.j and dist(a.centre, b.centre) > 3 and a.pitch * b.pitch > 0
        ),
        key=lambda z: -dist(z[0].centre, z[1].centre),
    )


class Field:
    """Static keepouts + previous and new tracks of all other lanes in this layer."""

    def __init__(self, via, clock, hs):
        import shapely as sh

        self.sh = sh
        self.planes = []
        self.copper = None
        self.keys = [s[:-1] if s.endswith(("P", "N")) else s for s in hs]
        self.lines = [sh.LineString(t) for t in hs.values()]
        self.tracks = sh.STRtree(self.lines)
        self.static = sh.STRtree([sh.LineString(t) for t in clock])
        self.via = sh.STRtree([sh.Point(p) for p, r in via])
        self.r = [r for p, r in via]
        self.max_r = max(self.r, default=0.0)

    def add(self, key, p, n):
        self.keys.extend([key, key])
        self.lines.extend(self.sh.LineString(pts) for pts in (p, n))
        self.tracks = self.sh.STRtree(self.lines)

    def free(self, key, p, n):
        sh = self.sh
        pair = sh.MultiLineString([p, n])
        ids = self.tracks.query(pair, predicate="dwithin", distance=WIDE + SIGNAL_GAP)
        if any(self.keys[i] != key for i in ids):
            return False
        # 0.254 mm is the largest observed half-width among non-TSC signal-layer clines.
        if len(self.static.query(pair, predicate="dwithin", distance=0.254 + WIDE / 2 + OBSTACLE_GAP)):
            return False
        if self.copper is not None and len(
            self.copper.query(pair, predicate="dwithin", distance=WIDE / 2 + OBSTACLE_GAP + 0.001)
        ):
            return False
        if any(
            len(plane.query(pair, predicate="dwithin", distance=WIDE / 2 + 0.05))
            for plane in self.planes
        ):
            return False
        tol = WIDE / 2 + OBSTACLE_GAP + 0.001
        idx = self.via.query(pair, predicate="dwithin", distance=self.max_r + tol)
        if len(idx):
            gap = sh.distance(pair, self.via.geometries[idx])
            if any(d < self.r[i] + tol for i, d in zip(idx, gap)):
                return False
        return pair.is_simple and pair.geoms[0].distance(pair.geoms[1]) >= 0.38


def solve_one(key, p, n, field, baseline):
    sh = field.sh
    rejects = Counter()
    for a, b in options(p, n):
        for arms in ((0.30, 0.30), (0.17, 0.17), (0.46, 0.46), (0.16, 0.48), (0.48, 0.16)):
            try:
                c = changes(p, n, a, b, arms)
            except ValueError:
                rejects["cusp"] += 1
                continue
            (pos, dp, *_), (neg, dn, *_) = c
            if not route_ok(dp, dn) or not route_ok(dp + baseline[0], dn + baseline[1]):
                rejects["length"] += 1
                continue
            if not field.free(key, pos, neg):
                rejects["obstacles"] += 1
                continue
            # A coincident chord is not a reroute.
            shift = sh.LineString(pos).hausdorff_distance(sh.LineString(c[0][-1]))
            if shift < 0.015:
                rejects["coincident"] += 1
                continue
            new = [left + [(line, WIDE)] + right for line, _, left, right, old in c]
            geoms = [sh.LineString(flatten(r)) for r in new]
            if any(not g.is_simple for g in geoms) or geoms[0].distance(geoms[1]) < 0.20:
                rejects["self"] += 1
                continue
            field.add(key, pos, neg)
            detail = dict(
                handles=arms,
                starts=(a.i, a.j),
                ends=(b.i, b.j),
                delta_mm=(dp, dn),
                new_run_mm=stretch(pos) + stretch(neg),
                offset_mm=shift,
                points=len(pos) + len(neg),
            )
            return new, detail, rejects
    return [p, n], None, rejects


def obstacles(folder, mech):
    via = []
    for v in rows(folder, "vias"):
        if int(v[7]) in (26, 44):
            size = int(v[6][5:8]) * 0.0127
            require(0.18 <= size <= 0.28, "new via diameter")
            via.append(((int(v[2]) * ref.UNIT, int(v[3]) * ref.UNIT), size))
    # Bounding circles are conservative for all ME centres; no cold-plate model.
    for x, y, r in mech["ME_by_ref"].values():
        via.append(((x, y), r + 1.0))
    clocks = defaultdict(list)
    nets = dict(rows(folder, "nets"))
    high = ref.expected()
    for s in segments(folder):
        z = s[3] + 1
        if z in ref.TX + ref.RX and nets.get(str(s[1])) not in high:
            points, width = section(s)
            require(width <= 0.508, "unsupported control line")
            clocks[z].append(points)
    return via, clocks


def solve_layer(layer, table, via, other, planes, regions):
    t0 = time.monotonic()
    paths = {k: ordered(v) for k, v in table.items() if v["layer"] == layer}
    field = Field(via, other, {k: flatten(v) for k, v in paths.items()})
    field.copper = field.sh.STRtree([r["area"] for r in regions.values()])
    field.planes = [planes[z]["tree"] for z in (layer - 1, layer + 1)]
    records = {}
    rerouted = {}
    rejects = Counter()
    for tag in sorted(k[:-1] for k in paths if k.endswith("P")):
        bias = [stretch(flatten(paths[tag + pol])) - table[tag + pol]["length_mm"] for pol in "PN"]
        parts, detail, fail = solve_one(tag, paths[tag + "P"], paths[tag + "N"], field, bias)
        records[tag] = detail
        rejects.update(fail)
        for pol, path in zip("PN", parts):
            rerouted[tag + pol] = path
    print(
        layer,
        "replaced",
        sum(1 for v in records.values() if v),
        "length",
        round(sum(v["new_run_mm"] for v in records.values() if v)),
        dict(rejects),
        "sec",
        round(time.monotonic() - t0, 1),
        flush=True,
    )
    return records, rerouted, rejects


def build_geometry(verified, output, layers=ref.TX + ref.RX):
    table = json.loads((verified / "tsc.json").read_bytes())
    require(set(table) == ref.expected(), "missing lanes")
    mech = json.loads((verified / "mechanical.json").read_bytes())
    via, clk = obstacles(verified / "tables", mech)
    from .planes import read, copper

    regions = copper(verified / "tables")
    planes = read(verified / "tables")
    counts = Counter()
    out = {}
    result = {}
    for layer in layers:
        results, buses, rejects = solve_layer(layer, table, via, clk[layer], planes, regions[layer])
        require(len(results) == 128 and all(results.values()), "unresolved pair")
        result.update(results)
        counts.update(rejects)
        for k, path in buses.items():
            out[k] = [
                ([tuple(round(x, 6) for x in pt) for pt in points], width) for points, width in path
            ]
    with (output / "trunks.json").open("x") as f:
        json.dump(out, f, separators=(",", ":"), allow_nan=False)
    save(output / "runs.json", result)
    save(output / "rejects.json", dict(counts))
    return out, result
