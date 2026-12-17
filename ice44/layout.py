"""Editable S44 practice geometry. No pin assignments or fab release."""

import re
import hashlib
import itertools
import json
import math
import os
import tempfile
from collections import defaultdict
from pathlib import Path

from .geometry import audit, require


def stack_names(text):
    """Check ordered physical layers on export, including empty reserves."""
    rows = [r.split() for r in text.splitlines() if r.strip() and not r.startswith("#")]
    if (
        not rows
        or rows[0] != ["tEDAx", "v1"]
        or rows[-1] != ["end", "stackup"]
        or sum(r[:2] == ["begin", "stackup"] for r in rows) != 1
    ):
        raise ValueError("Incomplete tEDAx stackup")
    read = [r for r in rows if r[0] == "layer" and r[-1] in ("copper", "insulator")]
    if len(read) != 87:
        raise ValueError("Expected 44 conductors and 43 separators")
    names = []
    for i, row in enumerate(read):
        n = i // 2 + 1
        side = "top" if i == 0 else "bottom" if i == 86 else "inner"
        material = "insulator" if i % 2 else "copper"
        if len(row) != 4 or row[2:] != [side, material]:
            raise ValueError(f"Broken layer order near Cu{n:02}")
        if i % 2 == 0:
            if not re.fullmatch(rf"Cu{n:02}(?:_[A-Za-z0-9_]+)?", row[1]):
                raise ValueError(f"Lost or swapped Cu{n:02}")
            names.append(row[1])
    return names


HERE = Path(__file__).resolve().parent


def attempt():
    with open(HERE / "attempt" / "answer.json") as f:
        return json.load(f)


def mm(x):
    return f"{x:.6f}".rstrip("0").rstrip(".") + "mm"


def proto(index, drill, diameter, *, stop_from_bottom=0):
    shapes = []
    if diameter:
        sides = ["top", "intern"] if stop_from_bottom else ["top", "intern", "bottom"]
        for side in sides if drill else ["top"]:
            shapes.append(
                "ha:ps_shape_v4 { ha:combining { } "
                f"ha:ps_circ {{ x=0; y=0; dia={mm(diameter)}; }} "
                f"ha:layer_mask {{ copper=1; {side}=1; }} clearance=0; }}"
            )
    return (
        f"ha:ps_proto_v6.{index} {{ hdia={mm(drill)}; hplated={int(bool(diameter))}; "
        f"htop=0; hbottom={stop_from_bottom}; li:shape {{ {' '.join(shapes)} }} }}"
    )


def rectangle(r):
    x, y, x2, y2 = r
    return [(x, y), (x2, y), (x2, y2), (x, y2), (x, y)]


def contour(points):
    return "ta:contour { " + " ".join("{ " + mm(x) + "; " + mm(y) + " }" for x, y in points) + " }"


def plane(board, obj):
    """No GND assigned to unmodelled regulators. Solid returns, relieved NPTHs."""
    loops = [contour(rectangle([0.5, 0.5, 264.5, 369.5])[:-1])]
    for h in board["holes"]:
        # Circumscribe the minimum keepaway by a 32-gon; vertices round to nanometres.
        r = (h["diameter"] / 2 + h["clearance"] + 0.000002) / math.cos(math.pi / 32)
        loops.append(
            contour(
                [
                    (h["x"] + r * math.cos(a * math.pi / 16), h["y"] - r * math.sin(a * math.pi / 16))
                    for a in range(32)
                ]
            )
        )
    return (
        f"ha:polygon.{obj} {{ clearance=0; li:geometry {{ {' '.join(loops)} }} "
        "ha:flags { clearpoly=1; } ha:attributes { s44_net=GND; } }"
    )


class Artwork:
    def __init__(self):
        self.seq = itertools.count(100)
        self.pins = defaultdict(list)
        self.traces = defaultdict(list)
        self.objects = []
        self.nets = []
        self.layers = []
        self.groups = []

    def new(self):
        return next(self.seq)

    def line(self, a, b, width, attr, clear=False):
        return (
            f"ha:line.{self.new()} {{ x1={mm(a[0])}; y1={mm(a[1])}; "
            f"x2={mm(b[0])}; y2={mm(b[1])}; thickness={mm(width)}; "
            f"clearance={mm(0.30 if clear else 0)}; ha:flags {{ clearline={int(clear)}; }} "
            f"ha:attributes {{ {attr}; }} }}"
        )

    def pad(self, v, idx, attr, gap):
        return (
            f"ha:padstack_ref.{self.new()} {{ proto={idx}; x={mm(v['x'])}; y={mm(v['y'])}; "
            f"rot=0; xmirror=0; smirror=0; clearance={mm(gap)}; "
            f"ha:flags {{ clearline={int(gap > 0)}; }} li:thermal {{ }} "
            f"ha:attributes {{ {attr}; }} }}"
        )

    def route(self, p, t):
        net = t["net"]
        a, b = p["asic_boundary"], p["connector"]
        for ref, pad in zip([a, b], t["pads"]):
            self.pins[ref].append(pad)
        self.nets.append(f"ha:{net} {{ li:conn {{ {a}-{net}; {b}-{net}; }} }}")
        for v in t["vias"]:
            self.objects.append(
                self.pad(
                    v,
                    0,
                    f"s44_net={net}; s44_id={v['id']}; s44_target={p['layer']}",
                    (v["antipad"] - v["diameter"]) / 2,
                )
            )
        for s in t["segments"]:
            for u, v in itertools.pairwise(s["points"]):
                self.traces[s["layer"]].append(self.line(u, v, t["width"], f"s44_net={net}", True))

    def subc(
        self, ref, pins, *, definition=None, model="PROXY", footprint="LOGICAL_INTERFACE", gap=0.15
    ):
        # Default R2 model uses one virtual boundary per side of the ASIC.
        uid = hashlib.sha256(("S44/" + ref).encode()).hexdigest()[:24]
        x = sum(v["x"] for v in pins) / len(pins)
        y = sum(v["y"] for v in pins) / len(pins)
        axes = [
            self.line((x, y), (x + dx, y + dy), 0.1, "subc-role=" + r)
            for r, dx, dy in [("origin", 0, 0), ("x", 1, 0), ("y", 0, 1)]
        ]
        pads = "\n".join(self.pad(v, 0, "term=" + v["net"], gap) for v in pins)
        self.objects.append(f"""ha:subc.{self.new()} {{
 ha:attributes {{refdes={ref}; value={model}; footprint={footprint};}}
 ha:data {{
  li:padstack_prototypes {{ {definition or proto(0, 0, 0.42)} }}
  li:objects {{ {pads} }}
  li:layers {{ ha:subc-aux {{ lid=0; ha:combining {{ }}
   li:objects {{ {" ".join(axes)} }}
   ha:type {{ top=1; misc=1; virtual=1; }} }} }}
 }}
 uid={uid}
}}""")

    def add(self, name, kind, objects=None, color="#75889B", purpose="", info=""):
        require(re.fullmatch("[A-Za-z0-9_]+", name), "invalid layer name")
        gid = len(self.groups)
        lid = "" if objects is None else str(len(self.layers)) + ";"
        if objects is not None:
            shapes = "\n".join(objects)
            self.layers.append(
                f"ha:{name} {{ lid={lid} group={gid}; color={{{color}}}; "
                f"ha:combining {{ }} li:objects {{\n{shapes}\n}} }}"
            )
        typ = " ".join(s + "=1;" for s in kind.split())
        extra = f"purpose={purpose};" if purpose else ""
        self.groups.append(
            f"ha:{gid} {{name={name}; ha:type {{ {typ} }} {extra}"
            f" li:layers {{ {lid} }} ha:attributes {{ {info} }} }}"
        )

    def draw(self, board):
        for p in board["pairs"]:
            self.route(p, p["P"])
            self.route(p, p["N"])
        for r in board["returns"]:
            self.objects.append(self.pad(r, 0, "s44_net=GND; s44_id=" + r["id"], 0))
        for h in board["holes"]:
            self.objects.append(self.pad(h, {4.5: 1, 3.4: 2}[h["diameter"]], "s44_hole=" + h["id"], 0))
        for ref, pins in self.pins.items():
            self.subc(ref, pins)
        for layer in board["layers"]:
            i = layer["id"]
            if i > 1:
                self.add(f"sep{i - 1}", "intern substrate")
            side = "top" if i == 1 else "bottom" if i == 44 else "intern"
            color = (
                "#1E8073"
                if layer["kind"] == "gnd"
                else "#C08A50"
                if layer["kind"] == "power"
                else ["#AE3548", "#4267A6", "#995CA1", "#256877"][i % 4]
            )
            shapes = self.traces[i]
            if layer["kind"] == "gnd":
                shapes.append(plane(board, self.new()))
            self.add(
                "Cu" + layer["name"][1:],
                side + " copper",
                shapes,
                color,
                info=f"s44_proxy_z={mm(layer['z'])};",
            )
        outline = [
            self.line(a, b, 0.1, "s44=profile") for a, b in itertools.pairwise(board["board"]["outline"])
        ]
        self.add("Outline", "boundary", outline, "#B49A62", "uroute")
        for key, shape_id in [("placements", "ref"), ("keepouts", "id")]:
            shapes = []
            for block in board[key]:
                label = block[shape_id]
                require(re.fullmatch("[A-Za-z0-9_-]+", label), "invalid zone")
                for u, v in itertools.pairwise(rectangle(block["rect"])):
                    shapes.append(self.line(u, v, 0.1, "s44_concept=" + label))
            self.add(key, "top doc", shapes, "#80909C", "any")

    def text(self, *, title="S44 proxy", prototypes=None):
        prototypes = prototypes or [proto(0, 0.4, 0.7), proto(1, 4.5, 0), proto(2, 3.4, 0)]
        return "\n".join(
            [
                "ha:pcb-rnd-board-v8 {",
                "ha:attributes { s44_release=EXERCISE_ONLY; }",
                "ha:meta { title={"
                + title
                + " | DO NOT FAB}; ha:size { x=265mm; y=370mm; thermal_scale=0.5; }",
                "ha:grid {spacing=0.05mm; offs_x=0; offs_y=0;} }",
                "ha:data {",
                "li:padstack_prototypes {",
                *prototypes,
                "}",
                "li:objects {",
                *self.objects,
                "}",
                "li:layers {",
                *self.layers,
                "}",
                "}",
                "ha:layer_stack { li:groups {",
                *self.groups,
                "} }",
                "ha:netlists { li:input {",
                *self.nets,
                "} }",
                "}",
                "",
            ]
        )


def write(board, dest):
    """Never replace an existing board, including a user's in-progress edits."""
    if dest.exists():
        raise FileExistsError(dest)
    report = audit(board)
    artwork = Artwork()
    artwork.draw(board)
    tmp = tempfile.NamedTemporaryFile(dir=dest.parent, delete=False)
    try:
        with tmp:
            tmp.write(artwork.text().encode("ascii"))
        os.link(tmp.name, dest)
    finally:
        os.unlink(tmp.name)
    return report


def revised(data):
    """S44-R2. Move paired trunks apart 50 um each. Keep 45-degree launches."""
    import copy

    answer = copy.deepcopy(data)
    answer["rules"]["main_pair_pitch"] = 0.35
    answer["meta"]["revision"] = "revised-r2"
    for pair in answer["pairs"]:
        for k in "PN":
            t = pair[k]
            pts = t["segments"][1]["points"]
            require(len(pts) == 4, "not a four-point fanout")
            for a, b in ((pts[0], pts[1]), (pts[-1], pts[-2])):
                for i in (0, 1):
                    require(abs(abs(b[i] - a[i]) - 0.875) < 1e-8, "unexpected bend")
                    b[i] = round(a[i] + math.copysign(0.825, b[i] - a[i]), 6)
            length = sum(
                math.dist(a, b) for s in t["segments"] for a, b in itertools.pairwise(s["points"])
            )
            t["length_xy"] = round(length, 9)
            t["length_3d"] = round(length + 2 * answer["layers"][pair["layer"] - 1]["z"], 9)
    return answer
