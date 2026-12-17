"""Separate inherited near-limit PCIe routes from the repaired differential pair."""

import argparse
from pathlib import Path

from . import ledger, reference as ref, trunk
from .compare import rows, segments, save
from .geometry import require

SAGITTA = (0.0005, 0.00005, 0.000005, 0.0000005)


def closest(left, right):
    import shapely as sh

    lines = [sh.LineString(t) for t, w in right]
    tree = sh.STRtree(lines)
    best = None
    for u, (pts, w) in enumerate(left):
        a = sh.LineString(pts)
        for idx in sorted(tree.query(a, predicate="dwithin", distance=1.0).tolist()):
            b = lines[idx]
            gap = a.distance(b) - (w + right[idx][1]) / 2
            if best is None or gap < best[0]:
                require(gap > 0, "intersecting PCIe pair")
                pt = sh.shortest_line(a, b).interpolate((w + gap) / 2)
                best = (gap, (pt.x, pt.y), u, idx)
    require(best is not None and best[0] < 0.5, "no relevant copper")
    return best


def difference(previous, current):
    expect = [r for r in previous if r[-1] == "0"]
    fix = [r for r in previous if r[-1] == "1"]
    require(
        len(fix) == 1 and tuple(fix[0][:3]) == ("5", "P1418288", "W1625731") and current == expect,
        "unresolved or new clearance issue",
    )
    return current


def compare(verified, before, after, output):
    ref.checked_tables(verified)

    def report(folder, rev):
        path = folder / "proximity.tsv"
        require(
            ref.digest(path) == ledger.read(ref.HERE / "evidence" / f"gaps{rev}.json")["pairs"],
            "unknown proximity result",
        )
        return [s.split() for s in path.read_text().splitlines()]

    remaining = difference(report(before, 5), report(after, 6))
    require(len(remaining) == 6, "unaccounted PCB exceptions")
    chains = {k: [] for r in remaining for k in r[1:3]}
    names = dict(rows(verified / "tables", "nets"))
    for line in segments(verified / "tables"):
        who = "W" + str(line[0])
        if who in chains:
            chains[who].append(line)
    cues = []
    summary = []
    for z, a, b, screen, _, _ in remaining:
        left, right = chains[a], chains[b]
        labels = [names[str(v[0][1])] for v in (left, right)]
        require(
            all("PCIE" in k for k in labels)
            and all(line[3] + 1 == int(z) and 0 < line[5] * ref.UNIT <= 0.254 for line in left + right),
            "unverified inherited pair",
        )
        series = []
        for tol in SAGITTA:
            gap, xy, u, v = closest(
                [trunk.section(s, tol) for s in left], [trunk.section(s, tol) for s in right]
            )
            series.append(round(gap, 9))
        cues.append(
            dict(
                layer=int(z),
                xy=[round(x, 6) for x in xy],
                label=labels[0],
                mate=labels[1],
                sample_mm=series[0],
                fine_mm=series[-1],
                kind="pci",
            )
        )
        summary.append(dict(layer=int(z), pair=labels, screen_mm=float(screen), sample_mm=series))
    output.mkdir()
    save(output / "positions.json", cues)
    data = dict(
        cases=summary,
        positions=ref.digest(output / "positions.json"),
        sagitta_limits_mm=SAGITTA,
        waivers=0,
        release="BLOCKED",
    )
    save(output / "convergence.json", data)
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("verified", "before", "after", "output"):
        p.add_argument(k, type=Path)
    print(compare(**vars(p.parse_args())))
