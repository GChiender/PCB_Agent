"""A bounded counterfactual for the six marginal retained PCIe pairs.

Coordinates are exercise values in mm, in the original top view. All boundaries
between widths and both launch positions stay fixed. No impedance model.
"""

import argparse
from collections import Counter
from itertools import pairwise
from pathlib import Path

from . import ledger, lineage, layout, reference as ref, roundtrip, locate
from .compare import rows, save, segments
from .geometry import require


def evidence(key):
    return ledger.read(ref.HERE / "evidence" / f"{key}.json")


def move(x, y, *, compensate=True, locked=()):
    """Smooth lateral separation followed by length compensation on nearby bends."""
    import numpy as np
    import shapely as sh

    a, u = x
    line = sh.LineString(y[0])
    nearest = sh.line_interpolate_point(line, sh.line_locate_point(line, sh.points(a)))
    delta = a - sh.get_coordinates(nearest)
    d = np.linalg.norm(delta, axis=1)
    require(np.min(d) > 0, "initial crossing")
    t = np.clip((0.370 - d) / 0.105, 0, 1)
    g = t**2 * (3 - 2 * t)
    arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(a, axis=0), axis=1))]
    fixed = np.r_[True, u[:-1] != u[1:], True]
    if locked:
        fixed[sorted(locked)] = True
    t = np.min(abs(arc[:, None] - arc[fixed][None, :]), axis=1)
    g *= np.minimum(t / 0.120, 1)
    r = a + 0.00254 * g[:, None] * delta / d[:, None]
    if compensate:
        freedom = (1 - g) * np.minimum(t / 0.150, 1)
        # Restrict the spread of the length gradient along arclength.
        kernel = np.exp(-(((arc[:, None] - arc[None, :]) / 0.200) ** 2))
        tang = np.diff(a, axis=0)
        tang /= np.linalg.norm(tang, axis=1)[:, None]
        grad = np.vstack([np.zeros(2), tang[:-1] - tang[1:], np.zeros(2)])
        direction = freedom[:, None] * (kernel @ (grad * freedom[:, None]))
        scale = (direction * grad).sum()
        require(scale > 1e-8, "no usable compensation bends")
        target = sh.LineString(a).length
        for _ in range(5):
            r += direction * ((target - sh.LineString(r).length) / scale)
    return np.round(r, 6), u


def gap(left, right):
    """Exact on emitted line capsules. Grouping by width avoids pairwise sampling."""
    import numpy as np
    import shapely as sh

    def tracks(x):
        a, w = x
        pairs = np.stack([a[:-1], a[1:]], axis=1)
        return [(sh.MultiLineString(pairs[w == r].tolist()), float(r)) for r in sorted(set(w))]

    a, b = tracks(left), tracks(right)
    return min(p.distance(q) - u - v for p, u in a for q, v in b)


def delta(a, b, width):
    import numpy as np
    import shapely as sh

    require(a.shape == b.shape == (len(width) + 1, 2) and np.min(width) > 0, "point count or widths")
    fixed = np.r_[True, width[:-1] != width[1:], True]
    require(np.array_equal(a[fixed], b[fixed]), "shifted endpoint or width transition")
    d, e = np.diff(a, axis=0), np.diff(b, axis=0)
    old, new = sh.LineString(a), sh.LineString(b)
    lengths = np.linalg.norm(d, axis=1) * np.linalg.norm(e, axis=1)
    require(old.is_simple and new.is_simple and min(lengths) > 0, "self-intersection or collapse")
    cos = np.sum(d * e, axis=1) / lengths
    angle = float(np.degrees(np.arccos(np.clip(np.min(cos), -1, 1))))
    movement = float(np.max(np.linalg.norm(b - a, axis=1)))
    require(
        movement <= 0.002541 and angle < 1.25 and abs(new.length - old.length) < 0.000005,
        "unacceptable drift",
    )
    return dict(
        movement_mm=round(movement, 9),
        max_rotation_deg=round(angle, 6),
        before_mm=round(old.length, 9),
        after_mm=round(new.length, 9),
        change_mm=round(new.length - old.length, 9),
        fixed=int(fixed.sum()),
        vertices=len(a),
    )


def selected(verified, parents, proximity):
    from collections import defaultdict
    import numpy as np

    ref.checked_tables(verified)
    require(
        ref.digest(parents) == evidence("lineage7")["mapping"]
        and ref.digest(proximity) == evidence("gaps6")["pairs"],
        "expected current geometry",
    )
    pairs = []
    for r in proximity.read_text().splitlines():
        layer, a, b, _, flag, tsc = r.split()
        require(flag == "below" and tsc == "0", "wrong source pair")
        pairs.append((int(layer), a, b))
    keys = {x for z, a, b in pairs for x in (a, b)}
    require(len(keys) == 12 and len(pairs) == 6, "unexpected pair scope")
    folder = verified / "tables"
    names = dict(rows(folder, "nets"))
    source = lineage.split((r for r in segments(folder) if "W" + str(r[0]) in keys), names, set())
    ids = {}
    with parents.open() as f:
        for row in f:
            obj, raw, k, z, j, c, w, label = row.strip().split()
            if "W" + k in keys:
                ids[int(raw), int(j)] = int(obj)
    groups = defaultdict(list)
    for z, batch in source.items():
        for v in batch:
            groups["W" + str(v.chain)].append((ids.pop((v.source, v.index)), v))
    require(not ids and groups.keys() == keys, "missing original segment")

    def path(key, z):
        chain = groups[key]
        v = [record for obj, record in chain]
        require(
            all(r.layer == z and r.name == v[0].name for r in v)
            and all(p.b == q.a for p, q in pairwise(v)),
            "broken source path",
        )
        a = np.array([u.a[::-1] for u in v] + [v[-1].b[::-1]]) / 1e6
        return (a, np.array([r.width for r in v]) / 2e6)

    for z, a, b in pairs:
        yield z, a, b, path(a, z), path(b, z), groups[a], groups[b]


def study(verified, parents, proximity):
    import numpy as np
    import shapely as sh

    stats = []
    paths = {}
    updates = {}
    for z, a, b, left, right, first, second in selected(verified, parents, proximity):
        adjusted = [move(left, right), move(right, left)]
        control = [move(left, right, compensate=False), move(right, left, compensate=False)]
        names = [first[0][1].name, second[0][1].name]
        require(all("PCIE" in k for k in names) and {a[0], b[0]} == {"W"}, "unrecognized signals")
        before = gap(left, right)
        after = gap(*adjusted)
        require(
            0 < before < 0.0762 and after > 0.080 and gap(*control) > 0.080, "clearance not recovered"
        )
        result = []
        for i, (key, chain, prior) in enumerate([(a, first, left), (b, second, right)]):
            p, w = prior
            q, v = adjusted[i]
            require(np.array_equal(w, v), "width change")
            metric = delta(p, q, w)
            metric["no_compensation_mm"] = round(
                sh.LineString(control[i][0]).length - sh.LineString(p).length, 9
            )
            result.append(metric)
            paths[key] = dict(
                net=names[i], layer=z, points=q.tolist(), widths=(2 * w).tolist(), old_points=p.tolist()
            )
            for n, (oid, item) in enumerate(chain):
                if np.array_equal(p[n : n + 2], q[n : n + 2]):
                    continue
                require(oid not in updates, "reused ID")
                updates[oid] = dict(
                    wire=names[i],
                    layer=z,
                    width=item.width / 1e6,
                    before=p[n : n + 2].tolist(),
                    after=q[n : n + 2].tolist(),
                    parent=item.source,
                )
        stats.append(
            dict(
                layer=z,
                names=names,
                before_mm=round(before, 9),
                after_mm=round(after, 9),
                no_compensation_mm=round(gap(*control), 9),
                legs=result,
            )
        )
    return stats, dict(paths=paths, edits=updates)


def alter(line, change, z):
    a = dict(roundtrip.ATTR.findall(line))
    require(
        change["layer"] == z
        and a.get("s44_net") == change["wire"]
        and a["s44_source"] == "BRD"
        and roundtrip.nm(a["thickness"]) == round(change["width"] * 1e6),
        "wrong object",
    )
    for i, (old, new) in enumerate(zip(change["before"], change["after"], strict=True), 1):
        for k, x, y in zip(("y" + str(i), "x" + str(i)), old, new, strict=True):
            require(roundtrip.nm(a[k]) == round(x * 1e6), "different source endpoint")
            line = line.replace(k + "=" + a[k] + ";", k + "=" + layout.mm(y) + ";")
    return line.replace("s44_source=BRD", "s44_source=PCIE8")


def apply(stream, edits):
    title = False
    z = None
    pending = {int(k): v for k, v in edits.items()}
    require(pending and len(pending) == len(edits), "no edits or duplicate IDs")
    for row in stream:
        if row.startswith("ha:meta "):
            require(not title and "title={S44-R7 |" in row, "wrong title")
            row = row.replace("S44-R7 |", "S44-R8 |")
            title = True
        if m := locate.LAYER.match(row):
            z = int(m[1])
        if row.startswith("ha:line.") and (oid := int(roundtrip.START.match(row)[2])) in pending:
            row = alter(row, pending.pop(oid), z)
        yield row
    require(title and not pending, "missing parent object")


def draw(verified, parents, proximity, origin, output):
    model = evidence("model7")
    require(ref.digest(origin) == model["source"], "expected immutable R7")
    metrics, data = study(verified, parents, proximity)
    output.mkdir()
    path = output / "S44-R8.lht"
    with origin.open() as f, path.open("x") as dest:
        dest.writelines(apply(f, data["edits"]))
    save(output / "adjustment.json", data)
    updated = Counter(o["layer"] for o in data["edits"].values())
    record = dict(
        revision="S44-R8",
        parent=model["source"],
        source=ref.digest(path),
        changes=ref.digest(output / "adjustment.json"),
        edited=len(data["edits"]),
        layers=dict(updated),
        pairs=metrics,
        release="BLOCKED",
        timing_signoff=False,
    )
    model.pop("roundtrip")
    model.pop("verified_prototypes")
    model.update(predecessor=model["source"], source=record["source"], revision=record["revision"])
    for layer in model["layers"]:
        count = updated[layer["id"]]
        if count:
            layer["pcie_edits"] = count
            layer["retained_lines"] -= count
    save(output / "model.json", model)
    save(output / "pcie.json", record)
    return record


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("verified", "parents", "proximity", "origin", "output"):
        p.add_argument(key, type=Path)
    d = draw(**vars(p.parse_args()))
    print(d["source"], d["edited"])
