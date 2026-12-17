"""Full-board geometric proximity audit. No solder mask, clearance matrix or fabrication claims."""

from collections import Counter
import argparse
from pathlib import Path

from . import continuity, guided, reference as ref, refined
from .compare import save, segments
from .geometry import require

LIMIT = guided.RULES["bloat"]
BAND = 0.003


def band(mm):
    if abs(mm - LIMIT) < 0.0000005:
        return "limit"
    return "below" if mm < LIMIT else "margin"


def pieces(rows):
    """Index boundary fragments, keeping the joint segment and every interior ring."""
    import shapely as sh

    for key, shape in rows:
        if sh.get_num_coordinates(shape) <= 130:
            yield key, shape
            continue
        for ring in sh.get_rings(shape):
            pts = sh.get_coordinates(ring)
            for i in range(0, len(pts) - 1, 128):
                yield key, sh.LineString(pts[i : i + 129])


def sweep(rows, nets, radius):
    """Only for a mesh already checked for foreign overlaps (including enclosure)."""
    import numpy as np
    import shapely as sh

    keys, shapes = zip(*pieces(rows))
    shapes = np.asarray(shapes)
    owners = np.array([int(nets[k]) for k in keys])
    tree = sh.STRtree(shapes)
    result = {}
    for start in range(0, len(keys), 2000):
        x, y, u, v = sh.bounds(shapes[start : start + 2000]).T
        i, j = tree.query(sh.box(x - radius, y - radius, u + radius, v + radius))
        i += start
        take = (i < j) & (owners[i] != owners[j])
        i, j = i[take], j[take]
        distances = sh.distance(shapes[i], shapes[j])
        for k in np.nonzero(distances <= radius)[0]:
            pair = tuple(sorted((keys[i[k]], keys[j[k]])))
            value = float(distances[k])
            require(value > 0, "overlap encountered during clearance audit")
            result[pair] = min(result.get(pair, radius), value)
    return result


def widths(verified):
    counts = Counter()
    for r in segments(verified / "tables"):
        if r[5] * ref.UNIT < guided.RULES["min_wid"]:
            counts[str(round(r[5] * ref.UNIT, 6))] += 1
    return counts


def study(verified, guide, faces, output):
    model = refined.model(verified, guide, faces, True)
    mesh = continuity.read(verified, guide, model)
    mesh.solve()
    require(not mesh.conflicts and len(mesh.bridges) == 866607, "missing overlap preflight")
    nets = {k: v[0] for k, v in mesh.members.items()}
    fast = ref.expected()
    totals = Counter()
    families = Counter()
    signals = Counter()
    groups = []
    output.mkdir()
    with (output / "proximity.tsv").open("x") as out:
        for z, rows in sorted(mesh.faces.items()):
            distances = sweep(rows, nets, LIMIT + BAND)
            counts = Counter()
            for (a, b), mm in sorted(distances.items()):
                s = band(mm)
                counts[s] += 1
                if s == "below":
                    families[a[0] + b[0]] += 1
                signal = any(mesh.names[nets[k]] in fast for k in (a, b))
                if signal:
                    signals[s] += 1
                out.write(f"{z}\t{a}\t{b}\t{mm:.10f}\t{s}\t{int(signal)}\n")
            groups.append(
                dict(
                    layer=z,
                    summary=dict(counts),
                    min_mm=round(min(distances.values()), 9) if distances else None,
                )
            )
            totals.update(counts)
            print(z, len(rows), dict(counts), flush=True)
    result = dict(
        model=model.revision,
        layers=groups,
        band_mm=BAND,
        threshold_mm=LIMIT,
        per_pair_per_layer=dict(totals),
        any_TSC=dict(signals),
        below_by_family=dict(families),
        raw_thin_segments=widths(verified),
        pairs=ref.digest(output / "proximity.tsv"),
        release="BLOCKED",
    )
    save(output / "gaps.json", result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("verified", "guide", "faces", "output"):
        p.add_argument(name, type=Path)
    study(**vars(p.parse_args()))
