"""Compare the mechanical features in both drawings to BRD before associating the STEP solid."""

import argparse
from collections import Counter
from itertools import pairwise, takewhile
from math import dist, hypot, pi
from pathlib import Path
import re

from . import body, drillcheck, ledger, reference as ref, roundtrip
from .compare import save
from .geometry import require


def parse(stream):
    # Padstack instances occur before the copper layers. Reuse only the
    # file-format reader. Do not call the function used to draw the bores.
    header = list(takewhile(lambda row: not row.startswith("ha:Cu"), stream))
    shapes = roundtrip.prototypes(header)
    owner = "board"
    holes = {}
    for line in header:
        if sub := re.match(r"ha:subc\.(\d+) ", line):
            owner = sub[1]
        if "ha:padstack_ref." not in line:
            continue
        require("rot=0; xmirror=0; smirror=0;" in line, "unexpected bore transform")
        attrs = dict(roundtrip.ATTR.findall(line))
        pin = attrs.get("s44_pin")
        key = pin or attrs["s44_id"]
        props, faces = shapes[owner if pin else "board", attrs["proto"]]
        values = dict(props)
        dia, extent = values["hdia"], 0
        slots = [(kind, fields) for sides, kind, fields in faces if "mech" in sides]
        if slots:
            require(not dia and len(slots) == 1 and slots[0][0] == "ps_line", "ambiguous slot")
            mech = dict(slots[0][1])
            require(
                mech["x2"] == -mech["x1"] > 0 and mech["square"] == mech["y1"] == mech["y2"] == 0,
                "expected centred slot along BRD Y",
            )
            dia, extent = mech["thickness"], mech["x2"]
        if not dia:
            continue
        require(key not in holes and dia > 0, "duplicate or invalid drill")
        holes[key] = (
            roundtrip.nm(attrs["y"]),
            roundtrip.nm(attrs["x"]),
            dia,
            1 + values["htop"],
            44 - values["hbottom"],
            extent,
            values["hplated"],
        )
    return holes


def compare(holes, targets):
    expected = {h.key: h for h in targets}
    require(
        holes and holes.keys() == expected.keys() and len(holes) == len(targets), "different hole set"
    )
    maximum = 0
    for key, (x, y, d, start, end, half, plated) in holes.items():
        h = expected[key]
        offset = dist((x / 1e6, y / 1e6), (h.x * ref.UNIT, h.y * ref.UNIT))
        maximum = max(maximum, offset)
        require(
            (h.first, h.last) == (start, end)
            and d == round(h.diameter * ref.UNIT * 1e6)
            and half == round(h.half_run * ref.UNIT * 1e6)
            and offset <= 0.000001
            and (plated or (key.startswith("P") and h.net == "0")),
            "BRD drill discrepancy " + key,
        )
    return dict(
        holes=len(holes),
        max_center_mm=round(maximum, 10),
        slots=sum(h[5] > 0 for h in holes.values()),
        unplated=sum(not h[6] for h in holes.values()),
        spans=dict(Counter(f"{h[3]}-{h[4]}" for h in holes.values())),
    )


def loops(stream):
    rings = []
    active = []
    for line in stream:
        if "s44=profile;" not in line:
            continue
        v = dict(roundtrip.ATTR.findall(line))
        a, b = [tuple(roundtrip.nm(v[c + i]) / 1e6 for c in "yx") for i in "12"]
        if not active:
            active.append(a)
        require(active[-1] == a and a != b, "broken boundary")
        active.append(b)
        if active[-1] == active[0]:
            rings.append(active)
            active = []
    require(not active, "open boundary")
    return rings


def contours(rings, dims, slot):
    width, height, r = dims
    counts = [len(p) - 1 for p in rings]
    require(counts == [132, 162], "outline count")

    def outer(x, y):
        return abs(
            hypot(
                max(abs(x - width / 2) - width / 2 + r, 0), max(abs(y - height / 2) - height / 2 + r, 0)
            )
            - r
        )

    def inner(x, y):
        return abs(hypot(max(abs(x - slot.x) - slot.h, 0), y - slot.y) - slot.r)

    records = []
    for poly, measure, length in zip(
        rings, (outer, inner), (2 * (width + height - 4 * r) + 2 * pi * r, 4 * slot.h + 2 * pi * slot.r)
    ):
        require(poly[0] == poly[-1] and len(set(poly)) == len(poly) - 1, "invalid outline")
        perimeter = sum(dist(a, b) for a, b in pairwise(poly))
        deviation = max(measure(*p) for p in poly)
        chord = max(measure((a + c) / 2, (b + d) / 2) for (a, b), (c, d) in pairwise(poly))
        # One grid step is a scope check. Keep the finer 0.1 um discrepancy
        # visible, independently of whether both EDA revisions agree.
        require(
            abs(perimeter - length) < 0.003 and deviation < ref.UNIT and chord < 0.0007,
            "unexpected outline approximation",
        )
        records.append(
            dict(
                max_vertex_mm=round(deviation, 10),
                max_midpoint_mm=round(chord, 10),
                vertices_within_0_1_um=deviation < 0.0001,
                perimeter_delta_mm=round(perimeter - length, 10),
            )
        )
    return dict(
        pieces=counts,
        rings=records,
        max_vertex_mm=max(r["max_vertex_mm"] for r in records),
        max_midpoint_mm=max(r["max_midpoint_mm"] for r in records),
        vertices_within_0_1_um=all(r["vertices_within_0_1_um"] for r in records),
        brd_grid_mm=ref.UNIT,
        slot_center_mm=[slot.x, slot.y],
    )


def run(verified, earlier, current, step):
    fact = ledger.read(ref.HERE / "evidence/body.json")
    require(ref.digest(step) == fact["file"], "wrong through-body model")
    dims, cuts, _ = body.subject(verified)
    holes = list(drillcheck.records(verified / "tables"))
    previous = None
    sources = {}
    for rev, path in [(8, earlier), (12, current)]:
        source = ref.digest(path)
        require(
            source == ledger.read(ref.HERE / f"evidence/model{rev}.json")["source"],
            "unregistered drawing",
        )
        sources[f"R{rev}"] = source
        with path.open() as f:
            table = parse(f)
            rings = loops(f)
        require(previous is None or previous == (table, rings), "changed mechanical features")
        previous = table, rings
    summary = compare(table, holes)
    shape = contours(rings, dims, next(c for c in cuts if c.key == "Outline"))
    readback = body.inspect(step, dims, cuts, fact["bbox_mm"][2])
    require(
        readback == fact["readback"]
        and summary["holes"] == 55920
        and summary["slots"] == 2
        and len(cuts) == 8736,
        "STEP comparison failed",
    )
    return dict(
        sources=sources,
        step=fact["file"],
        eda=summary,
        outline=shape,
        step_readback=readback,
        step_voids=len(cuts),
        missing_partial_depth=fact["omitted_partial_depth"],
        hardware_fit_signed=False,
        release="BLOCKED",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("verified", "earlier", "current", "step", "output"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    save(a.output, run(a.verified, a.earlier, a.current, a.step))
