"""Independent geometric comparison after all S44-R3 tracks are quantized."""

from collections import Counter
from itertools import groupby
from math import dist
import json

from .trunk import stretch
from .geometry import require
from . import reference as ref
from . import planes, redraw, reroute


def path_length(path, anchors):
    start, end = anchors
    cursor = start
    widths = []
    total = 0.0
    for pts, w in path:
        require(len(pts) > 1 and tuple(cursor) == tuple(pts[0]), "open splice or swapped launch")
        require(all(dist(a, b) > 0 for a, b in zip(pts, pts[1:])), "collapsed edge")
        cursor = pts[-1]
        widths.append(round(w, 6))
        total += stretch(pts)
    require(
        tuple(cursor) == tuple(end) and [w for w, _ in groupby(widths)] == [0.11938, 0.14986],
        "wrong terminal or width transition",
    )
    return total


def measure(table, paths, runs):
    totals = {}
    changes = {}
    new_length = 0.0
    layer = Counter()
    require(
        set(table) == set(paths) == ref.expected() and set(runs) == {k[:-1] for k in paths},
        "uncovered channel",
    )
    for tag, record in table.items():
        path = paths[tag]
        ports = redraw.ports(record)
        v = [tuple(round(v * ref.UNIT, 6) for v in v[2:4]) for v in record["vias"]]
        anchors = [min(v, key=lambda q: dist(p, q)) for _, p in ports]
        require(
            len(set(anchors)) == 2 and all(dist(p, q) < 0.16 for (_, p), q in zip(ports, anchors)),
            "launch registration",
        )
        length = path_length(path, anchors)
        totals[tag] = length
        changes[tag] = length - record["length_mm"]
        run = runs[tag[:-1]]
        new = stretch(path[run["starts"]["PN".index(tag[-1])] + 1][0])
        require(3 <= new < length and run["offset_mm"] >= 0.015, "coincident or absent new run")
        new_length += new
        layer[str(record["layer"])] += 1
    max_length_change = max(map(abs, changes.values()))
    max_delta = max(abs(changes[n + "P"] - changes[n + "N"]) for n in runs)
    require(
        max_length_change <= reroute.MAX_CHANGE and max_delta <= reroute.MAX_SKEW_CHANGE,
        "total trace or differential length drift",
    )
    xy = sum(totals.values())
    return dict(
        pairs=len(runs),
        conductors=len(totals),
        per_layer=dict(layer),
        total_xy_mm=round(xy, 6),
        new_run_mm=round(new_length, 6),
        retained_and_tessellated_mm=round(xy - new_length, 6),
        new_fraction=round(new_length / xy, 6),
        max_absolute_change_mm=round(max_length_change, 6),
        max_signed_skew_change_mm=round(max_delta, 6),
        max_final_pair_delta_mm=round(max(abs(totals[n + "P"] - totals[n + "N"]) for n in runs), 6),
        xy_range_mm=[round(f(totals.values()), 6) for f in (min, max)],
    )


def clearances(verified, table, paths):
    import shapely as sh
    import numpy as np
    from .compare import rows, segments
    from .reroute import flatten

    # Independent index over final geometry, not the solver's accepted/rejected flags.
    folder = verified / "tables"
    names = dict(rows(folder, "nets"))
    via = [s for s in rows(folder, "vias") if int(s[7]) in (26, 44)]
    via_index = sh.STRtree(sh.points(np.array([v[2:4] for v in via], float) * ref.UNIT))
    via_r = np.array([int(s[6][5:8]) * 0.0127 for s in via])
    via_n = np.array([names.get(v[1], "") for v in via])
    others = {z: [] for z in ref.TX + ref.RX}
    for row in segments(folder):
        z = row[3] + 1
        if z in others and names.get(str(row[1])) not in table:
            others[z].append(reroute.section(row))
    minima = {}

    def limit(key, values):
        if len(values):
            minima[key] = min(minima.get(key, 1e6), float(np.min(values)))

    for z, controls in others.items():
        parts = []
        for k, path in paths.items():
            if table[k]["layer"] != z:
                continue
            require(sh.LineString(flatten(path)).is_simple, "self-intersection " + k)
            for w, items in groupby(path, key=lambda item: item[1]):
                parts.append((k, w, sh.LineString(flatten(list(items)))))
        net = np.array([k for k, w, g in parts])
        pair = np.array([k[:-1] for k, w, g in parts])
        width = 0.5 * np.array([w for k, w, g in parts])
        lines = np.array([g for k, w, g in parts])
        x, y = sh.STRtree(lines).query(lines, predicate="dwithin", distance=4.0)
        keep = (x < y) & (net[x] != net[y])
        x, y = x[keep], y[keep]
        d = sh.distance(lines[x], lines[y]) - width[x] - width[y]
        limit("within_pair", d[pair[x] == pair[y]])
        limit("between_pairs", d[pair[x] != pair[y]])
        x, y = via_index.query(lines, predicate="dwithin", distance=0.7)
        keep = net[x] != via_n[y]
        x, y = x[keep], y[keep]
        limit("foreign_via_pad", sh.distance(lines[x], via_index.geometries[y]) - width[x] - via_r[y])
        ctl = sh.STRtree([sh.LineString(line) for line, w in controls])
        x, y = ctl.query(lines, predicate="dwithin", distance=3.0)
        limit(
            "non_TSC_cline",
            sh.distance(lines[x], ctl.geometries[y])
            - width[x]
            - np.array([w * 0.5 for line, w in controls])[y],
        )
    require(len(minima) == 4 and min(minima.values()) >= 0.0762, "geometric gap screen")
    return {
        "minimum_mm": {k: round(v, 6) for k, v in minima.items()},
        "other_layer_segments_checked": sum(map(len, others.values())),
        "candidate_vias": len(via),
        "self_crossings": 0,
    }


def geometry(verified, folder):
    def read(path):
        return json.loads(path.read_bytes())

    table = read(verified / "tsc.json")
    paths = read(folder / "trunks.json")
    runs = read(folder / "runs.json")
    result = measure(table, paths, runs)
    result["projections"] = planes.report(verified, table, paths, runs)
    same = planes.copper_screen(verified / "tables", table, paths)
    require(same["region_count"] == 1585 and not same["below_rule"], "foreign copper near new traces")
    result["same_layer"] = same
    result["gaps"] = clearances(verified, table, paths)
    result["rejected_options"] = read(folder / "rejects.json")
    return result
