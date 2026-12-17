"""Pack R5 / R6 copper at native nanometre resolution, one independent stream per layer."""

import argparse
import base64
import gzip
from collections import Counter
from itertools import groupby
from pathlib import Path
import struct

from . import assembly, lands, ledger, reference as ref, refined, relief, view
from .compare import rows
from .geometry import require


def pack(items):
    import numpy as np
    import shapely as sh

    raw = bytearray()
    voids = points = count = 0
    for flag, shape in items:
        require(flag in (0, 1) and shape.geom_type == "Polygon", "bad region")
        lengths = sh.get_num_coordinates(sh.get_rings(shape)) - 1
        require(min(lengths) >= 3, "truncated ring")
        raw.extend(struct.pack("<ii", flag, len(lengths)))
        raw.extend(lengths.astype("<i4").tobytes())
        voids += len(lengths) - 1
        count += 1
        xy = sh.get_coordinates(shape)
        # Omit the duplicate closing vertices and delta-encode within the region.
        xy = np.delete(xy, np.cumsum(lengths + 1) - 1, axis=0)
        fixed = np.rint(xy * 1e6).astype("<i4")
        require(np.max(np.abs(xy - fixed / 1e6)) < 0.00000051, "coordinate overflow")
        fixed[1:] -= fixed[:-1].copy()
        raw.extend(fixed.tobytes())
        points += len(xy)
    data = base64.b64encode(gzip.compress(raw, compresslevel=5, mtime=0)).decode()
    return dict(count=count, points=points, voids=voids, stream=data)


def decode(group):
    import numpy as np
    import shapely as sh

    raw = np.frombuffer(gzip.decompress(base64.b64decode(group["stream"], validate=True)), dtype="<i4")
    i = points = voids = 0
    bodies = []
    while i < len(raw):
        flag, n = map(int, raw[i : i + 2])
        i += 2
        lengths = raw[i : i + n]
        require(
            flag in (0, 1) and n > 0 and len(lengths) == n and min(lengths) >= 3, "malformed outline"
        )
        i += n
        k = int(lengths.sum())
        coords = raw[i : i + k * 2].reshape(k, 2).cumsum(axis=0) / 1e6
        i += k * 2
        rings = np.split(coords, lengths.cumsum()[:-1])
        bodies.append((flag, sh.Polygon(rings[0], rings[1:])))
        voids += n - 1
        points += k
    require(
        (len(bodies), voids, points) == (group["count"], group["voids"], group["points"]),
        "lost a contour",
    )
    return bodies


def drill(x, y, w, h):
    require(h >= w > 0, "invalid obround")
    return [round(t, 6) for t in (x, y, w, h)]


def extra(pairs, positions, previous, folder):
    from .reroute import flatten

    require(ledger.guide_check(previous) == "R3F", "previous routes required")
    require(
        ref.digest(folder / "positions.json")
        == ledger.read(ref.HERE / "evidence/convergence.json")["positions"],
        "gap coordinates not verified",
    )
    data = ledger.read(folder / "positions.json")
    require(len(data) == 6, "incomplete PCIe review")
    repair = ledger.read(ref.HERE / "evidence/repair.json")
    tag = repair["before"]["conductor"]
    (selected,) = [p for p in pairs if p["id"] == tag[:-1]]
    old = view.polyline(flatten(ledger.read(previous / "trunks.json")[tag]))
    new = selected["n"]["path"]
    require(
        new != old and tag == selected["n"]["net"] and repair["target_mm"] > 0.1, "wrong pair revision"
    )
    return [
        dict(
            kind="repair",
            layer=selected["z"],
            xy=positions[repair["before"]["pin"]],
            label=tag,
            mate="ME99.3",
            before=repair["before"]["mm"],
            after=repair["target_mm"],
            prior=old,
            current=new,
        )
    ] + data


def overlay(verified, guide, faces, model, previous=None, distances=None):
    import shapely as sh

    ref.checked_tables(verified)
    regs = refined.verify_masks(faces, True)
    rev = 6 if ledger.guide_check(guide) == "R6" else 5
    require((rev == 6) == (previous is not None) == (distances is not None), "supply both R6 inputs")
    info = ledger.read(ref.HERE / "evidence" / f"model{rev}.json")
    require(ref.digest(model / f"S44-R{rev}.lht") == info["source"], "unverified model")
    obj = view.study(verified, guide)
    obj.update(mode=f"R{rev}", hash=info["source"], custom={}, plated=[], reviews=[])
    folder = verified / "tables"
    catalog = lands.Catalog(folder)
    names = dict(rows(folder, "nets"))
    totals = Counter()
    for z, layer in groupby(relief.surfaces(faces), key=lambda r: r[0]):
        records = [(int(names[str(n)] != "SG"), area) for _, k, n, area, step in layer]
        target = obj["layers"][z - 1]
        del target["cu"]
        block = pack(records)
        recovered = decode(block)
        require(
            all(
                a == b and sh.equals_exact(p, q, tolerance=0.00000072)
                for (a, p), (b, q) in zip(records, recovered, strict=True)
            ),
            "atlas changed geometry",
        )
        target.update(block)
        for field in ("count", "voids", "points"):
            totals[field] += block[field]
    require(totals == dict(count=8131, voids=240225, points=17325633), "R5 layer count")
    idx = 0
    labels = {}
    for k, part, n, label, centre, side, angle, profile, *_ in assembly.pins(folder):
        if profile[2]:
            if n != "0":
                group = catalog.groups[profile[0]]
                x, y = (round(v * ref.UNIT, 6) for v in centre)
                labels["P" + k] = label
                a, b = group[0][2:4] if profile[-3] == 12 else (profile[2], profile[2])
                pads = [
                    drill(x, y, g[8] * ref.UNIT, g[9] * ref.UNIT)
                    for g in (group[0], group[1], group[-1])
                ]
                obj["plated"].append(
                    [drill(x, y, a * ref.UNIT, b * ref.UNIT), pads[::-1] if side else pads]
                )
            continue
        if profile[-3] == 22:
            code = profile[0]
            tag = code + "_" + str(side) + "_" + str(angle)
            obj["custom"][tag] = view.polyline(catalog.copper(code, side, angle)) + "Z"
            obj["pads"][idx].append(tag)
        idx += 1
    require(idx == len(obj["pads"]) and len(obj["plated"]) == 158, "atlas pin count")
    positions = {k: (round(x, 6), round(y, 6)) for k, n, a, g, x, y in relief.padstacks(folder, catalog)}
    for change in regs["study_only"]["relief_changes"]:
        key = change["object"]
        obj["reviews"].append(dict(change, xy=positions[key], label=labels.get(key, key)))
    for change in regs["study_only"]["edge_changes"]:
        record = change["region"]
        label = (
            "ME103"
            if record in ("2382547", "2382552")
            else "ME104"
            if record in ("2382632", "2382638")
            else "SLOT"
        )
        xy = [8.45, 252.5] if label == "SLOT" else next(a[:2] for a in obj["holes"] if a[3] == label)
        obj["reviews"].append(dict(change, xy=xy, label=label))
    projections = relief.projections(verified, guide)
    require(refined.retained(projections), "new route over inferred aperture")
    high = {p["id"]: p for p in obj["pairs"]}
    for tag, z, k in projections["guided"]:
        name = tag[:-1]
        high[name].setdefault("check", []).append([tag, z, k, *positions[k]])
    require(
        sum("check" in p for p in obj["pairs"]) == 5 and len(obj["reviews"]) == 23, "review coverage"
    )
    if rev == 6:
        obj["margins"] = extra(obj["pairs"], positions, previous, distances)
    return obj


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("verified", "guide", "faces", "model", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--previous", type=Path)
    p.add_argument("--distances", type=Path)
    args = p.parse_args()
    data = overlay(args.verified, args.guide, args.faces, args.model, args.previous, args.distances)
    view.write(data, args.output)
    require(view.unpack(args.output)["hash"] == data["hash"], "offline data")
    print(data["mode"], args.output.stat().st_size, data["hash"])
