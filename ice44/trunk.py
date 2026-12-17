"""Fit a paired cubic between two measured exit sections of the same lane."""

from dataclasses import dataclass
from math import ceil, dist, hypot, sqrt
from .geometry import require

WIDE = 0.14986  # 590 raw units, interior of this project only


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def diff(a, b):
    return a[0] - b[0], a[1] - b[1]


def offset(a, v, t):
    return a[0] + v[0] * t, a[1] + v[1] * t


@dataclass(frozen=True)
class Cut:
    i: int
    j: int
    p: tuple
    n: tuple
    direction: tuple

    @property
    def centre(self):
        return ((self.p[0] + self.n[0]) * 0.5, (self.p[1] + self.n[1]) * 0.5)

    @property
    def pitch(self):
        dx, dy = diff(self.n, self.p)
        ux, uy = self.direction
        return ux * dy - uy * dx


def candidates(p, n):
    """Common perpendiculars wholly inside overlapping straight runs on P and N."""
    cuts = []

    def long_runs(path):
        for i, (points, width) in enumerate(path):
            if len(points) != 2 or abs(width - WIDE) > 1e-8:
                continue
            a, b = points
            size = dist(a, b)
            if size > 0.65:
                yield i, a, b, size, ((b[0] - a[0]) / size, (b[1] - a[1]) / size)

    for i, a, b, size, d in long_runs(p):
        for j, c, e, other, u in long_runs(n):
            if dot(d, u) < 0.9999995:
                continue
            shift = dot(diff(c, a), d)
            lo, hi = max(0.0, shift), min(size, shift + other * dot(u, d))
            if hi - lo < 0.55:
                continue
            for s in (lo + 0.05, hi - 0.05):
                cut = Cut(i, j, offset(a, d, s), offset(c, u, (s - shift) / dot(u, d)), d)
                if 0.395 <= abs(cut.pitch) <= 0.415:
                    cuts.append(cut)
    return cuts


def interpolate(a, b, arms):
    """Create new centreline and normal offsets without interior trace coordinates."""
    require(a.pitch * b.pitch > 0, "polarity would cross")
    u, v = a.centre, b.centre
    span = dist(u, v)
    require(span > 0 and all(0 < t < 1 for t in arms), "invalid span or handle")
    q = offset(u, a.direction, span * arms[0])
    r = offset(v, b.direction, -span * arms[1])
    # Bound centreline chord error via max |B''| / (8 n^2) for Bezier B.
    d, e, f = diff(q, u), diff(r, q), diff(v, r)
    accel = 6 * max(dist(d, e), dist(e, f))
    count = max(28, ceil(sqrt(accel / (8 * 0.0009))))
    pos, neg = [a.p], [a.n]
    for i in range(1, count):
        t = i / count
        s = 1 - t
        x, y, g, h = 0.0, 0.0, 0.0, 0.0
        for axis in (0, 1):
            val = s * s * s * u[axis] + 3 * s * t * (s * q[axis] + t * r[axis]) + t * t * t * v[axis]
            slope = s * s * d[axis] + 2 * s * t * e[axis] + t * t * f[axis]
            if axis == 0:
                x, g = val, slope
            else:
                y, h = val, slope
        speed = hypot(g, h)
        require(speed > 0.03 * span, "cusp")
        factor = (s * a.pitch + t * b.pitch) * 0.5 / speed
        pos.append((x + h * factor, y - g * factor))
        neg.append((x - h * factor, y + g * factor))
    return pos + [b.p], neg + [b.n]


def stretch(points):
    return sum(dist(a, b) for a, b in zip(points, points[1:]))


def section(row, tolerance=0.0005):
    """Read xy in original BRD axes. Tessellate retained arcs to bound sagitta."""
    from math import acos, atan2, cos, sin, tau
    from .reference import UNIT

    a, b, c, d, t, x, y, r = row[6:]
    pts = [(a * UNIT, b * UNIT)]
    if t:
        start = atan2(b - y, a - x)
        sweep = (-t * (atan2(d - y, c - x) - start)) % tau * (-t)
        if (a, b) == (c, d):
            sweep = -t * tau  # full circular void
        count = max(2, ceil(abs(sweep) / (2 * acos(max(-1, 1 - tolerance / (r * UNIT))))))
        for i in range(1, count):
            angle = start + sweep * i / count
            pts.append(((x + r * cos(angle)) * UNIT, (y + r * sin(angle)) * UNIT))
    pts.append((c * UNIT, d * UNIT))
    return pts, row[5] * UNIT


def ordered(net):
    rows = net["lines"]
    path = []
    for i, row in enumerate(rows):
        # Short tangent reversals can be crossed by a coarse chord.
        nearby = [rows[j] for j in (i - 1, i + 1) if 0 <= j < len(rows)]
        fine = row[10] and any(dist(s[6:8], s[8:10]) <= 2 for s in nearby)
        path.append(section(row, 0.00001 if fine else 0.0005))
    if abs(path[0][1] - WIDE) < 1e-8:
        path = [(pts[::-1], w) for pts, w in path[::-1]]
    require(abs(path[0][1] - 0.11938) < 1e-8 and abs(path[-1][1] - WIDE) < 1e-8, "exit widths")
    return path
