"""Private S44-R3 copper exercise. Rebuild from verified source tables only."""

from collections import Counter, defaultdict
from itertools import pairwise
import json
from math import dist, cos, sin, pi
import re

from . import layout, reference as ref
from .compare import rows
from .geometry import require


def blind(index, drill, pad):
    # pcb-rnd counts hbottom up from bottom copper, excluding dielectric groups.
    return layout.proto(index, drill, pad, stop_from_bottom=18)


def project(xy):
    # BRD +X right, +Y up. Rotate clockwise by 90 degrees into y-down editor.
    x, y = xy
    require(0 <= x <= 370 and 0 <= y <= 265, "outside the true SMB envelope")
    return round(y, 6), round(x, 6)


def ports(net):
    pins = {p[3]: p for p in net["pins"]}
    require(set(pins) == set(net["pads"]) and len(pins) == 2, "pad disagreement")
    out = []
    for tag in net["pads"]:
        p = pins[tag]
        out.append((tag, tuple(round((a + b) * ref.UNIT / 2, 6) for a, b in zip(p[4:6], p[6:8]))))
    return out


def locate_returns(folder, table):
    """Find nearest SG drill candidate per launch. No inference about RF performance."""
    index = defaultdict(list)
    nets = dict(rows(folder, "nets"))
    for v in rows(folder, "vias"):
        if nets.get(v[1]) == "SG" and v[7] in ("26", "44"):
            p = tuple(int(i) * ref.UNIT for i in v[2:4])
            index[int(p[0]), int(p[1])].append((p, v))
    chosen = {}
    for name, t in sorted(table.items()):
        for launch in t["vias"]:
            a, b = p = tuple(i * ref.UNIT for i in launch[2:4])
            d, q, v = min(
                (dist(p, q), q, v)
                for x in range(int(a) - 1, int(a) + 2)
                for y in range(int(b) - 1, int(b) + 2)
                for q, v in index[x, y]
            )
            require(
                d < 0.62
                and v[0] not in chosen
                and v[7] == "26"
                and v[6] in (ref.PAD, "V005C015_ANTI23"),
                "ambiguous return",
            )
            chosen[v[0]] = dict(source=name, launch=launch[0], hole=v[6], p=q, d=d)
    return chosen


def pin_model(folder, table, mech):
    """Compare padstack definitions and deduplicate same physical ME/J holes."""
    records = {int(id_): (key, *map(int, values)) for id_, key, *values in rows(folder, "pads")}
    defs = Counter(records[p[0]] for t in table.values() for p in t["pins"])
    require(len(defs) == 4 and sum(defs.values()) == 4096, "unknown pad type")
    for pad in defs:
        require(
            (pad[0].startswith("S020C_SM016_SP") and pad[-3:] == (2, 1968, 1968))
            or (pad[0] == "SH016SQ-NSP" and pad[-3:] == (22, 1580, 1580)),
            "changed aperture model",
        )
    centres = mech["ME_by_ref"]
    shared = set()
    for k, c, n, tag, x, y, a, b, z in rows(folder, "pins"):
        if re.fullmatch(r"J(1[789]|2\d|3[012])\.", tag):
            require(records[int(k)][0] == "MTH147C137N", "connector fixing type")
            point = ((int(x) + int(a)) * 0.000127, (int(y) + int(b)) * 0.000127)
            error, owner = min((dist(point, xyz[:2]), label) for label, xyz in centres.items())
            require(
                error < 0.001 and owner not in shared and centres[owner][2] == 1.865,
                "unmatched or repeated J/ME fixing",
            )
            shared.add(owner)
    require(len(shared) == 64, "not all shared holes found")
    return {"signal_pad_templates": {d[0]: n for d, n in defs.items()}, "shared_fasteners": len(shared)}


def rounded(x1, y1, x2, y2, r, n=12):
    """Tessellate four corners counterclockwise in the original BRD frame."""
    outline = []
    for i, (cx, cy) in enumerate(
        ((x2 - r, y1 + r), (x2 - r, y2 - r), (x1 + r, y2 - r), (x1 + r, y1 + r))
    ):
        for k in range(n + 1):
            phi = (i - 1 + k / n) * pi / 2
            p = (round(cx + r * cos(phi), 6), round(cy + r * sin(phi), 6))
            if not outline or p != outline[-1]:
                outline.append(p)
    if outline[0] != outline[-1]:
        outline.append(outline[0])
    return list(map(project, outline))


def profiles():
    return [rounded(0, 0, 370, 265, 2, 32), rounded(5.30, 249.85, 11.60, 255.15, 2.65, 40)]


def square(side):
    h = side / 2
    poly = ";".join(layout.mm(v) for v in (-h, -h, h, -h, h, h, -h, h))
    return re.sub(r"ha:ps_circ \{[^}]*\}", "li:ps_poly { " + poly + "; }", layout.proto(0, 0, side))


def screen(p):
    x, y = project(p)
    return {"x": x, "y": y}


def plane(obj, mask):
    """One decoded SG region and its actual closed window contours."""
    import shapely as sh

    def ring(poly, inner):
        loop = poly.exterior
        pts = list(loop.coords)[:-1]
        if sh.is_ccw(loop) != inner:  # project() changes handedness
            pts.reverse()
        return layout.contour(map(project, pts))

    loops = [ring(mask["shell"], False)]
    loops.extend(ring(g, True) for g in mask["windows"])
    return (
        f"ha:polygon.{obj} {{ clearance=0; li:geometry {{ {' '.join(loops)} }} "
        "ha:flags { } ha:attributes { s44_net=SG; s44_model=SG_PROJECTION; } }"
    )


class Carrier(layout.Artwork):
    # Geometry for the TSC practice model, not the entire assembly.
    rings = {3.4: 2, 3.73: 3, 4.22: 4, 7.3: 5}

    def __init__(self):
        super().__init__()
        self.drills = []
        self.count = 0

    def drill(self, point, prototype, uid, net, clearance, meta=""):
        self.drills.append((uid, prototype, *project(point), clearance, int(clearance > 0)))
        self.objects.append(
            self.pad(
                screen(point),
                prototype,
                f"s44_net={net}; s44_id={uid}; s44_model=POST_REVIEW" + meta,
                clearance,
            )
        )

    def channel(self, tag, record, path):
        require(re.fullmatch(r"TSC\d\d_[RT]D[0-7][PN]", tag), "net syntax")
        labels = []
        for pad, point in ports(record):
            component, pin = pad.split(".")
            require(
                re.fullmatch(r"U1|J(?:1[789]|2\d|3[012])", component)
                and re.fullmatch(r"[A-Z]{1,2}\d+", pin),
                "pad syntax",
            )
            self.pins[component].append(dict(net=pin, **screen(point)))
            labels.append(component + "-" + pin)
        self.nets.append(f"ha:{tag} {{ li:conn {{ {'; '.join(labels)}; }} }}")
        z = record["layer"]
        for via in record["vias"]:
            point = tuple(v * ref.UNIT for v in via[2:4])
            self.drill(point, 0, "V" + str(via[0]), tag, 0.1016, f"; s44_target={z}")
        for pts, width in path:
            for a, b in pairwise(pts):
                self.traces[z].append(self.line(project(a), project(b), width, f"s44_net={tag}", True))
                self.count += 1

    def populate(self, table, paths, stack, mech, returns, planes):
        for tag, t in sorted(table.items()):
            self.channel(tag, t, paths[tag])
        for component, pads in self.pins.items():
            core = component == "U1"
            self.subc(
                component,
                pads,
                definition=(layout.proto(0, 0, 0.499872) if core else square(0.40132)),
                model="SIGNAL_SUBSET",
                footprint=("BGA_TSC" if core else "CABLE_TSC"),
                gap=0.1016,
            )
        for key, r in returns.items():
            self.drill(r["p"], int(r["hole"] != ref.PAD), "G" + key, "SG", 0.0)
        for name, (x, y, radius) in sorted(mech["ME_by_ref"].items()):
            require(re.fullmatch(r"ME\d+", name), "ME id")
            self.drill((x, y), self.rings[2 * radius], name, "MECHANICAL", 0.0)
        refs = {layer + i for layer in ref.TX + ref.RX for i in (-1, 1)}
        for z, name in enumerate(stack, 1):
            if z > 1:
                self.add(f"sep{z - 1}", "intern substrate")
            side = "top" if z == 1 else "bottom" if z == 44 else "intern"
            objects = self.traces[z]
            if z in refs:
                objects.append(plane(self.new(), planes[z]))
            label = f"Cu{z:02}_" + name.replace("/", "_")
            color = "#268D87" if z in refs else "#315DA1" if z in ref.RX else "#C45138"
            self.add(label, side + " copper", objects, color, info="s44_z=UNVERIFIED;")
        outline = [self.line(a, b, 0.1, "s44=profile") for p in profiles() for a, b in pairwise(p)]
        self.add("Outline", "boundary", outline, "#B49A62", "uroute")

    def text(self):
        prototypes = [blind(0, 0.1524, 0.4064), blind(1, 0.127, 0.381)]
        prototypes.extend(layout.proto(i, diameter, 0) for diameter, i in self.rings.items())
        return super().text(title="S44 R3 guided TSC", prototypes=prototypes)


def model(verified, paths):
    folder = verified / "tables"
    table = json.loads((verified / "tsc.json").read_bytes())
    mech = json.loads((verified / "mechanical.json").read_bytes())
    stack = [n for i, n in rows(folder, "layers")]
    require(set(paths) == set(table) == ref.expected() and len(stack) == 44, "R3 scope")
    returns = locate_returns(folder, table)
    details = pin_model(folder, table, mech)
    board = Carrier()
    from .planes import read

    board.populate(table, paths, stack, mech, returns, read(folder))
    return board, returns, details


def write(verified, folder):
    paths = json.loads((folder / "trunks.json").read_bytes())
    board, returns, info = model(verified, paths)
    dest = folder / "S44-R3.lht"
    with dest.open("x", encoding="ascii") as f:
        f.write(board.text())
    info.update(
        traces=board.count,
        return_candidates=len(returns),
        SG_distance_mm=[round(f(v["d"] for v in returns.values()), 6) for f in (min, max)],
        hole_records=len(board.drills),
        sha256=ref.digest(dest),
    )
    return info


def read_stack(stats, stack, layers):
    require(layout.stack_names(stack) == layers, "stack names or assignments changed")
    # export_stat counts *nonempty* copper groups, not total stack size.
    report = re.findall(r"name=\{(Cu\w+)\}\s+empty=(yes|no)", stats)
    require(
        report == [(n, "no" if i < 26 else "yes") for i, n in enumerate(layers)],
        "unexpected empty layer or phantom copper below L26",
    )
    require(
        re.findall(r"physical_copper_layers=(\d+)", stats) == ["26"], "expected 26 active copper groups"
    )
    return len(layers)


def check_outline_masks(board, export):
    """Compare mm vertices, loop polarity and layer identity on the editor roundtrip."""
    from .native import number

    def rings(original):
        name = ""
        actual = Counter()
        loop = None
        for line in original:
            line = line.strip()
            if line.startswith("ha:Cu"):
                name = line.split()[0][3:]
            if line.startswith(("ta:contour {", "ta:hole {")):
                loop = []
                inner = line.startswith("ta:hole")
            elif loop is not None and line.startswith("{ ") and "; " in line and line.endswith(" }"):
                vals = line[2:-2].split("; ")
                if len(vals) == 2:
                    loop.append(tuple(number(s) for s in vals))
            elif line == "}" and loop:
                actual[name, inner, tuple(loop)] += 1
                loop = None
        return actual

    expected = Counter()
    for layer in board.layers:
        if "s44_model=SG_PROJECTION" not in layer:
            continue
        name = layer.split()[0][3:]
        for i, block in enumerate(layer.split("ta:contour { ")[1:]):
            coords = tuple(
                (float(x), float(y)) for x, y in re.findall(r"\{ ([0-9.]+)mm; ([0-9.]+)mm \}", block)
            )
            expected[name, i > 0, coords] += 1
    with export.open() as f:
        actual = rings(f)
    diff = expected - actual
    if diff:
        layer, hole, points = next(iter(diff))
        raise ValueError(
            f"changed SG geometry {layer} hole={hole} {len(points)} vertices near {points[:1]}, {sum(diff.values())} lost"
        )
    require(expected == actual, "extra SG object")
    return {
        "ordered_contours": sum(expected.values()),
        "vertices": sum(len(r[2]) * v for r, v in actual.items()),
    }


def check_editor(verified, folder):
    from . import native

    paths = json.loads((folder / "trunks.json").read_bytes())
    board, returns, details = model(verified, paths)
    source = folder / "S44-R3.lht"
    import hashlib

    require(
        hashlib.sha256(board.text().encode("ascii")).hexdigest() == ref.digest(source),
        "source changed since generation",
    )
    output = folder / "native"

    def read(name):
        return (output / name).read_text()

    require(native.quiet(read("load.log")) and native.quiet(read("stat.log")), "editor warning")
    report = read("editor.stat")
    names = [
        "Cu" + str(i + 1).zfill(2) + "_" + n.replace("/", "_")
        for i, (_, n) in enumerate(rows(verified / "tables", "layers"))
    ]
    count = read_stack(report, read("stackup.tdx"), names)
    for key, value in [("holes_plated", 8192), ("holes_unplated", 90), ("nets", 2048), ("terms", 4096)]:
        nums = re.findall(rf"(?m)^\s*{key}=(\d+)$", report)
        require(nums and all(v == str(value) for v in nums), f"unexpected {key}")
    exported = read("roundtrip.lht")
    spans = re.findall(r"hdia=([^;]+); hplated=1; htop=(\d+); hbottom=(\d+);", exported)
    spans = [(native.number(hd), top, bottom) for hd, top, bottom in spans if native.number(hd)]
    require(Counter(spans) == Counter([(0.1524, "0", "18"), (0.127, "0", "18")]), "drill spans lost")
    print("confirmed stack, hole spans and counts", flush=True)
    actual = native.records(exported)
    table = json.loads((verified / "tsc.json").read_bytes())
    nets, pads, lines = Counter(), Counter(), Counter()
    for key, t in table.items():
        for pad, where in ports(t):
            name, pin = pad.split(".")
            nets[key, name, pin] += 1
            pads[(name, pin, *project(where))] += 1
        for pts, w in paths[key]:
            for a, b in pairwise(pts):
                lines[(t["layer"], key, *project(a), *project(b), round(w, 6))] += 1
    check = Counter(
        tuple(s.split()[1:]) for s in read("nets.tdx").splitlines() if s.strip().startswith("conn ")
    )
    require(check == nets, "cable/ASIC netlist mismatch")
    rim = Counter((*a, *b) for p in profiles() for a, b in pairwise(p))
    for label, want, got in zip(
        ("line", "drill", "terminal", "profile"), (lines, Counter(board.drills), pads, rim), actual
    ):
        if want != got:
            raise ValueError(
                f"{label} count {sum(want.values())} vs {sum(got.values())}, "
                f"delta {list((want - got).items())[:1]}/{list((got - want).items())[:1]}"
            )
    print("confirmed all terminal, net, route, drill and profile coordinates", flush=True)
    masks = check_outline_masks(board, output / "roundtrip.lht")
    return dict(
        details,
        **masks,
        copper=count,
        nonempty_copper=26,
        nets=len(nets) // 2,
        terminals=len(pads),
        reopened_lines=sum(lines.values()),
        drills=len(board.drills),
        profile_edges=sum(rim.values()),
        source=ref.digest(source),
        saved=ref.digest(output / "roundtrip.lht"),
    )
