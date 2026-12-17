"""Additional pad profiles for B0001-05. Local XY is not yet the drawing frame."""

from collections import defaultdict
from itertools import groupby
from math import cos, sin, radians

from . import reference as ref
from .compare import segments, rows
from .geometry import require
from .layout import mm
from .planes import contour

SUPPLEMENT = {
    "profiles.tsv": "3f6f2300daa1ae78aeafb67631932a14e8788e7216329e45a06db2efc81ead11",
    "special.tsv": "313f8ff459f337235201cc26c9edef27f63acbd66617bdf069a64b0d265619b8",
}


def confirm(tables):
    for name, sha in SUPPLEMENT.items():
        require(ref.digest(tables / name) == sha, "unverified supplemental file " + name)


def local(points, centre, side, angle):
    """Placed in BRD coordinates. angle is already reflected by assembly.pins()."""
    require(side in (0, 1), "board face")
    t = radians(angle * 0.001)
    c, s = cos(t), sin(t)
    a, b = centre
    return [
        (round(a + c * x - s * y, 6) or 0.0, round(b + s * x + c * y, 6) or 0.0)
        for u, y in points
        for x in [-u if side else u]
    ]


def checked(points, w, h):
    import shapely as sh

    require(len(points) > 3 and points[0] == points[-1], "open pad contour")
    p = sh.Polygon(points)
    # Some asymmetric SH* shapes are 0.1 mil smaller than the bounding dimensions.
    require(
        p.is_valid
        and p.area > 0
        and all(abs(a - b) < 0.00255 for a, b in zip(p.bounds, (-w / 2, -h / 2, w / 2, h / 2))),
        "pad polygon outside source tolerances",
    )
    return p


def slot(index, hole, land, angle):
    """Obround copper and matching mechanical slot. Never approximate by a routed outline."""
    require(
        0 < hole[0] < hole[1]
        and 0 < land[0] < land[1]
        and all(a < b for a, b in zip(hole, land))
        and angle % 90000 == 0,
        "invalid plated slot",
    )

    def cap(dims, mask):
        w, h = dims
        length = (h - w) * ref.UNIT / 2
        x, y = local([(0.0, length)], (0.0, 0.0), 0, angle)[0]
        body = f"x1={mm(-y or 0.0)}; y1={mm(-x or 0.0)}; x2={mm(y)}; y2={mm(x)};"
        return (
            "ha:ps_shape_v4 { ha:combining { } ha:ps_line { "
            + body
            + " thickness="
            + mm(w * ref.UNIT)
            + "; square=0; } ha:layer_mask { "
            + mask
            + " } clearance=0; }"
        )

    shapes = [cap(land, "copper=1; " + s + "=1;") for s in ("top", "intern", "bottom")]
    shapes.append(cap(hole, "mech=1;"))
    return (
        f"ha:ps_proto_v6.{index} {{ hdia=0mm; hplated=1; htop=0; hbottom=0; "
        f"li:shape {{ {' '.join(shapes)} }} }}"
    )


class Catalog:
    def __init__(self, tables):
        confirm(tables)
        self.groups = defaultdict(list)
        for k, code, count, i, *data in rows(tables, "profiles"):
            group = self.groups[code]
            require(len(group) == int(i) and int(i) < int(count), "pad layers")
            group.append(tuple(map(int, data)))
        shapes = {
            k: contour(list(g), 0.0001)
            for k, g in groupby(segments(tables, "special"), key=lambda r: r[0])
        }
        self.outlines = {}
        used = {r[1] for r in rows(tables, "pads")}
        for code in used:
            row = self.groups[code][0]
            if row[7] == 22:
                loop = shapes[row[-1]]
                checked(loop, row[8] * ref.UNIT, row[9] * ref.UNIT)
                self.outlines[code] = loop
        require(len(self.outlines) == 8, "wrong special pad family count")

    def copper(self, code, side, angle, centre=(0.0, 0.0)):
        return local(self.outlines[code], centre, side, angle)

    def shape(self, index, code, side, angle):
        from .context import prototype

        # Use the same polygon order on mirrored and top footprints.
        poly = self.copper(code, side, angle)
        if side:
            poly.reverse()
        coords = [mm(i) for x, y in poly[:-1] for i in (y, x)]
        return prototype(index, [("top", "bottom")[side]], "li:ps_poly { " + "; ".join(coords) + "; }")

    def plated(self, index, code, angle):
        row = self.groups[code][0]
        require(row[0] == 4 and row[1] == row[2] and row[7] == 12, "slot family")
        return slot(index, row[2:4], row[8:10], angle)
