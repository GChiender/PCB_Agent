"""Share the R11 and R12 review labels and projection order between offline HTML and SQLite."""

from math import dist
from . import backdrill, ledger, reference as ref, sweep, widen
from .geometry import require


def summary(via_id, item, rows):
    key = tuple(item["direction"])
    require(backdrill.bounds(*item["span"], item["word"]) == key, "altered direction")
    layers = set(
        backdrill.guard(key, set(item["wire_layers"]), set(item["wire_layers"]), set(item["taps"]))
    )
    require(
        len({r[0] for r in rows}) == len(rows)
        and all(z in layers and name and name != via_id and 0 < d <= sweep.BAND for z, name, d in rows),
        "unknown copper proximity",
    )
    return dict(
        direction=list(key),
        span=item["span"],
        net=item["net"],
        diameter=round(sweep.diameter(item) * ref.UNIT, 6),
        closest=min(rows, key=lambda x: (x[2], x[0])) if rows else None,
    )


def verify_ray(record, probe, centre):
    z, part, gap = record["closest"]
    a, b = probe["endpoints"]
    radius = record["diameter"] / 2
    require(
        z == probe["layer"]
        and part == probe["other"]
        and abs(dist(centre, a) - radius) < 5e-8
        and abs(dist(a, b) - gap) < 5e-8
        and abs(dist(centre, b) - radius - gap) < 5e-8,
        "inconsistent radial endpoints",
    )
    return True


def study(revision, model=None):
    if revision == 11:
        return "sweep"
    require(revision == 12, "unexpected overlay")
    parent = widen.evidence("model11")
    child = widen.evidence("model12") if model is None else model
    record = widen.evidence("omissions")
    require(
        child["revision"] == "S44-R12"
        and child["predecessor"] == parent["source"] == record["predecessor"]
        and record["source"] == child["source"]
        and child["omitted_rings"] == record["omitted"] == 94360
        and widen.evidence("sweep-profile")["control"] == widen.evidence("sweep")["copper"],
        "unregistered layer-specific study",
    )
    return "sweep-profile"


def assign_notes(items, record, sha):
    from collections import Counter

    require(
        record["release"] == "BLOCKED"
        and record["marks"] == sha
        and record["measured_mm"] is None
        and record["machining_approved"] is False,
        "unverified drawing requirements",
    )
    table = {tuple(row["layers"]): row for row in record["entries"]}
    counts = Counter(tuple(v["direction"]) for v in items.values())
    require(
        len(table) == len(record["entries"])
        and counts == {k: v["quantity"] for k, v in table.items()}
        and table,
        "unmatched notes",
    )
    for key, v in table.items():
        a, t = v["nominal_mil"], v["tolerance_mil"]
        require(
            v["measured_mm"] is None
            and a > t > 0
            and v["window_mm"] == [round(x * 0.0254, 6) for x in (a - t, a + t)],
            "drawing units changed",
        )
    for record in items.values():
        record["requirement"] = table[tuple(record["direction"])]


def read(marks, folder, revision=11):
    proof = widen.evidence(study(revision))
    require(
        ref.digest(marks) == proof["input_marks"] == widen.evidence("backdrill")["marks"]
        and proof["source"] == widen.evidence("model11")["source"]
        and ref.digest(folder / "expanded.json") == proof["expanded"]
        and ref.digest(folder / "copper.json") == proof["copper"]
        and ref.digest(folder / "rays.json") == proof["rays"],
        "unknown recess or depth context",
    )
    marked = ledger.read(marks)
    copper = ledger.read(folder / "copper.json")
    require(copper.keys() <= marked.keys(), "extra marks")
    mapped = {k: summary(k, row, copper.get(k, [])) for k, row in marked.items()}
    rays = ledger.read(folder / "rays.json")
    require(rays.keys() == copper.keys(), "incomplete witness rays")
    for k, ray in rays.items():
        mapped[k]["ray"] = ray
    pairs = []
    for p in ledger.read(folder / "expanded.json"):
        if p["additional"]:
            a, b = sorted([p["a"], p["b"]], key=lambda v: v not in marked)
            require(a in marked and b not in marked and p["gap_xy_mm"] < 0, "misattributed projection")
            pairs.append([a, b, p["gap_xy_mm"]])
    require(
        len(mapped) == 4330
        and len(pairs) == 95
        and min(t["closest"][2] for t in mapped.values() if t["closest"]) == proof["min_mm"],
        "incomplete recess study",
    )
    assign_notes(mapped, widen.evidence("fabrication"), proof["input_marks"])
    return mapped, pairs


def attach(data, mapped, pairs):
    require(data["mode"] in ("R11", "R12"), "R11 or R12 only")
    locations = {
        row[0]: (row[1], hole) for row, hole in zip(data["drillInfo"], data["barrels"], strict=True)
    }
    for key, d in mapped.items():
        name, via = locations[key]
        if d["closest"]:
            verify_ray(d, d["ray"], via[:2])
        require(name == d["net"] and via[2:4] == d["span"] and via[4] < d["diameter"], "wrong hole")
    for a, b, gap in pairs:
        first, second = locations[a][1], locations[b][1]
        require(first[3] < second[2] and a in mapped and b not in mapped, "not separate")
        xy = dist(first[:2], second[:2])
        require(
            xy >= (first[4] + second[4]) / 2 - 1e-8
            and abs(xy - (mapped[a]["diameter"] + second[4]) / 2 - gap) < 1e-7
            and gap < 0,
            "inconsistent projection difference",
        )
    data.update(recess=mapped, expanded=pairs)
