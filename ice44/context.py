"""Editable 44-layer study context, separate from electrical checks of the TSC subset."""

from collections import Counter, defaultdict
import hashlib
from itertools import pairwise
import json
from math import cos, sin, radians
import re
from pathlib import Path

from . import reference as ref, assembly, planes, layout, redraw, native
from .layout import mm
from .compare import rows, segments, save
from .geometry import require
from .trunk import section


def via_proto(index, start, stop, drill, diameter):
    require(1 <= start < stop <= 44 and 0 < drill < diameter, "unknown span")
    copper = (["top"] if start == 1 else []) + ["intern"] + (["bottom"] if stop == 44 else [])
    shape = "ha:ps_circ { x=0; y=0; dia=" + mm(diameter) + "; }"
    return prototype(index, copper, shape, drill, start - 1, 44 - stop)


def prototype(index, sides, shape, drill=0.0, top=0, bottom=0):
    shapes = [
        "ha:ps_shape_v4 { ha:combining { } "
        + shape
        + f" ha:layer_mask {{ copper=1; {side}=1; }} clearance=0; }}"
        for side in sides
    ]
    return (
        f"ha:ps_proto_v6.{index} {{ hdia={mm(drill)}; hplated=1; "
        f"htop={top}; hbottom={bottom}; li:shape {{ {' '.join(shapes)} }} }}"
    )


def surface_proto(index, kind, w, h, angle, side):
    require(kind in (2, 5, 6, 22) and side in (0, 1) and min(w, h) > 0, "unresolved land")
    if kind == 2:
        require(w == h, "oval needs explicit model")
        shape = "ha:ps_circ { x=0; y=0; dia=" + mm(w) + "; }"
    else:
        # Rectangular envelopes for custom shapes (22), not stencil apertures.
        t = radians(angle * 0.001)
        c, s = cos(t), sin(t)
        points = []
        for x, y in [(-w, -h), (-w, h), (w, h), (w, -h)]:
            for v in ((x * s + y * c) * 0.5, (x * c - y * s) * 0.5):
                points.append(mm(round(v, 6) or 0))
        shape = "li:ps_poly { " + "; ".join(points) + "; }"
    return prototype(index, [("top", "bottom")[side]], shape)


def groups(pins):
    records = defaultdict(list)
    for pin in pins:
        records[pin[1]].append(pin)
    return records


def terminal(index, kind, width, height, side, orientation, drill, plated):
    unit = ref.UNIT
    if drill:
        # Round proxy for the two plated obround slots. Source hole shapes stay in the ledger.
        if not plated:
            return layout.proto(index, drill * unit, 0.0)
        return via_proto(index, 1, 44, drill * unit, width * unit)
    return surface_proto(index, kind, width * unit, height * unit, orientation, side)


def profile_flag(bounds, z, name, inside):
    """Keep overhanging source annuli visible, flag them for fabrication review."""
    if inside:
        return 0.0
    left, bottom, right, top = bounds
    require(
        name == "SG"
        and z in (1, 44)
        and 0 <= left < right < 370
        and 257 <= bottom < 265 < top < 265.221,
        "unexpected copper outside profile",
    )
    return round(top - 265, 6)


class Context(layout.Artwork):
    def __init__(self, folder):
        super().__init__()
        self.names = {k: v or "ANON_" + k for k, v in rows(folder, "nets")}
        require(
            len(self.names) == len(set(self.names.values()))
            and all(re.fullmatch("[A-Za-z0-9_-]+", n) for n in self.names.values()),
            "net attributes",
        )
        self.folder = folder
        self.prototypes = []
        self.count = Counter()
        self.areas = Counter()
        self.windows = Counter()
        self.vertex = Counter()
        self.original = Counter()
        self.guided = Counter()
        self.connection = defaultdict(list)
        self.refined = []
        self.overhangs = []

    def land_key(self, profile, side, angle, plated):
        return (*profile[-3:], side, angle, profile[2], plated)

    def pin_proto(self, idx, *spec):
        return terminal(idx, *spec)

    def sheets(self):
        return planes.artwork(self.folder)

    def part(self, key, records):
        row = records[0]
        refdes = row[9] or "ANONPART" + key
        fp = row[11]
        require(
            re.fullmatch("[A-Za-z0-9_]+", refdes) and re.fullmatch("[A-Za-z0-9_.-]+", fp),
            "part metadata",
        )
        x, y = redraw.project([v * ref.UNIT for v in row[10]])
        shapes = {}
        pins = []
        for k, _, net, label, point, side, angle, profile, *_ in records:
            code, layers, d = profile[:3]
            kind, w, h = profile[-3:]
            if code == "MTH147C137N" and refdes.startswith("J"):
                self.count["merged_J_features"] += 1
                continue
            is_pad = bool(d) and not code.startswith("MTH")
            proto = self.land_key(profile, side, angle, is_pad)
            idx = shapes.setdefault(proto, len(shapes))
            name = label.split(".")[1]
            require(
                re.fullmatch("[A-Za-z0-9_]*", name) and bool(name) == (net != "0"),
                "terminal name or net",
            )
            self.count["contacts" if name else "mechanical"] += 1
            self.count["plated_pin_holes"] += is_pad
            self.count["obround_proxies"] += kind == 12
            self.count["custom_envelopes"] += kind == 22
            attr = "s44_pin=P" + k
            if name:
                attr += "; term=" + name
                self.connection[self.names[net]].append(refdes + "-" + name)
            pins.append(self.pad(redraw.screen([a * ref.UNIT for a in point]), idx, attr, 0))
        require(pins, "empty component")
        uid = hashlib.sha256(("S44-CONTEXT/" + key).encode()).hexdigest()[:24]
        shapes = "\n".join(self.pin_proto(i, *options) for options, i in shapes.items())
        axes = [
            self.line((x, y), (x + dx, y + dy), 0.1, "subc-role=" + r)
            for r, dx, dy in [("origin", 0, 0), ("x", 1, 0), ("y", 0, 1)]
        ]
        face = ("top", "bottom")[row[5]]
        body = "\n".join(pins)
        self.objects.append(f"""ha:subc.{self.new()} {{
 ha:attributes {{refdes={refdes}; value=GEOMETRIC_STUDY; footprint={fp}; s44_part=C{key};}}
 ha:data {{
  li:padstack_prototypes {{ {shapes} }}
  li:objects {{ {body} }}
  li:layers {{ ha:subc-aux {{ lid=0; ha:combining {{ }}
   li:objects {{ {" ".join(axes)} }}
   ha:type {{ {face}=1; misc=1; virtual=1; }} }} }}
 }}
 uid={uid}
}}""")
        self.count["pin_bearing_parts"] += 1

    def terminals(self):
        for k, group in groups(assembly.pins(self.folder)).items():
            self.part(k, group)
        for n, ports in sorted(self.connection.items()):
            self.nets.append(f"ha:{n} {{ li:conn {{ {'; '.join(ports)}; }} }}")
        self.count["nets_with_contacts"] = len(self.nets)
        self.count["anonymous_with_contacts"] = sum(k.startswith("ANON_") for k in self.connection)

    def barrels(self):
        types = {}
        for k, net, x, y, a, b, d, w, *_ in assembly.holes(self.folder):
            spec = (a, b, d * ref.UNIT, w * ref.UNIT)
            idx = types.setdefault(spec, len(types))
            pt = redraw.screen((x * ref.UNIT, y * ref.UNIT))
            self.objects.append(self.pad(pt, idx, "s44_id=V" + k + "; s44_net=" + self.names[net], 0))
        self.count["via_barrels"] = len(types) and sum(
            s.startswith("ha:padstack_ref.") for s in self.objects
        )
        self.prototypes = [via_proto(i, *p) for p, i in types.items()]

    def wires(self, paths, table):
        require(set(paths) == set(table) == ref.expected(), "TSC coverage")
        for s in segments(self.folder):
            name = self.names[str(s[1])]
            if name in table:
                continue
            z = s[3] + 1
            path, w = section(s)
            self.count["retained_raw_segments"] += 1
            self.wire(z, name, path, w, "BRD", self.original)
        for tag, path in sorted(paths.items()):
            for points, w in path:
                self.wire(table[tag]["layer"], tag, points, w, "GUIDED", self.guided)

    def wire(self, z, name, path, w, kind, counts):
        for a, b in pairwise(path):
            p, q = map(redraw.project, (a, b))
            require(p != q and w > 0, "degenerate cline")
            self.traces[z].append(self.line(p, q, w, f"s44_net={name}; s44_source={kind}"))
            counts[z] += 1

    def fill(self):
        import shapely as sh

        def loop(boundary, inner):
            points = list(boundary.coords)[:-1]
            if sh.is_ccw(boundary) != inner:
                points.reverse()
            return layout.contour((y, x) for x, y in points)

        outer, slot = redraw.profiles()
        profile = sh.Polygon([(y, x) for x, y in outer], [[(y, x) for x, y in slot]])
        sh.prepare(profile)
        for z, key, n, poly, tol in self.sheets():
            in_outline = profile.covers(poly)
            if not in_outline and (z, str(key), n) == (44, "1328295", 72127):
                extra = poly.difference(profile)
                require(
                    extra.bounds == (5.3, 249.85, 11.6, 255.15)
                    and not self.names[str(n)].startswith("SG"),
                    "unrecognized slot contour",
                )
                self.overhangs.append(dict(layer=z, region=key, slot_overlap_mm2=round(extra.area, 6)))
                flag = 0.0
            else:
                flag = profile_flag(poly.bounds, z, self.names[str(n)], in_outline)
            if flag:
                self.overhangs.append(dict(layer=z, region=key, overhang_mm=flag))
            if tol < 0.0005:
                self.refined.append([z, key, tol])
            rings = [loop(poly.exterior, False)]
            rings.extend(loop(h, True) for h in poly.interiors)
            self.traces[z].append(
                f"ha:polygon.{self.new()} {{ clearance=0; li:geometry {{ {' '.join(rings)} }} "
                f"ha:flags {{ }} ha:attributes {{ s44_net={self.names[str(n)]}; s44_region=R{key}; }} }}"
            )
            self.areas[z] += 1
            self.windows[z] += len(poly.interiors)
            self.vertex[z] += int(sh.get_num_coordinates(poly)) - len(rings)

    def stack(self):
        names = []
        for idx, name in rows(self.folder, "layers"):
            i = int(idx) + 1
            require(i == len(names) + 1 and self.areas[i] > 0, "empty or misplaced area")
            if i > 1:
                self.add(f"sep{i - 1}", "intern substrate")
            side = "top" if i == 1 else "bottom" if i == 44 else "intern"
            color = "#268D87" if "GND" in name else "#315DA1" if i in ref.RX else "#C45138"
            label = f"Cu{i:02}_" + name.replace("/", "_")
            self.add(label, side + " copper", self.traces.pop(i), color, info="s44_z=UNVERIFIED;")
            names.append(label)
        require(len(names) == 44 and not self.traces, "layer loss")
        outline = [
            self.line(a, b, 0.1, "s44=profile") for p in redraw.profiles() for a, b in pairwise(p)
        ]
        self.add("Outline", "boundary", outline, "#B49A62", "uroute")
        return [
            dict(
                id=z,
                name=label,
                regions=self.areas[z],
                windows=self.windows[z],
                vertices=self.vertex[z],
                retained_lines=self.original[z],
                guided_lines=self.guided[z],
            )
            for z, label in enumerate(names, 1)
        ]


def write(verified, guided, output):
    """Use verified private data. Never replace an existing file or edit the source."""
    ref.checked_tables(verified)
    output.mkdir()
    info = assembly.assess(verified)
    board = Context(verified / "tables")
    board.terminals()
    board.barrels()
    board.wires(
        json.loads((guided / "trunks.json").read_bytes()),
        json.loads((verified / "tsc.json").read_bytes()),
    )
    print("routed", dict(board.count), flush=True)
    board.fill()
    layers = board.stack()
    print("all areas", sum(board.areas.values()), "vertices", sum(board.vertex.values()), flush=True)
    dest = output / "S44-Context.lht"
    with dest.open("x", encoding="ascii") as f:
        f.write(
            board.text(title="S44 44L physical context | approximate lands", prototypes=board.prototypes)
        )
    result = dict(
        assembly=info,
        counts=dict(board.count),
        layers=layers,
        refined_sagitta_mm=board.refined,
        edge_findings=board.overhangs,
        source=ref.digest(dest),
        electrical_signoff=False,
        release="BLOCKED",
    )
    save(output / "model.json", result)
    return result


def run(verified, guided, output, eda):
    from .roundtrip import check_context

    expected = json.loads((ref.HERE / "evidence/guided.json").read_bytes())
    require(ref.digest(guided / "trunks.json") == expected["evidence"]["trunks.json"], "wrong reroute")
    write(verified, guided, output)
    native.execute(eda, output / "S44-Context.lht", output / "native", None, 7200)
    result = check_context(verified, output)
    save(output / "context.json", result)
    return result


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    for key in ("verified", "guided", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--eda", type=Path, required=True)
    args = p.parse_args()
    print(run(**vars(args))["roundtrip"])
