"""Interpretations specific to IceCube SMB B0001-05. No machining commands."""

from collections import Counter, defaultdict
import json
import math
import re

from .compare import rows, segments
from .geometry import require
from .reference import UNIT


def span(name, count, flags):
    """Infer extent from artwork and charts, not pad names alone."""
    if count == 1:
        require(name.startswith(("TP", "TVE")), "unknown single-layer marker")
        return None
    require(
        flags in (16, 17, 48, 144) and re.fullmatch(r"V\d{3}C\d{3}P?_ANTI\d+[_A-Z0-9-]*", name),
        "unknown hole",
    )
    if count in (2, 3):
        if name.endswith(f"_1-{count}") and flags in (16, 17):
            return 1, count
        if (name.endswith(f"_{45 - count}TO44") and flags == 16) or (
            name.endswith(f"_1-{count}") and flags == 48
        ):
            return 45 - count, 44
    elif flags != 48:
        if count == 26 and ("1-26" in name or name == "V005C015_ANTI23"):
            return 1, 26
        if count == 18 and name.endswith("27-44"):
            return 27, 44
        if count == 44 and "-" not in name and "TO44" not in name:
            return 1, 44
    raise ValueError(f"unresolved drill stack {name}")


def attached(extent, ends):
    a, b = extent
    require(all(a <= z <= b for z in ends), "trace meets hole outside span")
    return True


def pose(origin, local, turn, side):
    require(side in (0, 1), "unresolved side")
    x, y = local
    if side:
        x = -x
    phi = math.radians(turn * 0.001)
    c, s = math.cos(phi), math.sin(phi)
    return (origin[0] + round(x * c - y * s), origin[1] + round(x * s + y * c))


def merge_fixings(centres, contacts):
    """Map coincident J and ME entries to the same feature, retain both record keys."""
    matched = {}
    gaps = []
    for label, p in contacts.items():
        gap, owner = min((math.dist(p, q), k) for k, q in centres.items())
        require(gap <= 0.001 and owner not in matched.values(), "shared centre not corroborated")
        matched[label] = owner
        gaps.append(gap)
    require(len(matched) == len(centres), "missing connector fixing")
    return matched, gaps


def placement(origin, data, turn, side):
    x, y, rotation, _, dx, dy = data
    return pose(origin, pose((x, y), (dx, dy), rotation, 0), turn, side)


def confirm(charts, stack, counts, pin_drills):
    expected = Counter()
    for row in charts:
        pair = tuple(stack.index(z) + 1 for z in row["span"].split(" to "))
        require(len(pair) == 2 and pair not in expected, "duplicate chart")
        expected[pair] = row["quantity"]
    full = Counter(counts)
    full[(1, 44)] += pin_drills
    require(expected == full, "chart disagreement")
    return True


def holes(folder):
    for row in rows(folder, "vias"):
        k, net, x, y, kind, flags, template, layers, wrapper, drill = row
        ext = span(template, int(layers), int(flags))
        if not ext:
            require(drill == "0", "unexpected surface marker")
            continue
        require(
            kind == "18" and int(template[1:4]) * 100 == int(drill) and net != "0",
            "drill field disagreement",
        )
        yield (
            k,
            net,
            int(x),
            int(y),
            *ext,
            int(drill),
            100 * int(template[5:8]),
            int(flags),
            int(wrapper),
        )


def pins(folder):
    positions = {k: tuple(map(int, p)) for k, *p in rows(folder, "poses")}
    parts = {k: row for k, *row in rows(folder, "components")}
    pads = {k: (name, *map(int, n)) for k, name, *n in rows(folder, "pads")}
    used = set()
    for k, part, net, label, x, y, x2, y2, _ in rows(folder, "pins"):
        ref, ox, oy, turn, side, fp, *_ = parts[part]
        origin = (int(ox), int(oy))
        t, s = int(turn), int(side)
        data = positions[k]
        predicted = placement(origin, data, t, s)
        point = ((int(x) + int(x2)) * 0.5, (int(y) + int(y2)) * 0.5)
        err = math.dist(predicted, point)
        require(err <= 1 and k not in used, "pad position disagrees with local coordinate transform")
        used.add(k)
        angle = (t + (-1 if s else 1) * data[2]) % 360000
        yield k, part, net, label, point, s, angle, pads[k], err, ref, origin, fp, data
    require(used == positions.keys() == pads.keys(), "unmatched padstack")


def assess(verified):
    folder = verified / "tables"
    ends = defaultdict(set)
    for s in segments(folder):
        for x, y in (s[6:8], s[8:10]):
            ends[str(s[1]), x, y].add(s[3] + 1)
    totals = Counter()
    covered = Counter()
    reflected = hits = 0
    locations = set()
    for k, net, x, y, a, b, d, w, flags, wrap in holes(folder):
        totals[a, b] += 1
        require((x, y) not in locations, "multiple barrels at one location")
        locations.add((x, y))
        active = ends[net, x, y]
        attached((a, b), active)
        if active:
            covered[a, b] += 1
        if flags == 48:
            reflected += 1
            hits += int(bool(active))
    details = json.loads((verified / "reference.json").read_bytes())
    stack = [n for k, n in rows(folder, "layers")]
    j, me = {}, {}
    pin_drills = 0
    count = Counter()
    max_error = 0
    for k, part, net, label, point, side, angle, data, error, ref, origin, fp, rel in pins(folder):
        count["bottom" if side else "top"] += 1
        count["offset"] += int(any(rel[4:]))
        max_error = max(max_error, error)
        if data[1] == 44:
            pin_drills += 1
            if data[0] == "MTH147C137N":
                dest = me if ref.startswith("ME") else j
                dest[k] = tuple(p * UNIT for p in point)
    matches, gaps = merge_fixings(me, j)
    confirm(details["drill_charts"], stack, totals, pin_drills)
    require(
        len(matches) == 64 and pin_drills == 311 and len(locations) == 55673 and reflected == 285,
        "SMB hole scope",
    )
    surface = details["BRD"]["x33_records_including_test_objects"] - len(locations)
    return dict(
        pin_registration=dict(count, max_error_mm=round(max_error * UNIT, 8)),
        span_correlation=[
            dict(start=a, stop=b, records=n, observed_with_trace=covered[a, b])
            for (a, b), n in sorted(totals.items())
        ],
        reflection_candidates=reflected,
        reflections_with_trace=hits,
        via_records=len(locations),
        non_drilled_markers=surface,
        pin_drill_records=pin_drills,
        total_chart_records=sum(totals.values()) + pin_drills,
        shared_features=len(matches),
        coincident=sum(d == 0 for d in gaps),
        shared_max_error_mm=round(max(gaps), 8),
        machine_file_validated=False,
    )
