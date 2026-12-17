"""Correlate the observed x2F word, backdrill tables and electrical taps on this one BRD.
A classification hypothesis for review only. Does not generate machining data.
"""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import sqlite3
from . import assembly, compare, ledger, reference as ref, trace
from .geometry import require


def bounds(first, last, word):
    """A nonzero high or low byte predicts the offset from one face to the protected layer."""
    high, low = divmod(word, 256)
    require(
        1 <= first < last <= 44
        and 0 < word < 65536
        and bool(high) != bool(low)
        and 1 < high + low < last - first,
        "ambiguous or out-of-range direction",
    )
    return (last, last - high + 1, last - high) if high else (first, first + low - 1, first + low)


def guard(key, raw, actual, links):
    start, stop, keep = key
    step = 1 if start < keep else -1
    require(
        1 <= min(key) < max(key) <= 44 and stop + step == keep and abs(start - keep) >= 2,
        "stop layer not adjacent to protected trace",
    )
    sweep = list(range(min(start, stop), max(start, stop) + 1))
    require(
        raw == actual
        and keep in raw
        and actual <= links
        and all(step * (layer - keep) >= 0 for layer in links),
        "missing trace or contact inside nominal recess",
    )
    return sweep


def charts(records, names):
    table = {}
    for r in records:
        key = tuple(names.get(r[k]) for k in ("start", "stop", "must_not_cut"))
        require(
            None not in key
            and key not in table
            and r["quantity"] > 0
            and r["stub"] == "-"
            and r["max_depth_mil"] > 0
            and r["size_mil"] > 0,
            "ambiguous drill table",
        )
        guard(key, {key[-1]}, {key[-1]}, {key[-1]})
        table[key] = r
    return table


def reconcile(table, matched):
    require(
        table and Counter(matched) == {k: d["quantity"] for k, d in table.items()},
        "missing or excess marks per chart",
    )
    return True


def pairing(projections, marked):
    total = Counter(marked=0, tsc=0, interface=0, different_net=0)
    for p in projections:
        a, b = p["a"], p["b"]
        left, right = p["layers"]
        require(
            not p["shared_layer"] and left[1] < right[0] and not (a in marked and b in marked),
            "check hole strata",
        )
        interface = (left[1], right[0]) == (26, 27)
        tag = marked.get(a) or marked.get(b)
        total["different_net"] += not p["same_net"]
        total["interface"] += interface
        if tag:
            total["marked"] += 1
            total["marked_at_interface"] += interface
            total["tsc"] += tag["tsc"]
            total["marked_same_net"] += p["same_net"]
    return dict(total)


def links(path, profile, marked):
    touched = defaultdict(set)
    wire = defaultdict(set)
    with closing(sqlite3.connect(trace.checked(path, 11, profile), uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        for a, b, z in db.execute("SELECT a,b,layer FROM joins WHERE a GLOB 'V*' OR b GLOB 'V*'"):
            for k, h in ((a, b), (b, a)):
                if k in marked:
                    touched[k].add(z)
                    if h.startswith("W"):
                        wire[k].add(z)
    require(touched.keys() == marked.keys() == wire.keys(), "dropped board objects")
    return touched, wire


def classify(verified, uniform, profile, drills, output):
    ref.checked_tables(verified)
    folder = verified / "tables"
    report = ledger.read(ref.HERE / "evidence/reference.json")
    _, raw = compare.drill_review(folder)
    require(raw == report["backdrill_charts"], "different backdrill tables")
    table = charts(raw, {label: int(z) + 1 for z, label in compare.rows(folder, "layers")})
    labels = dict(compare.rows(folder, "nets"))
    tsc = ref.expected()
    locations = {}
    marked = {}
    for k, n, x, y, a, b, d, _, _, word in assembly.holes(folder):
        if not word:
            continue
        key = bounds(a, b, word)
        require(
            key in table and (n, x, y) not in locations and "V" + k not in marked,
            "ambiguous marked location",
        )
        locations[n, x, y] = "V" + k
        entry = table[key]
        require(
            (d, entry["size_mil"]) == ((600, 12) if key[0] == 26 else (700, 13)), "different hole family"
        )
        marked["V" + k] = dict(
            direction=key, net=labels[n], tsc=labels[n] in tsc, span=[a, b], word=word
        )
    reconcile(table, (d["direction"] for d in marked.values()))
    seen = defaultdict(set)
    for r in compare.segments(folder):
        for x, y in (r[6:8], r[8:10]):
            v = locations.get((str(r[1]), x, y))
            if v:
                seen[v].add(r[3] + 1)
    require(seen.keys() == marked.keys(), "marked hole lacks an original endpoint")
    total = 0
    for flag, path in ((False, uniform), (True, profile)):
        tapped, wired = links(path, flag, marked)
        for k, d in marked.items():
            interval = guard(d["direction"], seen[k], wired[k], tapped[k])
            if not flag:
                total += len(interval)
                d.update(wire_layers=sorted(wired[k]), taps=sorted(tapped[k]))
            else:
                require(
                    d["taps"] == sorted(tapped[k]) and d["wire_layers"] == sorted(wired[k]),
                    "models differ at a marked hole",
                )
    high = Counter(item["net"] for item in marked.values() if item["tsc"])
    require(high == dict.fromkeys(tsc, 2), "missing or extra TSC signal holes")
    require(
        ref.digest(drills) == ledger.read(ref.HERE / "evidence/drills.json")["pairs_sha256"],
        "unverified projections",
    )
    cross = pairing(ledger.read(drills), marked)
    catalog = []
    for key, r in sorted(table.items()):
        amount = sum(1 for d in marked.values() if d["tsc"] and d["direction"] == key)
        catalog.append(dict(layers=key, quantity=r["quantity"], tsc=amount))
    # Difference from two sets of published limits to the same protected layer.
    # This is a consistency check, not the L26-L27 bond thickness.
    limits = {(s, m): r["max_depth_mil"] for (s, t, m), r in table.items()}
    differences = {m: round(v - limits[26, m], 3) for (s, m), v in limits.items() if s == 44}
    require(
        len(differences) == 8 and len(set(differences.values())) == 1,
        "inconsistent pairs of table limits",
    )
    output.mkdir()
    compare.save(output / "marks.json", marked)
    result = dict(
        model="S44-R11",
        source=trace.record(11)["source"],
        charts=catalog,
        tagged=len(marked),
        tsc=sum(high.values()),
        profile_and_uniform=True,
        raw_routes_matched=len(seen),
        starts=Counter(i["direction"][0] for i in marked.values()),
        compared_layers=total,
        projections=cross,
        difference_mil=differences,
        marks=ref.digest(output / "marks.json"),
        inferred=True,
        machining_approved=False,
        residual_stub_mm=None,
        release="BLOCKED",
    )
    compare.save(output / "backdrill.json", result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("verified", "uniform", "profile", "drills", "output"):
        p.add_argument(n, type=Path)
    print(classify(**vars(p.parse_args())))
