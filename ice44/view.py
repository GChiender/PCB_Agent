"""Create offline inspection documents for R2 or a separately held post-review R3F."""

from collections import defaultdict
import argparse
import base64
import gzip
from itertools import groupby
import json
from math import atan2, pi, tau
from pathlib import Path

from . import assembly, layout, ledger, reference as ref, redraw
from .geometry import require
from .compare import rows, segments
from .trunk import ordered, stretch


def coord(x):
    return f"{x:.5f}".rstrip("0").rstrip(".") or "0"


def point(p):
    return " ".join(map(coord, p))


def polyline(items):
    return "M" + " ".join(map(point, items))


def scaled(i):
    return round(i * ref.UNIT, 6)


def region_path(chain):
    require(
        chain and all(a[8:10] == b[6:8] for a, b in zip(chain, chain[1:] + chain[:1])), "incomplete ring"
    )

    def pos(x, y):
        return point((scaled(x), scaled(y)))

    path = ["M" + pos(*chain[0][6:8])]
    for row in chain:
        a, b, c, d, t, x, y, r = row[6:]
        if not t:
            path.append("L" + pos(c, d))
            continue
        size = coord(scaled(r))
        arc = "A" + size + " " + size + " 0 "
        sweep = " 1 " if t < 0 else " 0 "
        if (a, b) == (c, d):
            path.extend([arc + "0" + sweep + pos(2 * x - a, 2 * y - b), arc + "0" + sweep + pos(c, d)])
        else:
            turn = (-t * (atan2(d - y, c - x) - atan2(b - y, a - x))) % tau
            path.append(arc + str(int(turn > pi)) + sweep + pos(c, d))
    return "".join(path) + "Z"


def public():
    ref.frozen()
    first = layout.attempt()
    original = {q["id"]: q for q in first["pairs"]}
    a = layout.revised(first)
    pairs = []
    barrels = []
    pads = []

    def xy(t):
        return t["y"], t["x"]

    def conductor(q, sign):
        t = q[sign]
        end0, end1 = map(xy, t["pads"])
        top, mid, other = [polyline([p[::-1] for p in s["points"]]) for s in t["segments"]]
        for p in t["pads"]:
            pads.append((*xy(p), 0.42, 0.42, 0, 2, 1))
        initial = original[q["id"]][sign]
        old = polyline([p[::-1] for p in initial["segments"][1]["points"]])
        return dict(
            old=old,
            source=initial["length_xy"],
            net=t["net"],
            a=q["asic_boundary"],
            b=q["connector"],
            at=end0,
            bt=end1,
            path=mid,
            top=top + other,
            length=round(t["length_xy"], 6),
            width=t["width"],
        )

    for q in a["pairs"]:
        pairs.append(
            dict(id=q["id"], z=q["layer"], dir=q["dir"], p=conductor(q, "P"), n=conductor(q, "N"))
        )
    for v in a["returns"] + [v for q in a["pairs"] for pol in "PN" for v in q[pol]["vias"]]:
        barrels.append((*xy(v), 1, 44, v["drill"], v["diameter"]))
    parts = {}
    for row in a["placements"]:
        x, y, b, c = row["rect"]
        parts[row["ref"]] = [
            (y + c) / 2,
            (x + b) / 2,
            1 if row["side"] == "top" else 44,
            row["role"],
            [y, x, c, b],
        ]
    holes = [[*xy(h), h["diameter"], h["id"]] for h in a["holes"]]
    layers = [dict(name=layer["name"], kind=layer["kind"]) for layer in a["layers"]]
    return dict(
        mode="R2",
        pairs=pairs,
        barrels=barrels,
        pads=pads,
        parts=parts,
        holes=holes,
        layers=layers,
        hash=ledger.read(ref.HERE / "evidence/native.json")["board_sha256"],
    )


def region_layers(folder, layers, names):
    bodies = {}
    for k, group in groupby(segments(folder, "regions"), key=lambda s: s[0]):
        chain = list(group)
        row = chain[0]
        name = names[str(row[1])]
        bodies[k] = [row[3], 0 if name == "SG" else 1, region_path(chain)]
    for key, group in groupby(segments(folder, "cutouts"), key=lambda s: s[0]):
        chain = list(group)
        parent = chain[0][2]
        bodies[parent].append(region_path(chain))
    for k, (idx, kind, *rings) in bodies.items():
        layer = layers[idx]
        layer.setdefault("cu", []).append([kind, "".join(rings)])
        layer["voids"] = layer.get("voids", 0) + len(rings) - 1
    require(
        sum(len(layer["cu"]) for layer in layers) == 7990
        and sum(layer["voids"] for layer in layers) == 94214,
        "lost visual contour",
    )


def background(folder, layers, names):
    control = defaultdict(list)
    high = ref.expected()
    for s in segments(folder):
        if names[str(s[1])] in high:
            continue
        from .trunk import section

        points, width = section(s, 0.001)
        control[s[3], scaled(s[5])].append(polyline(points))
    for (idx, width), paths in control.items():
        layers[idx].setdefault("wires", []).append([width, "".join(paths)])
    parts = {}
    pads = []
    boxes = defaultdict(list)
    for k, part, net, label, xy, side, ang, pad, err, name, origin, fp, rel in assembly.pins(folder):
        x, y = map(scaled, xy)
        surface = 44 if side else 1
        kind, w, h = pad[-3:]
        if name:
            parts[name] = [*map(scaled, origin), surface, fp]
            boxes[name].append((x, y))
        if not pad[2]:
            pads.append([x, y, scaled(w), scaled(h), ang * 0.001, kind, surface])
    for name, part in parts.items():
        px, py = zip(*boxes[name])
        part.append([min(px), min(py), max(px), max(py)])
    barrels = [
        (scaled(x), scaled(y), a, b, scaled(d), scaled(w))
        for k, n, x, y, a, b, d, w, *_ in assembly.holes(folder)
    ]
    return parts, pads, barrels


def study(verified, guide):
    ref.checked_tables(verified)
    which = ledger.guide_check(guide)
    folder = verified / "tables"
    names = dict(rows(folder, "nets"))
    layers = [dict(name=name) for k, name in rows(folder, "layers")]
    region_layers(folder, layers, names)
    parts, pads, barrels = background(folder, layers, names)
    holes = [
        (round(x, 6), round(y, 6), 2 * r, k)
        for k, (x, y, r) in ledger.read(verified / "mechanical.json")["ME_by_ref"].items()
    ]
    table = ledger.read(verified / "tsc.json")
    paths = ledger.read(guide / "trunks.json")
    runs = ledger.read(guide / "runs.json")
    returns = {t["launch"]: t for t in redraw.locate_returns(folder, table).values()}

    def conductor(name, mid):
        s = table[name]
        path = paths[name]
        old = ordered(s)

        def svg(path):
            return polyline([p for pts, w in path for p in pts[:-1]] + [path[-1][0][-1]])

        (a, x), (b, y) = redraw.ports(s)
        reduced = [item for item in path if item[1] < 0.13]
        full = [item for item in path if item[1] > 0.13]
        return dict(
            thin=svg(reduced),
            wide=svg(full),
            net=name,
            a=a,
            b=b,
            at=x,
            bt=y,
            fn=s["function"],
            pages=s["sheets"],
            harness=s["harness"],
            layer=s["layer"],
            length=round(sum(stretch(pts) for pts, w in path), 6),
            source=round(s["length_mm"], 6),
            new=round(stretch(path[mid][0]), 6),
            sg=sorted(round(returns[v[0]]["d"], 6) for v in s["vias"]),
            path=svg(path),
            old=svg(old),
            fit=polyline(path[mid][0]),
            width=0.14986,
        )

    pairs = []
    for key, run in sorted(runs.items()):
        p, n = [conductor(key + sign, i + 1) for sign, i in zip("PN", run["starts"])]
        pairs.append(dict(id=key, z=p["layer"], dir="TX" if "_TD" in key else "RX", p=p, n=n))
    require(len(pairs) == 1024 and len(barrels) == 55673 and len(pads) == 34134, "wrong visual scope")
    return dict(
        mode=which,
        pairs=pairs,
        barrels=barrels,
        pads=pads,
        parts=parts,
        holes=holes,
        layers=layers,
        hash=ref.digest(guide / ("S44-R3.lht" if which == "R3F" else "trunks.json")),
    )


def write(data, dest):
    base = ref.HERE / "reader"
    template = (base / "page.html").read_text()
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()
    packed = base64.b64encode(gzip.compress(payload, compresslevel=6, mtime=0)).decode()
    with dest.open("x", encoding="utf-8") as file:
        file.write(
            template.replace("@@CSS@@", (base / "view.css").read_text())
            .replace(
                "@@JS@@",
                (base / "webs.js").read_text()
                + "\n"
                + (base / "nets.js").read_text()
                + "\n"
                + (base / "power.js").read_text()
                + "\n"
                + (base / "density.js").read_text()
                + "\n"
                + (base / "distance.js").read_text()
                + "\n"
                + (base / "view.js").read_text(),
            )
            .replace("@@DATA@@", packed)
        )


def unpack(path):
    code = (
        path.read_text()
        .split('<script id="dataset" type="application/octet-stream">', 1)[1]
        .split("</script>", 1)[0]
    )
    return json.loads(gzip.decompress(base64.b64decode(code, validate=True)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--private", nargs=2, type=Path, metavar=("VERIFIED", "R3F"))
    args = p.parse_args()
    payload = study(*args.private) if args.private else public()
    require(payload["mode"] != "R6", "use ice44.atlas for R6")
    write(payload, args.output)
    require(unpack(args.output)["hash"] == payload["hash"], "incomplete offline atlas")
    print(args.output.name, payload["mode"], args.output.stat().st_size)
