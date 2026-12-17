"""Check opening identity and local area changes on each side of each R8 pair."""

import argparse
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

from . import continuity, guided, pcie, pcicheck, reference as ref, refined, relief
from .compare import rows, save
from .geometry import require


def compare(old, new, area):
    import numpy as np
    import shapely as sh

    shell = sh.Polygon(area.exterior)
    require(shell.covers(old) and shell.covers(new), "outside reference plane")
    holes = sh.polygons(sh.get_interior_ring(area, np.arange(len(area.interiors))))
    tree = sh.STRtree(holes)
    touched = [set(tree.query(p, predicate="intersects")) for p in (old, new)]
    require(touched[0] == touched[1], "different plane opening")
    return [
        (int(k), holes[k], old.intersection(holes[k]).area, new.intersection(holes[k]).area)
        for k in sorted(touched[0])
    ]


def run(verified, faces, board, out):
    import numpy as np
    import shapely as sh

    ref.checked_tables(verified)
    refined.verify_masks(faces, True)
    report, data = pcicheck.read(board)
    paths = data["paths"]
    names = dict(rows(verified / "tables", "nets"))
    blocked = defaultdict(set)
    observations = []
    projected = set()
    tests = []
    for z, key, n, area, step in relief.surfaces(faces):
        if z not in (4, 6, 8, 10, 12) or names[str(n)] != "SG" or area.area < 3:
            continue
        for k, r in paths.items():
            if abs(r["layer"] - z) != 1:
                continue

            def shape(kind):
                return continuity.paths(list(zip(pairwise(r[kind]), r["widths"], strict=True)))

            old, new = shape("old_points"), shape("points")
            entries = compare(old, new, area)
            require(
                (k, z) not in projected and len(entries) == 2, "ambiguous reference or mid-route hole"
            )
            projected.add((k, z))
            pts = np.array(r["old_points"])
            lines = sh.linestrings(np.stack([pts[:-1], pts[1:]], axis=1))
            for uid, h, a, b in entries:
                sel = np.nonzero(sh.distance(h, lines) < np.array(r["widths"]) / 2 + 0.003)[0]
                require(
                    len(sel) and (sel[0] == 0 or sel[-1] == len(lines) - 1), "not an endpoint opening"
                )
                blocked[k].update(np.r_[sel, sel + 1].tolist())
                observations.append(
                    dict(
                        wire=r["net"],
                        plane=key,
                        layer=z,
                        ring=uid,
                        first=int(sel[0]),
                        last=int(sel[-1]),
                        before_mm2=round(a, 10),
                        after_mm2=round(b, 10),
                        delta_mm2=round(b - a, 10),
                    )
                )
    require(len(projected) == 24 and len(observations) == 48, "missing adjacencies")
    by_name = {v["net"]: k for k, v in paths.items()}

    def x(k):
        p = paths[k]
        return np.array(p["old_points"]), np.array(p["widths"]) / 2

    for r in report["pairs"]:
        a, b = [by_name[name] for name in r["names"]]
        p, q = x(a), x(b)
        alternative = pcie.gap(pcie.move(p, q, locked=blocked[a]), pcie.move(q, p, locked=blocked[b]))
        tests.append(
            dict(wires=r["names"], locked_gap_mm=round(alternative, 9), candidate_mm=r["after_mm"])
        )
    out.mkdir()
    save(out / "openings.json", observations)
    result = dict(
        revision="S44-R8",
        source=report["source"],
        witness=ref.digest(out / "openings.json"),
        compared=len(observations),
        unchanged_identities=48,
        new_window_count=0,
        local_area_increased=sum(r["delta_mm2"] > 0 for r in observations),
        total_delta_mm2=round(sum(r["delta_mm2"] for r in observations), 10),
        max_increase_mm2=max(r["delta_mm2"] for r in observations),
        locked_below_rule=sum(r["locked_gap_mm"] < guided.RULES["bloat"] for r in tests),
        locked_control=tests,
        release="BLOCKED",
        electrical_signoff=False,
    )
    save(out / "launch.json", result)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("verified", "faces", "board", "out"):
        ap.add_argument(key, type=Path)
    print(run(**vars(ap.parse_args())))
