"""Round holes and two obround slots, in raw BRD coordinates. No machining output."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import floor, hypot
import argparse
from pathlib import Path

from . import assembly, lands, reference as ref
from .compare import save
from .geometry import require


@dataclass(frozen=True)
class Hole:
    key: str
    net: str
    x: float
    y: float
    diameter: int
    first: int
    last: int
    half_run: float = 0.0  # along BRD Y, zero for round holes


def records(folder):
    catalog = lands.Catalog(folder)
    for k, n, x, y, a, b, d, *_ in assembly.holes(folder):
        yield Hole("V" + k, n, x, y, d, a, b)
    for k, part, n, label, p, side, angle, profile, err, refdes, *_ in assembly.pins(folder):
        code, _, dia = profile[:3]
        if not dia or (code == "MTH147C137N" and refdes.startswith("J")):
            continue
        extent = 0.0
        if profile[-3] == 12:
            row = catalog.groups[code][0]
            require(row[0] == 4 and row[2] == dia < row[3] and angle == 0, "unresolved slot")
            extent = (row[3] - dia) / 2
        yield Hole("P" + k, n, *p, dia, 1, 44, extent)


def screen(holes):
    """Sweep by enclosing radius. Earlier centres lie within twice this radius for any hit."""
    ordered = sorted(holes, key=lambda a: (a.diameter + 2 * a.half_run, a.key))
    require(len(set(a.key for a in ordered)) == len(ordered), "duplicate hole")
    grid = defaultdict(list)
    totals = Counter(
        through_projection=0,
        slot_projection=0,
        shared_layer=0,
        separate_span=0,
        separate_span_same_net=0,
    )
    details = []

    def cell(x):
        return floor(x / 4000)

    for a in ordered:
        require(a.diameter > 0 and a.half_run >= 0 and 1 <= a.first < a.last <= 44, "bad bore")
        limit = a.diameter + 2 * a.half_run
        for i in range(cell(a.x - limit), cell(a.x + limit) + 1):
            for j in range(cell(a.y - limit), cell(a.y + limit) + 1):
                for b in grid[i, j]:
                    separation = hypot(a.x - b.x, max(0, abs(a.y - b.y) - a.half_run - b.half_run))
                    gap = separation - (a.diameter + b.diameter) / 2
                    if gap >= 0:
                        continue
                    same = max(a.first, b.first) <= min(a.last, b.last)
                    totals["slot_projection" if a.half_run or b.half_run else "through_projection"] += 1
                    totals["shared_layer" if same else "separate_span"] += 1
                    totals["separate_span_same_net"] += not same and a.net == b.net
                    details.append(
                        dict(
                            a=a.key,
                            b=b.key,
                            layers=sorted([[a.first, a.last], [b.first, b.last]]),
                            same_net=a.net == b.net,
                            shared_layer=same,
                            gap_xy_mm=round(gap * ref.UNIT, 8),
                        )
                    )
        grid[cell(a.x), cell(a.y)].append(a)
    return dict(totals), details


def run(verified, output):
    ref.checked_tables(verified)
    items = list(records(verified / "tables"))
    totals, hits = screen(items)
    counts = Counter(
        "-".join(map(str, a)) + "/" + "-".join(map(str, b)) for a, b in (h["layers"] for h in hits)
    )
    output.mkdir()
    save(output / "pairs.json", hits)
    result = dict(
        counts=totals,
        round_holes=sum(h.half_run == 0 for h in items),
        slots=sum(h.half_run > 0 for h in items),
        by_span=dict(counts),
        pairs_sha256=ref.digest(output / "pairs.json"),
        release="BLOCKED",
    )
    save(output / "drills.json", result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("verified", type=Path)
    p.add_argument("output", type=Path)
    print(run(**vars(p.parse_args())))
