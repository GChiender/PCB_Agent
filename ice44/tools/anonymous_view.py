"""Make a self-contained private review page from the R12 return and anonymous index."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from .. import reference as ref, roundtrip
from ..geometry import require
from . import anonymous as anon, kicad_sections as ks

NAME = "S44-anonymous.html"
HERE = Path(__file__).resolve().parent
OPEN = '<script id="objects" type="application/json">'


def land(row, a, shape):
    info, faces = shape
    require(
        not dict(info)["hdia"]
        and len(faces) == 1
        and anon.point(a) == row["point"]
        and all(k not in a for k in ("rot", "xmirror", "smirror")),
        "different land location",
    )
    face = faces[0]
    require(
        set(face[0]) == {"copper", "top" if row["side"] == 1 else "bottom"} and row["side"] in (1, 44),
        "wrong pad side",
    )
    if face[1] == "ps_circ":
        return dict(dia=ks.circle(face))
    require(face[1] == "ps_poly" and len(face[2]) >= 6 and len(face[2]) % 2 == 0, "unknown pad")
    # All instance rotations and backside mirrors are already in the R12 prototype.
    return dict(polygon=[[y, x] for x, y in zip(face[2][::2], face[2][1::2])])


def ring(row, a, shape, skipped):
    header, faces = shape
    h = dict(header)
    via = row["via"]
    start, end = row["objects"][via["key"]]
    require(
        a["s44_id"] == via["key"]
        and anon.point(a) == via["xy"]
        and (h["htop"] + 1, 44 - h["hbottom"]) == (start, end)
        and start <= row["side"] <= end
        and h["hplated"] == 1
        and via["source_drill_nm"] == h["hdia"]
        and all(start <= z <= end and z != row["side"] for z in skipped),
        "wrong via",
    )
    w = ks.circle(faces[0])
    require(w > h["hdia"] > 0 and all(ks.circle(p) == w for p in faces), "unexpected via land")
    return dict(dia=w, omitted=sorted(skipped))


def geometry(master, raw):
    require(
        master.is_file()
        and not master.is_symlink()
        and anon.evidence("model12")["source"] == raw["source"] == ref.digest(master),
        "need the approved R12 LHT",
    )
    pins = raw["terminals"]
    answer = {k: {} for k in pins}
    pads = {r["pad"]: k for k, r in pins.items()}
    vias = {r["via"]["key"]: k for k, r in pins.items() if "via" in r}
    with master.open(encoding="ascii") as f:
        shapes = roundtrip.prototypes(f)
    with master.open(encoding="ascii") as f:
        for text in f:
            if text.startswith("ha:subc."):
                owner = text.split()[0].split(".")[1]
            elif "s44_pin=" in text:
                a = dict(roundtrip.ATTR.findall(text))
                k = pads.pop(a["s44_pin"], None)
                if k:
                    require(pins[k]["terminal"].split(".")[-1] == a["term"], "wrong pad key")
                    answer[k]["pad"] = land(pins[k], a, shapes[owner, a["proto"]])
            elif text.startswith("ha:padstack_ref.") and "s44_net=ANON_" in text:
                a = dict(roundtrip.ATTR.findall(text))
                k = vias.pop(a["s44_id"])
                require(k == a["s44_net"], "inconsistent via net")
                omitted = {int(n) + 1 for n in re.findall(r"li:(\d+) \{ on; noshape; \}", text)}
                answer[k]["ring"] = ring(pins[k], a, shapes["board", a["proto"]], omitted)
    require(
        not pads
        and not vias
        and len(answer) == 655
        and sum("dia" in g["pad"] for g in answer.values()) == 455
        and sum("ring" in g for g in answer.values()) == 356,
        "partial reader",
    )
    return answer


def document(raw, shapes):
    require(
        sha256(anon.serialize(raw)).hexdigest() == anon.evidence("anonymous")["sha256"]
        and set(raw["terminals"]) == set(shapes),
        "wrong anonymous data",
    )
    template = (HERE / "anonymous.html").read_text(encoding="utf-8")
    code = (HERE / "anonymous.js").read_text(encoding="utf-8")
    require(
        template.count(OPEN + "%%DATA%%") == 1 and template.count("%%CODE%%") == 1,
        "missing page template",
    )
    from ..cases import tree

    cases = tree.load()
    hints = {
        k: {f: cases[k][f] for f in ("wrong", "right", "cause", "repair", "test", "limit")}
        for k in ("C044", "C094", "C095", "C096")
    }
    data = (
        anon.serialize(dict(index=raw, shapes=shapes, cases=hints))
        .decode("utf-8")
        .replace("<", r"\u003c")
    )
    return template.replace("%%CODE%%", code).replace("%%DATA%%", data).encode("utf-8")


def report(page, raw, shapes):
    return dict(
        source=raw["source"],
        index=anon.evidence("anonymous")["sha256"],
        sha256=sha256(page).hexdigest(),
        bytes=len(page),
        shapes=sha256(anon.serialize(shapes)).hexdigest(),
        index_keys=len(anon.keys(raw)),
        pads=len(shapes),
        vias=sum("ring" in g for g in shapes.values()),
        polygons=len(raw["regions"]),
        release="BLOCKED",
        signoff=False,
    )


def write(raw, shapes, out):
    page = document(raw, shapes)
    with out.open("xb") as stream:
        stream.write(page)
    return report(page, raw, shapes)


def verify(path, raw):
    expected = anon.evidence("anonymous_view")
    require(
        path.is_file()
        and path.resolve() == path.absolute()
        and path.stat().st_size == expected["bytes"]
        and ref.digest(path) == expected["sha256"],
        "unregistered anonymous reader",
    )
    page = path.read_bytes()
    inner = page.decode("utf-8").split(OPEN, 1)[1].split("</script>", 1)[0]
    shapes = json.loads(inner)["shapes"]
    require(
        page == document(raw, shapes) and report(page, raw, shapes) == expected,
        "changed anonymous reader",
    )
    return expected


def measure(raw, shapes):
    """Check same-net areas on the component face, subtracting the actual bore from each ring."""
    from itertools import combinations
    from shapely.geometry import Point, LineString, Polygon
    from shapely.ops import unary_union

    contacts = []

    def circle(xy, dia):
        return Point(xy).buffer(dia / 2, quad_segs=96)

    for key, t in raw["terminals"].items():
        shape = shapes[key]
        p = shape["pad"]
        x, y = t["point"]
        pad = (
            circle((x, y), p["dia"])
            if "dia" in p
            else Polygon([(x + u, y + v) for u, v in p["polygon"]])
        )
        copper = {t["pad"]: pad}
        if "via" in t:
            v = t["via"]
            copper[v["key"]] = circle(v["xy"], shape["ring"]["dia"]).difference(
                circle(v["xy"], v["source_drill_nm"])
            )
        if t["segments"]:
            (w,) = {a["chain"] for a in t["segments"]}
            copper[w] = unary_union(
                [
                    LineString((a["a"], a["b"])).buffer(a["width_nm"] / 2, quad_segs=96)
                    for a in t["segments"]
                ]
            )
        require(
            set(copper) == set(t["objects"])
            and all(g.is_valid and not g.is_empty for g in copper.values()),
            "missing or invalid faces",
        )
        found = set()
        for a, b in combinations(sorted(copper), 2):
            area = copper[a].intersection(copper[b]).area / 1e12
            if area > 0:
                found.add((a, b, t["side"]))
                contacts.append((area, key, a, b, t["side"]))
        require(
            sorted(found) == sorted((min(a, b), max(a, b), z) for a, b, z in t["edges"]),
            "face overlap differs from contact graph",
        )
    errors = []
    for item in raw["regions"].values():
        form = Polygon(item["rings"][0], item["rings"][1:])
        require(form.is_valid and not form.is_empty, "bad isolated copper")
        errors.append(abs(form.area / 1e12 - item["copper_mm2"]))
    require(
        max(errors) < 1e-9 and len(contacts) == 464 and len(errors) == 845,
        "copper count or area mismatch",
    )
    area, key, a, b, z = min(contacts)
    return dict(
        edges=len(contacts),
        regions=len(errors),
        quadrant_segments=96,
        source=raw["source"],
        smallest=dict(overlap_mm2=round(area, 9), wire=key, objects=[a, b], layer=z),
        maximum_area_error_mm2=round(max(errors), 12),
        release="BLOCKED",
        signoff=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--master", type=Path, required=True)
    parser.add_argument("--check-copper", action="store_true")
    args = parser.parse_args()
    index = anon.reopen(args.index)
    shapes = geometry(args.master, index)
    if args.check_copper:
        require(
            measure(index, shapes) == anon.evidence("anonymous_contacts"), "different face measurements"
        )
    print(json.dumps(write(index, shapes, args.out), sort_keys=True, indent=2))
