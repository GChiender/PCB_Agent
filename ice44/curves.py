"""Recompute the six retained PCIe distances on unflattened open lines and circular arcs."""

import argparse
from dataclasses import dataclass
from math import atan2, dist, hypot, sqrt, tau
from pathlib import Path

from . import ledger, reference as ref
from .compare import rows, save, segments
from .geometry import require

EPS = 1e-6  # numerical guard in BRD units; 1 unit = 0.000254 mm


def move(a, v, t=1):
    return (a[0] + t * v[0], a[1] + t * v[1])


def diff(a, b):
    return (a[0] - b[0], a[1] - b[1])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def normal(v):
    return -v[1], v[0]


@dataclass(frozen=True)
class Curve:
    a: tuple
    b: tuple
    t: int = 0
    center: tuple = (0, 0)
    radius: float = 0

    def __post_init__(self):
        if self.t:
            require(
                abs(self.t) == 1
                and self.radius > 0
                and all(abs(dist(p, self.center) - self.radius) < EPS for p in (self.a, self.b)),
                "invalid arc",
            )

    def sweep(self, p):
        v = diff(self.a, self.center)
        w = diff(p, self.center)
        return (-self.t * atan2(dot(normal(v), w), dot(v, w))) % tau

    def on(self, p):
        if min(dist(p, self.a), dist(p, self.b)) <= EPS:
            return True
        if self.t:
            return abs(dist(p, self.center) - self.radius) <= EPS and (
                self.a == self.b or self.sweep(p) <= self.sweep(self.b)
            )
        v = diff(self.b, self.a)
        w = diff(p, self.a)
        return (
            0 <= dot(v, w) <= dot(v, v) and hypot(*v) > 0 and abs(dot(normal(v), w)) <= EPS * hypot(*v)
        )

    def foot(self, p):
        if self.t:
            r = dist(self.center, p)
            if r:
                q = move(self.center, diff(p, self.center), self.radius / r)
                if self.on(q):
                    return q
            return min((self.a, self.b), key=lambda q: dist(q, p))
        v = diff(self.b, self.a)
        u = dot(diff(p, self.a), v) / dot(v, v) if dot(v, v) else 0
        return move(self.a, v, max(0, min(1, u)))


def interior(left, right):
    """Apart from endpoints, optima are crossings or common normals."""
    if not left.t and right.t:
        for q, p in interior(right, left):
            yield p, q
        return
    if not left.t:
        a = diff(left.b, left.a)
        n = normal(diff(right.b, right.a))
        d = dot(n, a)
        if d:
            p = move(left.a, a, dot(diff(right.a, left.a), n) / d)
            yield p, p
        # Parallel or coincident line segments have an endpoint minimizer.
        return
    o, r = left.center, left.radius
    if not right.t:
        d = diff(right.b, right.a)
        length = hypot(*d)
        if length:
            v = move((0, 0), d, 1 / length)
            n = normal(v)
            y = dot(diff(right.a, o), n)
            foot = move(o, n, y)
            for s in (-1, 1):
                yield move(o, n, s * r), foot
                if abs(y) <= r:
                    p = move(foot, v, s * sqrt(max(0, r * r - y * y)))
                    yield p, p
        return
    u, t = right.center, right.radius
    d = dist(o, u)
    if d == 0:
        return  # coincident centers reduce to endpoint projections
    v = move((0, 0), diff(u, o), 1 / d)
    for s in (-1, 1):
        for j in (-1, 1):
            yield move(o, v, s * r), move(u, v, j * t)
        if abs(r - t) <= d <= r + t:
            x = (r * r - t * t + d * d) / (2 * d)
            p = move(move(o, v, x), normal(v), s * sqrt(max(0, r * r - x * x)))
            yield p, p


def closest(left, right):
    candidates = [(p, right.foot(p)) for p in (left.a, left.b)]
    candidates.extend((left.foot(q), q) for q in (right.a, right.b))
    candidates.extend((p, q) for p, q in interior(left, right) if left.on(p) and right.on(q))
    return min((dist(p, q), p, q) for p, q in candidates)


def separation(left, right):
    def convert(row):
        return (
            row[4],
            row[5],
            Curve(tuple(row[6:8]), tuple(row[8:10]), row[10], tuple(row[11:13]), row[13]),
        )

    a = list(map(convert, left))
    b = list(map(convert, right))
    best = None
    for i, w, lhs in a:
        for j, h, rhs in b:
            d, p, q = closest(lhs, rhs)
            option = (d - (w + h) / 2, i, j, p, q)
            if best is None or option < best:
                best = option
    require(best is not None and best[0] > 0, "missing or intersecting paths")
    return best


def audit(verified, proximity):
    ref.checked_tables(verified)
    gap = ledger.read(ref.HERE / "evidence/gaps6.json")
    previous = ledger.read(ref.HERE / "evidence/convergence.json")
    require(ref.digest(proximity) == gap["pairs"], "unexpected R6 proximity scan")
    entries = [line.split() for line in proximity.read_text().splitlines()]
    chains = {k: [] for row in entries for k in row[1:3]}
    for line in segments(verified / "tables"):
        who = "W" + str(line[0])
        if who in chains:
            chains[who].append(line)
    names = dict(rows(verified / "tables", "nets"))
    threshold = gap["threshold_mm"] / ref.UNIT
    result = []
    coords = []
    for (layer, a, b, screen, level, fast), case in zip(entries, previous["cases"], strict=True):
        left, right = chains[a], chains[b]
        labels = [names[str(v[0][1])] for v in (left, right)]
        require(
            int(layer) == case["layer"]
            and labels == case["pair"]
            and level == "below"
            and fast == "0"
            and all(r[3] + 1 == int(layer) and r[5] > 0 for r in left + right),
            "mismatched pairs",
        )
        raw, i, j, p, q = separation(left, right)
        value = raw * ref.UNIT
        for tol, sample in zip(previous["sagitta_limits_mm"], case["sample_mm"], strict=True):
            require(abs(sample - value) <= 2 * tol + 1e-9, "arc result outside chord error bound")
        status = "nominal" if abs(raw - threshold) <= EPS else ("below" if raw < threshold else "above")
        result.append(
            dict(
                layer=int(layer),
                pair=labels,
                minimum_mm=round(value, 12),
                raw_units=round(raw, 8),
                delta_um=round((value - gap["threshold_mm"]) * 1000, 9),
                status=status,
            )
        )
        coords.append(dict(segments=[i, j], axis_points_raw=[p, q]))
    require(len(result) == 6, "incomplete PCIe review")
    return dict(
        cases=result,
        unit_mm=ref.UNIT,
        numerical_guard_raw=EPS,
        limit_mm=gap["threshold_mm"],
        waivers=0,
        release="BLOCKED",
    ), coords


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("verified", "proximity", "output"):
        ap.add_argument(key, type=Path)
    opts = ap.parse_args()
    result, coords = audit(opts.verified, opts.proximity)
    opts.output.mkdir()
    save(opts.output / "nearest.json", coords)
    result["witnesses"] = ref.digest(opts.output / "nearest.json")
    save(opts.output / "arcs.json", result)
    print([r["minimum_mm"] for r in result["cases"]])
