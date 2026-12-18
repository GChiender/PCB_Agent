"""Two complementary KiCad 9 inspection views of a single frozen R12 board.

Every via crossing the split has the SAME source key in both files. Drills,
layer numbers and end treatments are a projection. Zones are locked and unfilled.
Do not use either view for design-rule signoff, purchasing, assembly or CAM.
"""

import argparse
from functools import lru_cache
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ice44 import reference as ref, roundtrip, ledger
from ice44.geometry import require
from ice44.compare import save

MODEL = ledger.read(ref.HERE / "evidence/model12.json")
REPORT = "sections.json"
CROSS = "interface.tsv"


@dataclass(frozen=True)
class Section:
    low: int
    high: int

    @property
    def count(self):
        return self.high - self.low + 1

    @property
    def label(self):
        return f"L{self.low:02}-L{self.high:02}"

    @property
    def board(self):
        return "S44-R12-" + self.label + "-REVIEW.kicad_pcb"

    def includes(self, z):
        return self.low <= z <= self.high

    def copper(self, z):
        require(self.includes(z), "outside the section")
        if z == self.low:
            return "F.Cu"
        if z == self.high:
            return "B.Cu"
        return f"In{z - self.low}.Cu"

    def layer_id(self, z):
        require(self.includes(z), "outside the section")
        if z == self.low:
            return 0
        if z == self.high:
            return 2
        return 2 * (z - self.low + 1)

    def clip(self, start, stop):
        require(1 <= start < stop <= 44, "inverted or zero-depth drill")
        a, b = max(start, self.low), min(stop, self.high)
        if a > b:
            return None
        require(a < b, "single layer stub at seam")
        return a, b

    def via_profile(self, start, stop, drill, diameter, skip):
        require(0 < drill < diameter and all(start < z < stop for z in skip), "invalid annular profile")
        interval = self.clip(start, stop)
        if not interval:
            return {}
        lo, hi = interval
        return {z: drill if z in skip else diameter for z in range(lo, hi + 1)}


SECTIONS = (Section(1, 26), Section(27, 44))
COORD = re.compile(r"\{ (-?\d+(?:\.\d{1,6})?)mm; (-?\d+(?:\.\d{1,6})?)mm \}")
LOOP = "ta:contour { "


def nm(text):
    """Exact for the pinned writer's decimal mm with at most six fractional digits."""
    return round(float(text) * 1000000)


def mm(x):
    a, b = divmod(abs(x), 1000000)
    return ("-" if x < 0 else "") + (f"{a}.{b:06}".rstrip("0").rstrip(".") if b else str(a))


def contours(body):
    require(body.startswith(LOOP), "empty or malformed polygon")
    for part in body[len(LOOP) :].split(" " + LOOP):
        require(part.endswith(" }"), "truncated contour")
        points = []
        end = 0
        for m in COORD.finditer(part):
            require(m.start() == end, "vertex format or precision changed")
            points.append((nm(m[1]), nm(m[2])))
            end = m.end() + 1
        require(len(points) >= 3 and end == len(part) - 1, "lost vertices")
        yield points


def convert(master, dest):
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    require(ref.digest(master) == MODEL["source"], "requires the registered S44-R12 master")
    return write_sections(master, dest)


KINDS = ("via", "pin", "part", "edge", "track", "zone", "ref", "value", "warning")


def identifier(kind, index):
    require(0 <= index < 16**12, "object number overflow")
    return f"54400012-2600-4400-a{KINDS.index(kind):03x}-{index:012x}"


def uid(kind, index):
    return '(uuid "' + identifier(kind, index) + '")'


@lru_cache(maxsize=128)
def anchor(points):
    """Keep the pad anchor inside its copper even for the eight asymmetric notch profiles."""
    goal = 1100

    def room(q):
        x, y = q
        inside = False
        for (u, v), (a, b) in zip(points, points[1:] + points[:1]):
            if (v > y) != (b > y) and x < u + (a - u) * (y - v) / (b - v):
                inside = not inside
            dx, dy = a - u, b - v
            require(dx or dy, "repeated polygon corner")
            d = min(1, max(0, ((x - u) * dx + (y - v) * dy) / (dx * dx + dy * dy)))
            if (x - u - dx * d) ** 2 + (y - v - dy * d) ** 2 < goal**2:
                return False
        return inside

    if room((0, 0)):
        return 0, 0
    candidates = []
    for vertical in (False, True):
        path = tuple((y, x) if vertical else (x, y) for x, y in points)
        levels = sorted({y for x, y in path})
        for y in [0] + [(a + b) // 2 for a, b in zip(levels, levels[1:]) if b - a > goal * 2]:
            ends = sorted(
                x + (u - x) * (y - z) / (v - z)
                for (x, z), (u, v) in zip(path, path[1:] + path[:1])
                if (z > y) != (v > y)
            )
            require(len(ends) % 2 == 0, "open pin polygon")
            for a, b in zip(ends[::2], ends[1::2]):
                if b - a <= 2 * goal:
                    continue
                x = (
                    round(min(max(0, a + goal * 2), b - goal * 2))
                    if b - a > 4 * goal
                    else round((a + b) / 2)
                )
                for x in (x, round((a + b) / 2)):
                    q = (y, x) if vertical else (x, y)
                    if room(q):
                        candidates.append((x * x + y * y, q))
    require(candidates, "no interior anchor for custom pad")
    return min(candidates)[1]


class Witness:
    """Identifiers survive object reordering on load. Hash geometry as signed integer nanometres."""

    def __init__(self):
        self.rows = {}
        self.counts = Counter()

    def add(self, kind, i, *values):
        bucket = self.rows.setdefault(kind, {})
        require(i not in bucket, "duplicate " + kind)
        bucket[i] = hashlib.sha256(repr((kind, i, values)).encode("ascii")).digest()
        self.counts[kind] += 1

    def zones(self, i, z, net, name, loops):
        h = hashlib.sha256()
        n = 0
        for pts in loops:
            n += 1
            self.counts["vertices"] += len(pts)
            h.update(repr(pts).encode("ascii"))
        require(n > 0, "empty zone")
        self.counts["windows"] += n - 1
        self.add("zone", i, z, net, name, h.hexdigest())

    def export(self):
        digest = {}
        for kind, values in self.rows.items():
            h = hashlib.sha256()
            for i in sorted(values):
                h.update(values[i])
            digest[kind] = h.hexdigest()
        return {"objects": dict(self.counts), "fingerprints": digest}


def read_registry(master):
    with master.open(encoding="ascii") as f:
        shapes = roundtrip.prototypes(f)
    require(len(shapes) == MODEL["verified_prototypes"]["prototypes"], "wrong prototype inventory")
    names = set()
    contacts = {}
    with master.open(encoding="ascii") as f:
        for row in f:
            if "s44_net=" in row:
                names.add(row.rsplit("s44_net=", 1)[1].split(";", 1)[0])
            if "li:conn {" in row:
                name = row.split()[0][3:]
                names.add(name)
                for pin in row.split("li:conn { ", 1)[1].split("; }", 1)[0].split("; "):
                    require(pin not in contacts, "ambiguous terminal")
                    contacts[pin] = name
    require(
        len(names) == 5850
        and len(contacts) == 34292
        and all(re.fullmatch(r"[A-Za-z0-9_-]+", n) for n in names),
        "unsupported pin or network",
    )
    return shapes, {"": 0, **{name: n for n, name in enumerate(sorted(names), 1)}}, contacts


def circle(body):
    _, kind, props = body
    values = dict(props)
    require(kind == "ps_circ" and values["x"] == values["y"] == 0, "unexpected circular land")
    return values["dia"]


def slot(body):
    _, kind, props = body
    d = dict(props)
    require(
        kind == "ps_line"
        and d["square"] == 0
        and d["x1"] == -d["x2"]
        and d["y1"] == -d["y2"]
        and not d["x1"] * d["y1"],
        "malformed slot",
    )
    return tuple(d["thickness"] + abs(d[k + "1"] - d[k + "2"]) for k in "xy")


def length(attr, k):
    v = attr[k]
    require(v.endswith("mm"), "units")
    return nm(v[:-2])


def xy(p):
    return " ".join(map(mm, p))


def pad(header, faces, s):
    """Return KiCad attributes, shape geometry, origin shift and optional polygon."""
    d = dict(header)
    hole = d["hdia"]
    if len(faces) == 4:
        land = slot(faces[0])
        require(
            all(slot(r) == land for r in faces[1:3]) and faces[-1][0] == ("mech",),
            "different slot geometry",
        )
        return "thru_hole", "oval", (land,) * 3, slot(faces[3]), (0, 0), []
    if hole:
        drill = (hole, hole)
        if d["hplated"]:
            widths = {next(k for k in face[0] if k != "copper"): circle(face) for face in faces}
            terms = (
                widths["top" if s.low == 1 else "intern"],
                widths["intern"],
                widths["bottom" if s.high == 44 else "intern"],
            )
            return "thru_hole", "circle", tuple((w, w) for w in terms), drill, (0, 0), []
        require(not faces, "nonplated pin has copper")
        return "np_thru_hole", "circle", (drill,) * 3, drill, (0, 0), []
    (body,) = faces
    if body[1] == "ps_circ":
        w = circle(body)
        return "smd", "circle", ((w, w),), (0, 0), (0, 0), []
    require(body[1] == "ps_poly", "unknown surface mount land")
    a = body[2]
    coords = tuple(zip(a[::2], a[1::2]))
    xx, yy = zip(*coords)
    if (
        len(coords) == 4
        and len(set(xx)) == len(set(yy)) == 2
        and min(xx) == -max(xx)
        and min(yy) == -max(yy)
    ):
        return "smd", "rect", ((max(xx) * 2, max(yy) * 2),), (0, 0), (0, 0), []
    move = anchor(coords)
    return (
        "smd",
        "custom",
        ((2000, 2000),),
        (0, 0),
        move,
        [(u - move[0], v - move[1]) for u, v in coords],
    )


def points(pts):
    return " ".join("(xy " + xy(p) + ")" for p in pts)


def cycle(vertices):
    """KiCad starts custom pad outlines at a different corner. Keep every vertex."""
    if not vertices:
        return []

    def first(seq):
        n = seq.index(min(seq))
        return seq[n:] + seq[:n]

    return min(first(vertices), first(vertices[::-1]))


class Plot:
    def __init__(self, stream, s, names, contacts, shape, cross, shift):
        self.s = s
        self.stream = stream
        self.layer = {z: s.copper(z) for z in range(s.low, s.high + 1)}
        self.nets = names
        self.contacts = contacts
        self.shape = shape
        self.cross = cross
        self.shift = shift
        self.w = Witness()
        self.per_layer = Counter()
        self.totals = Counter()
        self.begin()

    def line(self, row):
        self.stream.write(row + "\n")

    def begin(self):
        line = self.line
        line('(kicad_pcb (version 20241229) (generator "PCB_Agent_S44")')
        line('(general (thickness 1.6)) (paper "A2" portrait)')
        line(
            f'(title_block (title "S44 R12 / {self.s.label} / INSPECTION ONLY") '
            '(rev "R12") (comment 1 "PART OF ONE 44-LAYER STUDY. NO CAM OR REFILL.") '
            '(comment 2 "Thickness is a placeholder. No dielectric stack or solder masks."))'
        )
        line("(layers")
        for z in self.layer:
            label = MODEL["layers"][z - 1]["name"]
            require(re.fullmatch(r"Cu[0-9]{2}_\w+", label), "layer name")
            line(f'({self.s.layer_id(z)} "{self.layer[z]}" signal "{label}")')
        line(
            '(1 "F.Mask" user) (3 "B.Mask" user) (5 "F.SilkS" user) (7 "B.SilkS" user)'
            '(19 "Cmts.User" user "User.Comments") (25 "Edge.Cuts" user)'
            '(33 "B.Fab" user) (35 "F.Fab" user))'
        )
        for net, n in self.nets.items():
            line(f'(net {n} "{net}")')
        for i, msg in enumerate(
            [
                f"S44 R12   /   {self.s.label} of 44   /   INSPECTION ONLY",
                "Do not fabricate, refill zones or assemble from this partial view.",
                "Layer mapping and seam keys are in interface.tsv. See the R12 master.",
            ]
        ):
            line(
                f'(gr_text "{msg}" (at 0 {(-17 + i * 5)}) (layer "Cmts.User") {uid("warning", i)} '
                "(effects (font (size 1.85 1.85) (thickness 0.3)) (justify left bottom)))"
            )

    def footprint(self, part):
        owner, refdes, code, component, ox, oy, side, pins = part
        chosen = []
        for attr in pins:
            info = self.shape[(owner, attr["proto"])]
            header, faces = info
            if not dict(header)["hdia"] and len(faces) == 1:
                z = 1 if "top" in faces[0][0] else 44
                if not self.s.includes(z):
                    continue
                require(z in (1, 44) and (z == 44) == bool(side), "unexpected mount face")
            chosen.append((attr, info))
        if not chosen:
            return
        a = "F.Cu" if side == 0 else "B.Cu"
        layer = a[0] + ".Fab"
        self.line(f'(footprint "S44:{code}" (layer "{a}") {uid("part", component)} (at {xy((ox, oy))})')
        for k, v, tag in [("Reference", refdes, "ref"), ("Value", code, "value")]:
            self.line(
                f'(property "{k}" "{v}" (at 0 0) (layer "{layer}") (hide yes) {uid(tag, component)} '
                "(effects (font (size 0.4 0.4) (thickness 0.06))))"
            )
        self.line("(attr board_only exclude_from_pos_files exclude_from_bom)")
        self.w.add("part", component, refdes, code, ox, oy, side)
        for attr, (header, faces) in chosen:
            key = attr["s44_pin"]
            index = int(key[1:])
            number = attr.get("term", "")
            net = self.contacts[refdes + "-" + number] if number else ""
            kind, shape, sizes, drill, move, pts = pad(header, faces, self.s)
            pos = length(attr, "x"), length(attr, "y")
            x, y = pos[0] + move[0], pos[1] + move[1]
            if move != (0, 0):
                self.shift.write(f"{key}\t{refdes}\t{number}\t{pos[0]}\t{pos[1]}\t{x}\t{y}\n")
                self.totals["shifted"] += 1
            layers = a if kind == "smd" else "*.Cu"
            if kind != "smd":
                self.totals["seam_pins"] += 1
                if self.s.low == 1:
                    self.cross.write(
                        f"pin\t{key}\t{identifier('pin', index)}\t{refdes}.{number}\t{net}\t{x}\t{y}\t1\t44\t{drill[0]}\t{drill[1]}\t\n"
                    )
            self.line(
                f'(pad "{number}" {kind} {shape} (at {xy((x - ox, y - oy))}) (size {xy(sizes[0])})'
            )
            if kind != "smd":
                self.line(f"(drill oval {xy(drill)})" if shape == "oval" else f"(drill {mm(drill[0])})")
            self.line(f'(layers "{layers}") {uid("pin", index)}')
            if net:
                self.line(f'(net {self.nets[net]} "{net}")')
            if len(set(sizes)) > 1:
                self.line("(padstack (mode front_inner_back)")
                for layer, d in zip(("Inner", "B.Cu"), sizes[1:]):
                    self.line(f'(layer "{layer}" (shape circle) (size {xy(d)}) (zone_connect -1))')
                self.line(")")
            if shape == "custom":
                self.line("(options (clearance outline) (anchor circle))")
                self.line(f"(primitives (gr_poly (pts {points(pts)}) (width 0) (fill yes)))")
            self.line(")")
            self.w.add(
                "pin", index, refdes, number, net, kind, shape, layers, (x, y), sizes, drill, cycle(pts)
            )
        self.line(")")

    def via(self, attr, skipped):
        header, faces = self.shape[("board", attr["proto"])]
        info = dict(header)
        start, stop = 1 + info["htop"], 44 - info["hbottom"]
        extent = self.s.clip(start, stop)
        if not extent:
            return
        lo, hi = extent
        w = circle(faces[0])
        require(all(circle(face) == w for face in faces) and info["hplated"], "via profile")
        drill = info["hdia"]
        profile = self.s.via_profile(start, stop, drill, w, skipped)
        key = attr["s44_id"]
        index = int(key[1:])
        x, y = length(attr, "x"), length(attr, "y")
        net = attr["s44_net"]
        if start <= 26 < stop:
            self.totals["seam_vias"] += 1
            if self.s.low == 1:
                self.cross.write(
                    f"via\t{key}\t{identifier('via', index)}\t\t{net}\t{x}\t{y}\t{start}\t{stop}\t{drill}\t{drill}\t"
                    + ",".join(map(str, sorted(skipped)))
                    + "\n"
                )
        blind = " blind" if len(profile) != self.s.count else ""
        self.line(
            f"(via{blind} (at {xy((x, y))}) (size {mm(profile.get(self.s.low, w))}) (drill {mm(drill)}) "
            f'(layers "{self.layer[lo]}" "{self.layer[hi]}") (net {self.nets[net]}) {uid("via", index)}'
        )
        if drill in profile.values():
            self.totals["omitted"] += sum(d == drill for d in profile.values())
            self.line("(padstack (mode custom)")
            for z, layer in self.layer.items():
                if z != self.s.low:
                    self.line(f'(layer "{layer}" (size {mm(profile.get(z, w))}))')
            self.line(")")
        self.line(")")
        self.w.add("via", index, net, x, y, lo, hi, drill, tuple(profile.values()))

    def segment(self, idx, z, attr):
        a, b = (length(attr, "x1"), length(attr, "y1")), (length(attr, "x2"), length(attr, "y2"))
        t = length(attr, "thickness")
        if not z:
            require(attr["s44"] == "profile", "outline")
            self.line(
                f"(gr_line (start {xy(a)}) (end {xy(b)}) (stroke (width {mm(t)}) (type solid)) "
                f'(layer "Edge.Cuts") {uid("edge", idx)})'
            )
            self.w.add("edge", idx, a, b, t)
            return
        net = attr["s44_net"]
        self.line(
            f'(segment (start {xy(a)}) (end {xy(b)}) (width {mm(t)}) (layer "{self.layer[z]}") '
            f"(net {self.nets[net]}) {uid('track', idx)})"
        )
        self.w.add("track", idx, z, net, a, b, t)
        self.per_layer[z] += 1

    def region(self, idx, z, row):
        raw, extra = row.split(" } ha:flags { } ha:attributes { ")
        attrs = dict(roundtrip.ATTR.findall(extra))
        name, net = attrs["s44_region"], attrs["s44_net"]
        body = raw.split("li:geometry { ", 1)[1]
        self.line(
            f'(zone (net {self.nets[net]}) (net_name "{net}") (layer "{self.layer[z]}") '
            f'(locked yes) {uid("zone", idx)} (name "{name}") (hatch edge 0.5)'
        )
        self.line(
            "(connect_pads yes (clearance 0)) (min_thickness 0.001) (filled_areas_thickness no) "
            "(fill (thermal_gap 0.25) (thermal_bridge_width 0.25) (island_removal_mode 1))"
        )

        def emit():
            for pts in contours(body):
                self.line("(polygon (pts")
                for offset in range(0, len(pts), 120):
                    self.line(points(pts[offset : offset + 120]))
                self.line("))")
                yield pts

        self.w.zones(idx, z, net, name, emit())
        self.line(")")

    def finish(self):
        self.line(")")
        return dict(
            self.w.export(),
            layers=[MODEL["layers"][z - 1]["name"] for z in self.layer],
            line_count=[self.per_layer[z] for z in self.layer],
            **self.totals,
        )


def describe(rows):
    owner = rows[0].split()[0].split(".")[1]
    label, fp, key = re.search(
        r"refdes=(\w+); .*footprint=([\w.-]+); s44_part=C(\d+);", rows[1]
    ).groups()
    (center,) = [v for v in rows if "subc-role=origin" in v]
    x, y = re.search(r"x1=(-?[\d.]+)mm; y1=(-?[\d.]+)mm;", center).groups()
    (direction,) = [v for v in rows if "misc=1; virtual=1;" in v]
    require(("top=1" in direction) != ("bottom=1" in direction), "mount face")
    pins = [dict(roundtrip.ATTR.findall(r)) for r in rows if "s44_pin=" in r]
    return owner, label, fp, int(key), nm(x), nm(y), int("bottom=1" in direction), pins


def populate(master, plots):
    stack = []
    rows = None
    z = None
    with master.open(encoding="ascii") as f:
        for row in f:
            if row.startswith("ha:subc."):
                rows = [row]
                continue
            if rows is not None:
                rows.append(row)
                if row.startswith(" uid="):
                    part = describe(rows)
                    for plot in plots:
                        plot.footprint(part)
                    rows = None
                continue
            if row.startswith("ha:padstack_ref."):
                attrs = dict(roundtrip.ATTR.findall(row))
                skip = {int(n) + 1 for n in re.findall(r"li:(\d+) \{ on; noshape; \}", row)}
                for plot in plots:
                    plot.via(attrs, skip)
            elif row.startswith("ha:Cu"):
                name = row.split()[0][3:]
                z = int(name[2:4])
                stack.append(name)
                (current,) = [p for p in plots if p.s.includes(z)]
                print("Layer", z, flush=True)
            elif row.startswith("ha:Outline "):
                z = 0
            elif row.startswith("ha:line."):
                idx = int(roundtrip.START.match(row)[2])
                attrs = dict(roundtrip.ATTR.findall(row))
                for plot in (current,) if z else plots:
                    plot.segment(idx, z, attrs)
            elif row.startswith("ha:polygon."):
                require(z, "unexpected polygon outside copper")
                current.region(int(roundtrip.START.match(row)[2]), z, row)
            elif row.startswith("ha:layer_stack "):
                break
    require(stack == [r["name"] for r in MODEL["layers"]], "different layer stack")


def validate(result):
    require(
        result["source"] == MODEL["source"] and not result["signoff"] and result["release"] == "BLOCKED",
        "revision or disposition",
    )
    require(result.get("zones") == "UNFILLED_LOCKED", "unexpected pour state")
    counts = Counter()
    layers = []
    tracks = []
    for s in SECTIONS:
        r = result["sections"][s.label]
        require((r["seam_vias"], r["seam_pins"]) == (8488, 247), "wrong split population")
        require(r["objects"]["edge"] == 294, "mechanical outline")
        counts.update(r["objects"])
        layers += r["layers"]
        tracks += r["line_count"]
    require(layers == [x["name"] for x in MODEL["layers"]], "layer projection")
    require(sum(tracks) == counts["track"] == 836054 and len(tracks) == 44, "routes missing")
    require(
        sum(r.get("omitted", 0) for r in result["sections"].values()) == 94360,
        "lost layer-specific rings",
    )
    for key, expected in {
        "zone": 7990,
        "vertices": 17320908,
        "windows": 240225,
        "via": 55673 + 8488,
        "pin": 34381 + 247,
    }.items():
        require(counts[key] == expected, "wrong " + key + " count")


def write_sections(master, dest):
    shapes, names, contacts = read_registry(master)
    dest.mkdir()

    def stream(name):
        return (dest / name).open("x", encoding="ascii", newline="\n")

    with (
        stream(CROSS) as seam,
        stream("anchors.tsv") as moves,
        stream(SECTIONS[0].board) as a,
        stream(SECTIONS[1].board) as b,
    ):
        seam.write(
            "kind\tkey\tuuid\tterminal\tnet\tx_nm\ty_nm\tstart\tstop\tdrill_x_nm\tdrill_y_nm\tomitted_layers\n"
        )
        moves.write("key\tref\tpin\tx_nm\ty_nm\tanchor_x_nm\tanchor_y_nm\n")
        plots = [Plot(f, s, names, contacts, shapes, seam, moves) for s, f in zip(SECTIONS, [a, b])]
        populate(master, plots)
        result = dict(
            source=ref.digest(master),
            signoff=False,
            release="BLOCKED",
            zones="UNFILLED_LOCKED",
            sections={p.s.label: p.finish() for p in plots},
        )
    validate(result)
    result["sha256"] = {p.name: ref.digest(p) for p in sorted(dest.iterdir())}
    save(dest / REPORT, result)
    return result


def verify(folder):
    result = ledger.read(folder / REPORT)
    validate(result)
    require(
        set(result["sha256"]) == {s.board for s in SECTIONS} | {CROSS, "anchors.tsv"},
        "missing section files",
    )
    for key, h in result["sha256"].items():
        require(ref.digest(folder / key) == h, "changed projection")
    rows = (folder / CROSS).read_text(encoding="ascii").splitlines()[1:]
    require(
        len(rows) == 8735 == len({r.split("\t")[2] for r in rows}), "duplicate or lost interface UUID"
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("master", type=Path)
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    convert(args.master, args.dest)
    print(json.dumps(verify(args.dest)["sha256"]))
