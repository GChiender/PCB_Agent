"""Follow matched vertices of each new P/N trunk and remeasure both cuts in the released BRD.
Report geometric distance only. This is neither time of flight nor a signal-integrity limit.
"""

import argparse
from collections import Counter, defaultdict
from itertools import pairwise
import math
from pathlib import Path
import re
from statistics import median

from . import ledger, reference as ref, roundtrip, trunk
from .geometry import require
from .compare import save


def evidence(key):
    return ledger.read(ref.HERE / "evidence" / (key + ".json"))


def min_pitch(a, b):
    """Minimum norm of a vector interpolated between corresponding chord ends."""
    u, v = trunk.diff(b, a)
    den = u * u + v * v
    t = max(0, min(1, -(a[0] * u + a[1] * v) / den)) if den else 0
    return math.hypot(a[0] + t * u, a[1] + t * v)


def walk(p, n, start):
    require(len(p) == len(n) >= 2 and all(math.isfinite(v) for v in start), "unpaired trunk samples")
    lp = ln = 0.0
    v = trunk.diff(p[0], n[0])
    low = high = math.hypot(*v)
    side = None
    profile = [[0, round(start[0] - start[1], 9)]]
    for i in range(1, len(p)):
        u = v
        v = trunk.diff(p[i], n[i])
        front = trunk.diff(p[i], p[i - 1])
        back = trunk.diff(n[i], n[i - 1])
        require(trunk.dot(front, back) > 0, "inconsistent direction")
        for gap in (u, v):
            for tangent in (front, back):
                cross = tangent[0] * gap[1] - tangent[1] * gap[0]
                if side is None:
                    side = cross
                require(cross * side > 0, "crossing or reversed offset")
        low = min(low, min_pitch(u, v))
        high = max(high, math.hypot(*v))
        lp += math.hypot(*front)
        ln += math.hypot(*back)
        profile.append([round((lp + ln) / 2, 9), round((start[0] - start[1]) + (lp - ln), 9)])
    require(low > 0, "missing pitch")
    return dict(
        profile=profile,
        peak=max(range(len(profile)), key=lambda i: abs(profile[i][1])),
        pitch_mm=[round(low, 9), round(high, 9)],
    )


def cut(a, b, point):
    d = trunk.diff(b, a)
    n = trunk.dot(d, d)
    require(n > 0, "empty exit")
    t = trunk.dot(trunk.diff(point, a), d) / n
    require(0 <= t <= 1 and math.dist(trunk.offset(a, d, t), point) < 1e-6, "moved splice")
    return t * math.sqrt(n)


def edit_line(line):
    fields = dict(roundtrip.ATTR.findall(line))
    name = fields.get("s44_net", "")
    require(
        fields.get("s44_source") == "GUIDED" and re.fullmatch(r"TSC\d\d_(?:TD|RD)[0-7][PN]", name),
        "not a guided line",
    )
    w = roundtrip.nm(fields["thickness"])
    require(w in (119380, 149860), "unknown width")

    def xy(i):
        return roundtrip.nm(fields["y" + i]), roundtrip.nm(fields["x" + i])

    return name, xy("1"), xy("2"), w


def nm(point):
    return tuple(round(a * 1e6) for a in point)


def collect(board, paths, table):
    """A directed, ordered sequence per conductor, with layer, width and XY in nm."""

    def segments(route):
        for points, w in route:
            for a, b in pairwise(points):
                yield nm(a), nm(b), round(w * 1e6)

    pending = {k: segments(v) for k, v in paths.items()}
    counts = Counter()
    z = None
    with board.open() as src:
        for line in src:
            if line.startswith("ha:Cu"):
                z = int(line[5:7])
            if " s44_source=GUIDED;" not in line:
                continue
            key, a, b, w = edit_line(line)
            require(
                key in pending and table[key]["layer"] == z and next(pending[key], None) == (a, b, w),
                "changed native section " + key,
            )
            counts[key] += 1
    require(
        all(next(v, None) is None for v in pending.values())
        and counts.keys() == ref.expected()
        and sum(counts.values()) == 660076,
        "incomplete R12 signal paths",
    )
    return sum(counts.values())


def original(record, cuts, chosen):
    """Order from ASIC, integrate circular arcs analytically, and project splice points to source lines."""
    lines = record["lines"]
    flip = lines[0][5] == 590
    if flip:
        lines = lines[::-1]
    require(lines[0][5] == 470 and lines[-1][5] == 590, "unknown breakout")

    def direction(row):
        a, b = [tuple(v * ref.UNIT for v in row[index : index + 2]) for index in (6, 8)]
        return (b, a) if flip else (a, b)

    length = [ref.length(line) for line in lines]
    require(abs(math.fsum(length) - record["length_mm"]) < 1e-10, "incorrect raw line length")
    start, end = direction(lines[0])[0], direction(lines[-1])[1]
    require(
        math.dist(start, chosen[0][0][0]) < 1e-6 and math.dist(end, chosen[-1][0][-1]) < 1e-6,
        "reversed physical path",
    )
    pin = next(pin for pin in record["pins"] if pin[3].startswith("U1."))
    require(
        pin[4] * ref.UNIT <= start[0] <= pin[6] * ref.UNIT
        and pin[5] * ref.UNIT <= start[1] <= pin[7] * ref.UNIT,
        "not the ASIC end",
    )
    a, b = cuts
    trunk_pts, width = chosen[a + 1]
    values = []
    for key, point in ((a, trunk_pts[0]), (b, trunk_pts[-1])):
        require(
            lines[key][10] == 0 and lines[key][5] == 590 and width == trunk.WIDE,
            "splice not in a straight wide section",
        )
        values.append(math.fsum(length[:key]) + cut(*direction(lines[key]), point))
    return values


def per_pair(name, paths, table, run):
    import shapely as sh

    vp, vn = [table[name + s] for s in "PN"]
    require(vp["layer"] == vn["layer"], "mismatched layer")
    coded = []
    start = []
    end = []
    cuts = []
    for s, record, a, b in zip("PN", (vp, vn), run["starts"], run["ends"], strict=True):
        route = paths[name + s]
        cuts.append(original(record, (a, b), route))
        start.append(math.fsum(trunk.stretch(pts) for pts, w in route[: a + 1]))
        end.append(math.fsum(trunk.stretch(pts) for pts, w in route))
        coded.append(route[a + 1][0])
    p, n = coded
    require(len(p) + len(n) == run["points"], "mismatched control points")
    data = walk(p, n, start)
    peak = data["peak"]
    offsets = [round(a - b, 9) for a, b in zip(*cuts, strict=True)]
    true = sh.LineString(p).distance(sh.LineString(n))
    require(true > trunk.WIDE and true <= data["pitch_mm"][0] + 1e-8, "unreconciled pitch minimum")
    old = vp["length_mm"] - vn["length_mm"]
    return dict(
        data,
        z=vp["layer"],
        peak_p=p[peak],
        peak_n=n[peak],
        nearest_mm=round(true - trunk.WIDE, 9),
        before_cuts_mm=offsets,
        before_end_mm=round(old, 9),
        end_mm=round(end[0] - end[1], 9),
        end_change_mm=round(end[0] - end[1] - old, 9),
        path_mm=[round(v, 9) for v in end],
    )


def summary(result):
    peaks = {k: abs(v["profile"][v["peak"]][1]) for k, v in result.items()}

    def keymax(metric):
        key = max(result, key=lambda k: metric(result[k]))
        return dict(pair=key, value_mm=metric(result[key]))

    return dict(
        count=len(peaks),
        stations=sum(len(v["profile"]) for v in result.values()),
        peak=keymax(lambda v: abs(v["profile"][v["peak"]][1])),
        peak_median_mm=round(median(peaks.values()), 9),
        interior_peaks=sum(0 < v["peak"] < len(v["profile"]) - 1 for v in result.values()),
        pitch_mm=[
            min(v["pitch_mm"][0] for v in result.values()),
            max(v["pitch_mm"][1] for v in result.values()),
        ],
        min_edge_mm=min(v["nearest_mm"] for v in result.values()),
        end=keymax(lambda v: abs(v["end_mm"])),
        max_end_change=keymax(lambda v: abs(v["end_change_mm"])),
        peak_minus_final=keymax(lambda v: round(abs(v["profile"][v["peak"]][1]) - abs(v["end_mm"]), 9)),
        max_cut_change=keymax(
            lambda v: round(max(abs(v["before_cuts_mm"][i] - v["profile"][i][1]) for i in (0, -1)), 9)
        ),
    )


def read(path, source):
    proof = evidence("tandem")
    require(
        proof["source"] == source == evidence("model12")["source"]
        and proof["release"] == "BLOCKED"
        and proof["timing_verified"] is False
        and ref.digest(path) == proof["details"],
        "unverified pair study",
    )
    data = ledger.read(path)
    require(
        {k + s for k in data for s in "PN"} == ref.expected()
        and all(proof[k] == v for k, v in summary(data).items()),
        "wrong pair study",
    )
    return data


def run(verified, guide, board, output):
    ref.checked_tables(verified)
    model = evidence("model12")
    require(
        ref.digest(board) == model["source"]
        and model["release"] == "BLOCKED"
        and ledger.guide_check(guide) == "R6",
        "unverified experiment",
    )
    table = ledger.read(verified / "tsc.json")
    paths = ledger.read(guide / "trunks.json")
    runs = ledger.read(guide / "runs.json")
    require(
        set(paths) == set(table) == ref.expected() and set(runs) == {k[:-1] for k in paths},
        "missing pair",
    )
    readback = collect(board, paths, table)
    data = {k: per_pair(k, paths, table, v) for k, v in sorted(runs.items())}
    layers = defaultdict(dict)
    for k, v in data.items():
        layers[v["z"]][k] = v
    require(
        set(layers) == set(ref.TX + ref.RX) and all(len(v) == 128 for v in layers.values()),
        "layer coverage",
    )
    checks = summary(data)
    earlier = evidence("repair")["geometry"]
    require(
        round(checks["max_end_change"]["value_mm"], 6) == earlier["max_signed_skew_change_mm"]
        and round(checks["end"]["value_mm"], 6) == earlier["max_final_pair_delta_mm"],
        "different length result",
    )
    output.mkdir()
    save(output / "details.json", data)
    worst = checks["peak"]["pair"]
    report = dict(
        checks,
        model=model["revision"],
        source=model["source"],
        details=ref.digest(output / "details.json"),
        checked_lines=readback,
        guide=ref.digest(guide / "runs.json"),
        by_layer={z: summary(v) for z, v in layers.items()},
        example=dict(
            pair=worst,
            z=data[worst]["z"],
            peak_index=data[worst]["peak"],
            splice_values_mm=[data[worst]["profile"][i][1] for i in (0, -1)],
            before_cuts_mm=data[worst]["before_cuts_mm"],
            before_end_mm=data[worst]["before_end_mm"],
            end_mm=data[worst]["end_mm"],
        ),
        release="BLOCKED",
        timing_verified=False,
    )
    save(output / "tandem.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for f in ("verified", "guide", "board", "output"):
        parser.add_argument(f, type=Path)
    print(run(**vars(parser.parse_args()))["example"])
