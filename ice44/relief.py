"""Candidate implicit clearances, never an assertion about Allegro film output.

Use only the foreign holes whose centres are still inside a decoded copper face.
Do not expand an existing void, or infer a rule from a footprint name. Store a
second view, keeping both originals and unmodified polygons for comparison.
"""

from collections import Counter, defaultdict

from math import acos, ceil, pi

from . import assembly, lands, ledger, planes, reference as ref
from .compare import rows, save
from .geometry import require


def opening(kind, w, h, x, y):
    import shapely as sh

    require((kind == 2 and h == w and w > 0) or (kind == 12 and 0 < w < h), "unknown opening")
    delta = (h - w) / 2
    centre = sh.Point(x, y) if not delta else sh.LineString([(x, y - delta), (x, y + delta)])
    # Chord error <= 1 micrometre, subtract only the nominal envelope.
    resolution = max(8, ceil(pi / (4 * acos(max(-1, 1 - 0.002 / w)))))
    return centre.buffer(w / 2, quad_segs=resolution)


class Index:
    def __init__(self, records):
        import shapely as sh

        self.data = records
        families = {(kind, w, h) for x, y, n, key, kind, w, h in records}
        for kind, w, h in families:
            opening(kind, w, h, 0.0, 0.0)
        self.tree = sh.STRtree(sh.points([(x, y) for x, y, *_ in records]) if records else [])

    def foreign(self, net, shape):
        return [
            self.data[i]
            for i in sorted(self.tree.query(shape, predicate="contains").tolist())
            if self.data[i][2] != net
        ]

    def refine(self, net, shape):
        import shapely as sh

        hits = self.foreign(net, shape)
        if not hits:
            return [shape], []
        cutouts = [opening(kind, w, h, x, y) for x, y, n, key, kind, w, h in hits]
        cover = sh.disjoint_subset_union_all(cutouts)
        diff = sh.difference(shape, cover, grid_size=0.000001)
        parts = [g for g in sh.get_parts(diff) if g.geom_type == "Polygon" and g.area > 0]
        require(
            parts and all(p.is_valid for p in parts) and sum(p.area for p in parts) < shape.area,
            "lost copper or invalid clearance result",
        )
        parts.sort(key=lambda p: (p.bounds, p.area))
        return parts, [p[3] for p in hits]


class Field:
    def __init__(self, records):
        import shapely as sh

        self.keys = [v[3] for v in records]
        self.tree = sh.STRtree([opening(k, w, h, x, y) for x, y, n, tag, k, w, h in records])

    def intersects(self, path, distance):
        return sorted(
            self.keys[i] for i in self.tree.query(path, predicate="dwithin", distance=distance)
        )


def padstacks(folder, catalog):
    codes = {k: code for k, n, x, y, sub, flags, code, *_ in rows(folder, "vias")}
    for k, n, x, y, a, b, d, w, flags, _ in assembly.holes(folder):
        group = catalog.groups[codes[k]]
        require(len(group) == b - a + 1 and group[0][1] == d, "changed via layer span")
        if flags == 48:
            group = group[::-1]
        yield "V" + k, int(n), a, group, x * ref.UNIT, y * ref.UNIT
    for k, part, n, label, point, side, angle, pad, *_ in assembly.pins(folder):
        if n == "0" or not pad[2]:
            continue
        group = catalog.groups[pad[0]]
        require(
            len(group) == 44 and group[0][1] == pad[2] and (pad[-3] != 12 or angle == 0),
            "drilled terminal span",
        )
        if side:
            group = group[::-1]
        yield "P" + k, int(n), 1, group, point[0] * ref.UNIT, point[1] * ref.UNIT


def index(pads, z):
    data = []
    for key, n, a, group, x, y in pads:
        if a <= z < a + len(group):
            kind, w, h = group[z - a][4:7]
            if kind:
                data.append((x, y, n, key, kind, w * ref.UNIT, h * ref.UNIT))
    return Index(data)


def fields(verified):
    tables = verified / "tables"
    catalog = lands.Catalog(tables)
    pads = list(padstacks(tables, catalog))
    (sg,) = [int(k) for k, name in rows(tables, "nets") if name == "SG"]
    screens = {}
    for z, plane in planes.read(tables).items():
        import shapely as sh

        area = sh.Polygon(plane["shell"].exterior, [p.exterior for p in plane["windows"]])
        hits = index(pads, z).foreign(sg, area)
        screens[z] = Field(hits)
    return screens


def projections(verified, guide):
    import shapely as sh
    from .trunk import ordered
    from .reroute import flatten

    ref.checked_tables(verified)
    ledger.guide_check(guide)
    lookup = fields(verified)
    t = ledger.read(verified / "tsc.json")
    runs = ledger.read(guide / "runs.json")
    before, after, middle = [set() for _ in range(3)]
    for tag, path in ledger.read(guide / "trunks.json").items():
        entry = t[tag]
        mid = runs[tag[:-1]]["starts"]["PN".index(tag[-1])] + 1
        for z in (entry["layer"] - 1, entry["layer"] + 1):
            for dest, p in [
                (before, flatten(ordered(entry))),
                (after, flatten(path)),
                (middle, path[mid][0]),
            ]:
                for key in lookup[z].intersects(sh.LineString(p), 0.0755):
                    dest.add((tag, z, key))
    return dict(
        openings_per_layer={z: len(f.keys) for z, f in lookup.items()},
        source=sorted(before),
        added=sorted(after - before),
        removed=sorted(before - after),
        guided=sorted(after),
        new_run=sorted(middle),
    )


def materialize(verified, dest):
    """Cache individual polygons privately, one net owner and piece ID per row."""
    import shapely as sh

    ref.checked_tables(verified)
    tables = verified / "tables"
    pads = list(padstacks(tables, lands.Catalog(tables)))
    articles = defaultdict(list)
    for z, k, n, shape, step in planes.artwork(tables):
        articles[z].append((k, n, shape, step))
    dest.mkdir()
    results = []
    with (dest / "surfaces.tsv").open("x") as out, (dest / "masks.tsv").open("x") as masks:
        for z in range(1, 45):
            geo = index(pads, z)
            stats = Counter(bodies=len(articles[z]))
            for k, n, shape, step in articles[z]:
                parts, hits = geo.refine(n, shape)
                stats["holes_by_centre"] += len(hits)
                stats["extra_bodies"] += len(parts) - 1
                for key in hits:
                    masks.write(f"{z}\t{k}\t{key}\n")
                for i, sub in enumerate(parts):
                    body = str(k) if len(parts) == 1 else f"{k}_{i}"
                    stats["points"] += int(sh.get_num_coordinates(sub)) - 1 - len(sub.interiors)
                    out.write(f"{z}\t{body}\t{n}\t{step}\t{sh.to_wkb(sub, hex=True)}\n")
            print(z, dict(stats), flush=True)
            results.append(dict(stats, layer=z))
    data = dict(
        layers=results,
        source=lands.SUPPLEMENT,
        geometry=ref.digest(dest / "surfaces.tsv"),
        masks=ref.digest(dest / "masks.tsv"),
    )
    save(dest / "manifest.json", data)
    return data


def surfaces(dest):
    import shapely as sh

    for z, key, n, step, blob in rows(dest, "surfaces"):
        yield int(z), key, int(n), sh.from_wkb(blob), float(step)


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("verified", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    materialize(args.verified, args.output)
