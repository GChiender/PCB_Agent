"""Promote a registered study view to R9 through R12, removing verified contours only."""

from collections import Counter, defaultdict
from . import atlas, balance, islands, ledger, locate, maplink, reference as ref, roundtrip, trace, widen
from .geometry import require


def known(attrs, row, z, revision):
    name, source = attrs["s44_net"], attrs["s44_source"]
    w = roundtrip.nm(attrs["thickness"])
    oid = int(roundtrip.START.match(row)[2])
    if source == "WIDTH9":
        return revision >= 9 and w == widen.NEW and z in widen.SCOPE and not name.startswith("TSC")
    if source == "BALANCE10":
        return (
            revision >= 10
            and oid in balance.IDS
            and w == widen.NEW
            and z == 28
            and name == balance.TARGET
        )
    if source == "FEED11":
        return revision in (11, 12) and z == 1 and row in set(islands.feeds())
    return False


def cover(before, after, revision):
    expected = set(before)
    if revision in (11, 12):
        expected.update(v[2] for v in islands.FEEDS.values())
    require(set(after) == expected, "wrong path owners")
    return True


def trim(group, owners, drop, ghosts=None):
    require(group["owners"] == [name for k, name in owners], "different region order")
    if not any(k in drop for k, name in owners):
        return 0
    filtered = []
    labels = []
    for (k, name), item in zip(owners, atlas.decode(group), strict=True):
        flag, shape = item
        if k in drop:
            expected = drop[k]
            if ghosts is not None:
                ghosts[k] = maplink.precise(shape.exterior.coords) + "Z"
            require(
                len(shape.exterior.coords) - 1 == expected["vertices"]
                and list(shape.bounds) == expected["bounds"]
                and not shape.interiors,
                "wrong fragment",
            )
        else:
            filtered.append(item)
            labels.append(name)
    group.update(atlas.pack(filtered), owners=labels)
    return len(owners) - len(labels)


def registration(stream):
    index = defaultdict(list)
    z = None
    for line in stream:
        if m := locate.LAYER.match(line):
            z = int(m[1])
        if line.startswith("ha:polygon."):
            attrs = dict(roundtrip.ATTR.findall(line[-320:]))
            index[z].append(("A" + attrs["s44_region"][1:], attrs["s44_net"]))
    return index


def compare_masks(entries, missing):
    actual = {k: tuple(values) for k, _, _, values in entries if values}
    require(
        actual == missing and len({item[0] for item in entries}) == len(entries), "wrong omitted rings"
    )
    return sum(len(v) for v in actual.values())


def promote(data, earlier, model, revision, points=None, profile=None):
    require(
        revision in (9, 10, 11, 12)
        and data["mode"] == "R8"
        and data["hash"] == widen.evidence("model8")["source"],
        "require registered R8",
    )
    dest = widen.evidence(f"model{revision}")
    path = model / (dest["revision"] + ".lht")
    require(ref.digest(path) == dest["source"] and dest["release"] == "BLOCKED", "wrong control board")
    with path.open() as f:
        areas, lines, stats = maplink.copper(f, experiment=True, revision=revision)
    count = Counter(BRD=165197, WIDTH9=6046, GUIDED=660076, areas=8131, E99=1, PCIE8=4732)
    if revision >= 10:
        count["WIDTH9"] -= 5
        count["BALANCE10"] = 5
    if revision in (11, 12):
        proof = widen.evidence("islands")
        markers = points or model / "points.json"
        if revision == 12:
            from . import masks

            record = widen.evidence("ringcheck")
            require(
                profile
                and points
                and record["source"] == dest["source"]
                and compare_masks(data["drillInfo"], masks.read_omissions(profile))
                == record["coverage"],
                "unknown R12 registration",
            )
            data["nativeMasks"] = dict(
                omitted=record["coverage"],
                excluded=record["excluded"],
                contacts=record["normal"]["contacts"],
            )
        require(
            ref.digest(markers) == proof["markers"]
            and ref.digest(earlier / "S44-R8.lht") == data["hash"],
            "wrong region model",
        )
        records = ledger.read(markers)
        with (earlier / "S44-R8.lht").open() as f:
            index = registration(f)
        drop = records["drop"]
        data["removedShapes"] = {}
        require(
            sum(trim(g, index[z], drop, data["removedShapes"]) for z, g in enumerate(data["layers"], 1))
            == len(drop)
            == 141,
            "missing islands",
        )
        count["areas"] -= 141
        count["FEED11"] = 2
        data["feeds"] = {
            label: dict(xy=list(pts[0]), end=list(pts[1]), wire=wire, width=islands.WIDTH)
            for label, key, wire, obj, pts in islands.FEEDS.values()
        }
        data["dryPoints"] = [
            dict(layer=v["layer"], xy=v["touch"][0], objects=k.split())
            for k, v in records["points"].items()
        ]
    require(stats == dict(count) and cover(data["conductors"], lines, revision), "wire registration")
    wires = defaultdict(lambda: defaultdict(list))
    for records in lines.values():
        for z, w, d in records:
            wires[z][w].append(d)
    for z, g in enumerate(data["layers"], 1):
        record = dest["layers"][z - 1]
        require(
            areas[z] == g["owners"]
            and (g["count"], g["voids"], g["points"])
            == (record["regions"], record["windows"], record["vertices"]),
            "layer coverage",
        )
        g["wires"] = [[w, "".join(paths)] for w, paths in wires[z].items()]
    data.update(
        mode=f"R{revision}",
        hash=dest["source"],
        conductors=lines,
        tapSummary=[
            trace.record(revision, p)["normal"]["contacts"]
            for p in (False, True)
            if trace.report_file(revision, p).is_file()
        ],
        control=widen.evidence("balance")["proof"],
    )
    data.pop("drc", None)
    data.pop("alerts", None)
