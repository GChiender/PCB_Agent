"""Edge spacing between holes on *shared* layers. Layer numbers never imply depth.

Use an x sweep independent of the original spatial grid. Lines may be zero
length (round bore) or vertical (obround). No manufacturing tolerances assumed.
"""

import argparse
from collections import Counter
import heapq
from math import hypot
from pathlib import Path

from . import backdrill, drillcheck, ledger, reference as ref, sweep
from .compare import save
from .geometry import require
from .masks import facts


def near(holes, enlarged, band):
    """Yield each pair within band of the maximum XY envelope exactly once."""

    def box(h):
        radius = enlarged.get(h.key, (h.diameter,))[0] / 2
        return h.x - radius, h.x + radius, h.y - radius - h.half_run, h.y + radius + h.half_run, h.key, h

    active = {}
    ends = []
    for left, right, bottom, top, key, item in sorted(map(box, holes)):
        while ends and ends[0][0] < left - band:
            del active[heapq.heappop(ends)[1]]
        for low, high, other in active.values():
            if bottom > high + band or low > top + band:
                continue
            separation = hypot(
                item.x - other.x, max(0, abs(item.y - other.y) - item.half_run - other.half_run)
            )
            if separation <= (right - left + high - low - 2 * other.half_run) / 2 + band:
                yield item, other, separation
        active[key] = (bottom, top, item)
        heapq.heappush(ends, (right, key))


def inspect(holes, enlarged, band=1600):
    all_keys = {h.key for h in holes}
    require(len(all_keys) == len(holes) and enlarged.keys() <= all_keys and band > 0, "wrong holes")
    for h in holes:
        require(h.half_run >= 0 and h.diameter > 0 and 1 <= h.first < h.last <= 44, "invalid hole")
        if h.key in enlarged:
            dia, start, end = enlarged[h.key]
            require(
                h.first <= start <= end <= h.last and dia > h.diameter and not h.half_run,
                "invalid enlargement",
            )
    nearest = {}
    nominal = {}
    expanded = {}
    tallies = Counter()

    def keep(group, layer, gap, key):
        prior = nearest.get((group, layer))
        if prior is None or (gap, key) < prior:
            nearest[(group, layer)] = (gap, key)

    for a, b, sep in near(holes, enlarged, band):
        key = tuple(sorted((a.key, b.key)))
        first, last = max(a.first, b.first), min(a.last, b.last)
        cuts = [enlarged.get(h.key, (h.diameter, 0, 0)) for h in (a, b)]
        gap = sep - (a.diameter + b.diameter) / 2
        bound = sep - (cuts[0][0] + cuts[1][0]) / 2
        tallies["near"] += 1
        if a.half_run or b.half_run:
            tallies["slots"] += 1
        if first > last:
            if gap < 0:
                nominal[key] = round(gap * ref.UNIT, 8)
            if bound < 0:
                expanded[key] = round(bound * ref.UNIT, 8)
            continue
        # A conservative screen uses the largest diameter throughout each hole.
        require(bound > 0, f"shared layer at or below zero web {key}")
        tallies["shared"] += 1
        if gap <= band:
            keep("nominal", 0, gap, key)
        keep("bound", 0, bound, key)
        if a.key in enlarged or b.key in enlarged:
            tallies["with_enlargement"] += 1
        foreign = a.net != b.net and not {"0", ""}.intersection((a.net, b.net))
        for z in range(first, last + 1):
            da = cuts[0][0] if cuts[0][1] <= z <= cuts[0][2] else a.diameter
            db = cuts[1][0] if cuts[1][1] <= z <= cuts[1][2] else b.diameter
            adjusted = sep - (da + db) / 2
            if adjusted <= band:
                keep("actual", z, adjusted, key)
                if foreign:
                    keep("foreign", z, adjusted, key)
                if adjusted < gap:
                    keep("expanded", z, adjusted, key)

    def report(which):
        return {
            str(z): dict(ids=list(key), gap_mm=round(d * ref.UNIT, 9))
            for (g, z), (d, key) in nearest.items()
            if g == which
        }

    return dict(
        nominal=nominal,
        expanded=expanded,
        closest=report("actual"),
        foreign=report("foreign"),
        cuts=report("expanded"),
        uniform=report("nominal").get("0"),
        bound=report("bound").get("0"),
        tallies=dict(tallies),
        band_mm=band * ref.UNIT,
    )


def slot_webs(holes, enlarged):
    """Exhaustive check even for slot neighbors outside the general search band."""
    answers = {}
    for slot in (h for h in holes if h.half_run):
        require((slot.first, slot.last) == (1, 44), "partial depth slot")

        def neighbor(b):
            # Distance between the intervals, using the nearest opposing ends or
            # their common y if the orthogonal projections intersect.
            dy = max(
                0,
                slot.y - slot.half_run - (b.y + b.half_run),
                b.y - b.half_run - (slot.y + slot.half_run),
            )
            d = hypot(slot.x - b.x, dy) - slot.diameter / 2
            return d - enlarged.get(b.key, (b.diameter,))[0] / 2, d - b.diameter / 2, b.key

        candidates = [neighbor(q) for q in holes if q.key != slot.key]
        lo, _, key = min(candidates)
        _, nom, old = min(candidates, key=lambda row: row[1:])
        answers[slot.key] = dict(
            neighbor=key,
            bound_mm=round(lo * ref.UNIT, 9),
            nominal_neighbor=old,
            nominal_mm=round(nom * ref.UNIT, 9),
        )
    return answers


def confirm(holes, rows, hits):
    by_key = {h.key: h for h in holes}
    pending = dict(hits)
    result = Counter(projected=0, same_net=0, interface=0, interface_foreign=0)
    for row in rows:
        key = tuple(sorted((row["a"], row["b"])))
        require(key in pending and pending.pop(key) == row["gap_xy_mm"], "different projected holes")
        a, b = sorted([by_key[k] for k in key], key=lambda h: h.first)
        same = a.net == b.net
        require(
            not row["shared_layer"]
            and a.last < b.first
            and same == row["same_net"]
            and row["layers"] == [[a.first, a.last], [b.first, b.last]],
            "different layer pair",
        )
        on_seam = (a.last, b.first) == (26, 27)
        result.update(
            projected=1,
            same_net=int(same),
            interface=int(on_seam),
            interface_foreign=int(on_seam and not same),
        )
    require(not pending, "omitted overlap")
    return dict(result)


def run(verified, board, marks, nominal, expanded, output):
    ref.checked_tables(verified)
    runtime = facts("runtime12")
    proof = facts("sweep-profile")
    require(
        ref.digest(board) == facts("model12")["source"] == runtime["source"]
        and runtime["checked_twice"]
        and runtime["group_and_layer"]
        and runtime["release"] == "BLOCKED"
        and ref.digest(marks) == proof["input_marks"] == facts("backdrill")["marks"]
        and ref.digest(nominal) == facts("drills")["pairs_sha256"]
        and ref.digest(expanded) == proof["expanded"],
        "unregistered drill model",
    )
    holes = list(drillcheck.records(verified / "tables"))
    schedule = ledger.read(marks)
    cuts = {}
    for key, item in schedule.items():
        links = set(item["wire_layers"])
        span = backdrill.guard(item["direction"], links, links, set(item["taps"]))
        cuts[key] = (sweep.diameter(item), min(span), max(span))
    require(
        len(holes) == 55920 and sum(h.half_run > 0 for h in holes) == 2 and len(cuts) == 4330,
        "wrong tool inventory",
    )
    result = inspect(holes, cuts)
    raw = confirm(holes, ledger.read(nominal), result.pop("nominal"))
    extra = confirm(holes, ledger.read(expanded), result.pop("expanded"))
    require(
        len(result["closest"]) == 44
        and result["cuts"]
        and result["bound"]
        and result["uniform"]
        and (raw["projected"], extra["projected"]) == (621, 716),
        "incomplete search",
    )
    report = dict(
        result,
        model="S44-R12",
        source=runtime["source"],
        nominal_xy=raw,
        enlarged_xy=extra,
        slots=slot_webs(holes, cuts),
        holes=len(holes),
        cuts_count=len(cuts),
        release="BLOCKED",
        axial_gap_mm=None,
        nominal_inputs=True,
        manufacturing_signoff=False,
    )
    save(output, report)
    return report


def attach(data, proof):
    """Re-measure from the browser's drill table, including any local recess."""
    from math import dist

    require(
        proof["source"] == data["hash"]
        and proof["release"] == "BLOCKED"
        and proof["manufacturing_signoff"] is False
        and proof["axial_gap_mm"] is None,
        "unverified web study",
    )
    holes = {r[0]: (r[1], b) for r, b in zip(data["drillInfo"], data["barrels"], strict=True)}

    def spec(key, z):
        net, via = holes[key]
        require(via[2] <= z <= via[3], "no common layer")
        enlarged = False
        d = via[4]
        if key in data["recess"]:
            mark = data["recess"][key]
            low, high = sorted(mark["direction"][:2])
            if low <= z <= high:
                enlarged = True
                d = mark["diameter"]
        return net, via[:2], d, enlarged

    for kind in ("closest", "foreign", "cuts"):
        table = proof[kind]
        layers = {str(i) for i in range(1, 45)}
        require(
            table and table.keys() <= layers and (kind == "cuts" or table.keys() == layers),
            "missing layer witnesses",
        )
        for z, witness in table.items():
            a, b = (spec(key, int(z)) for key in witness["ids"])
            gap = dist(a[1], b[1]) - (a[2] + b[2]) / 2
            require(
                0 < witness["gap_mm"]
                and abs(gap - witness["gap_mm"]) < 1e-8
                and (kind != "foreign" or a[0] != b[0])
                and (kind != "cuts" or a[3] or b[3]),
                "different web",
            )
    data["webs"] = proof


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in "verified board marks nominal expanded output".split():
        p.add_argument(name, type=Path)
    report = run(**vars(p.parse_args()))
    print(report["nominal_xy"], report["enlarged_xy"], report["uniform"], report["bound"])
