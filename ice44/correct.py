"""R6. Repair only the TSC pair implicated by the independent whole-board audit."""

import argparse
from itertools import groupby
import json
from pathlib import Path

from . import lands, ledger, planes, reference as ref, relief, reroute, review, trunk
from .compare import save
from .geometry import require


def drilled_pins(records, z):
    """Enclose obround lands conservatively. Vias have their own check."""
    result = {}
    for key, n, a, profile, x, y in records:
        if key.startswith("P") and a <= z < a + len(profile):
            row = profile[z - a]
            require(row[7] in (2, 12) and min(row[8:10]) > 0, "unhandled internal pad")
            result[key] = ((x, y), max(row[8:10]) * ref.UNIT / 2)
    return result


def gap(path, xy, r):
    import shapely as sh

    return min(float(sh.distance(sh.Point(*xy), sh.LineString(t))) - w / 2 - r for t, w in path)


def only(before, after, changed):
    require(
        before.keys() == after.keys() and {k for k in before if before[k] != after[k]} == changed,
        "unapproved reroute or no change",
    )


def worst(paths, pads):
    """Minimum from actual centre lines to the conservative terminal envelope."""
    import shapely as sh
    import numpy as np

    terminals = list(pads)
    tree = sh.STRtree([sh.Point(xy) for xy, r in pads.values()])
    radius = np.array([r for xy, r in pads.values()])
    groups = []
    for tag, path in paths.items():
        for w, run in groupby(path, key=lambda p: p[1]):
            groups.append((tag, float(w) / 2, sh.LineString(reroute.flatten(list(run)))))
    wires = np.asarray([line for tag, w, line in groups])
    width = np.asarray([w for tag, w, line in groups])
    # Once the incumbent is closer than 5 mm, no farther pad can beat it.
    i, j = tree.query(wires, predicate="dwithin", distance=5.0 + max(radius) + max(width))
    values = sh.distance(wires[i], tree.geometries[j]) - width[i] - radius[j]
    require(len(values) and min(values) < 5, "no nearby pad")
    idx = int(np.argmin(values))
    return dict(mm=round(float(values[idx]), 9), conductor=groups[i[idx]][0], pin=terminals[j[idx]])


def fix(verified, guide, screen, output):
    import shapely as sh

    ref.checked_tables(verified)
    require(ledger.guide_check(guide) != "R6", "start from R3F")
    prior = ledger.read(ref.HERE / "evidence/gaps5.json")
    require(ref.digest(screen / "proximity.tsv") == prior["pairs"], "stale audit")
    (hit,) = [
        line.split()
        for line in (screen / "proximity.tsv").read_text().splitlines()
        if line.endswith("\tbelow\t1")
    ]
    require(hit[:3] == ["5", "P1418288", "W1625731"], "review different object")
    z = 5
    folder = verified / "tables"
    table = ledger.read(verified / "tsc.json")
    mech = ledger.read(verified / "mechanical.json")
    paths = ledger.read(guide / "trunks.json")
    runs = ledger.read(guide / "runs.json")
    via, clk = reroute.obstacles(folder, mech)
    pads = drilled_pins(relief.padstacks(folder, lands.Catalog(folder)), z)
    require(len(pads) == 158, "incomplete terminal set")
    before = worst(paths, pads)
    require(
        (before["pin"], before["conductor"]) == ("P1418288", "TSC05_TD1N") and before["mm"] < 0.0762,
        "failure not reproduced",
    )
    key = before["conductor"][:-1]
    field = reroute.Field(
        via + list(pads.values()),
        clk[z],
        {k: reroute.flatten(v) for k, v in paths.items() if table[k]["layer"] == z},
    )
    regions = planes.copper(folder)
    field.copper = sh.STRtree([r["area"] for r in regions[z].values()])
    adj = planes.read(folder)
    field.planes = [adj[layer]["tree"] for layer in (z - 1, z + 1)]
    p, n = [trunk.ordered(table[key + pol]) for pol in "PN"]
    bias = [
        trunk.stretch(reroute.flatten(route)) - table[key + pol]["length_mm"]
        for pol, route in zip("PN", (p, n))
    ]
    replacement, run, fail = reroute.solve_one(key, p, n, field, bias)
    require(run is not None, "no safe pair fit")
    result = paths.copy()
    for pol, path in zip("PN", replacement):
        result[key + pol] = [([[round(x, 6) for x in pt] for pt in pts], w) for pts, w in path]
    after = worst(result, pads)
    target = round(gap(result[key + "N"], *pads[before["pin"]]), 9)
    require(after["mm"] >= 0.0762 and target >= 0.10, "new pin issue")
    output.mkdir()
    with (output / "trunks.json").open("x") as f:
        json.dump(result, f, separators=(",", ":"), allow_nan=False)
    save(output / "runs.json", dict(runs, **{key: run}))
    save(output / "rejects.json", dict(fail))
    only(paths, ledger.read(output / "trunks.json"), {key + "P", key + "N"})
    only(runs, ledger.read(output / "runs.json"), {key})
    audit = review.geometry(verified, output)
    save(output / "geometry.json", audit)
    ev = {
        f: ref.digest(output / f) for f in ("trunks.json", "runs.json", "rejects.json", "geometry.json")
    }
    report = dict(
        revision="R6",
        prior=prior["pairs"],
        before=before,
        after=after,
        target_mm=target,
        pair=key,
        plated_terminals=len(pads),
        unchanged_pairs=len(runs) - 1,
        lines=sum(len(t) - 1 for path in result.values() for t, w in path),
        geometry=audit,
        evidence=ev,
        release="BLOCKED",
    )
    save(output / "repair.json", report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("verified", "guide", "screen", "output"):
        p.add_argument(k, type=Path)
    print(fix(**vars(p.parse_args())))
