"""Read actual coordinates, without trusting lengths or the trainee's checks."""

from collections import defaultdict
from math import dist, floor, isfinite

EDGE = 0.50
GAP = 0.15
EPS = 0.0000005  # half a nanometre, the coordinate quantisation in this exercise


def require(test, why):
    if not test:
        raise ValueError(why)


def point_distance(p, a, b):
    if a == b:
        return dist(p, a)
    x, y = b[0] - a[0], b[1] - a[1]
    f = max(0.0, min(1.0, ((p[0] - a[0]) * x + (p[1] - a[1]) * y) / (x * x + y * y)))
    return dist(p, (a[0] + f * x, a[1] + f * y))


def cross(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def distance(a, b, c, d):
    if a == b:
        return point_distance(a, c, d)
    if c == d:
        return point_distance(c, a, b)
    if cross(a, b, c) * cross(a, b, d) < 0 and cross(c, d, a) * cross(c, d, b) < 0:
        return 0.0
    return min(
        point_distance(a, c, d),
        point_distance(b, c, d),
        point_distance(c, a, b),
        point_distance(d, a, b),
    )


class Clearance:
    """Grid broad phase, then exact capsule distance. Layer 0 spans the stack."""

    def __init__(self):
        self.cells = defaultdict(list)
        self.minimum = float("inf")
        self.nearest = None

    def insert(self, net, layer, a, b, radius, gap=GAP):
        require(
            0 < radius < 5
            and all(
                EDGE + radius - EPS <= p[0] <= 265 - EDGE - radius + EPS
                and EDGE + radius - EPS <= p[1] <= 370 - EDGE - radius + EPS
                for p in (a, b)
            ),
            f"{net}: outside usable area",
        )
        item = net, layer, a, b, radius, gap

        def bins(x, y):
            return range(
                floor((min(x, y) - radius - gap) / 2), floor((max(x, y) + radius + gap) / 2) + 1
            )

        seen = set()
        for i in bins(a[0], b[0]):
            for j in bins(a[1], b[1]):
                cell = self.cells[i, j]
                for other in cell:
                    ref, z, c, d, r, keep = other
                    if ref == net or (layer and z and z != layer) or id(other) in seen:
                        continue
                    seen.add(id(other))
                    actual = distance(a, b, c, d) - radius - r
                    if actual < self.minimum:
                        self.minimum, self.nearest = actual, (net, ref, layer or z)
                    if actual + EPS < max(gap, keep):
                        raise ValueError(f"gap {actual:.6f} mm: {net}/{ref} L{layer or z}")
                cell.append(item)


def xy(v):
    return [v["x"], v["y"]]


def check_trace(t, net, z, layers, returns, used, features):
    require(t["net"] == net and t["width"] == 0.10, f"{net}: wrong polarity or width")
    segs = t["segments"]
    require([s["layer"] for s in segs] == [1, z, 1], f"{net}: wrong layer sequence")
    require(len(t["pads"]) == len(t["vias"]) == 2, f"{net}: missing endpoint or hole")
    total = 0.0
    for s in segs:
        pts = s["points"]
        require(len(pts) > 1, f"{net}: empty path")
        for a, b in zip(pts, pts[1:]):
            require(len(a) == len(b) == 2 and dist(a, b) > EPS, f"{net}: degenerate path")
            total += dist(a, b)
            features.append((net, s["layer"], a, b, t["width"] / 2))
    for i, v in enumerate(t["vias"]):
        pos = xy(v)
        require(
            pos == segs[i]["points"][-1] == segs[i + 1]["points"][0]
            and v["net"] == net
            and v["used"] == [1, z]
            and v["kind"] == "signal"
            and (v["start"], v["end"]) == (1, 44)
            and v["backdrill"] == "UNRESOLVED",
            f"{net}: missing transition or false backdrill",
        )
        require(
            v["diameter"] == 0.7 and v["drill"] == 0.4 and v["antipad"] == 1.0,
            f"{net}: unexpected hole or relief",
        )
        features.append((net, 0, pos, pos, v["diameter"] / 2))
        rid = v["return_id"]
        g = returns.get(rid)
        require(
            rid not in used and g and g["signal_via"] == v["id"] and dist(xy(g), pos) <= 1.2 + EPS,
            f"{net}: no adjacent return",
        )
        used.add(rid)
        pad = t["pads"][i]
        p = xy(pad)
        end = segs[0]["points"][0] if i == 0 else segs[-1]["points"][-1]
        require(
            p == end
            and pad["role"] == ("ASIC", "CABLE")[i]
            and pad["net"] == net
            and pad["layer"] == 1
            and pad["diameter"] == 0.42,
            f"{net}: landing does not meet terminal",
        )
        features.append((net, 1, p, p, pad["diameter"] / 2))
    length = total + 2 * (layers[z - 1]["z"] - layers[0]["z"])
    require(
        abs(t["length_xy"] - total) <= EPS and abs(t["length_3d"] - length) <= EPS,
        f"{net}: erroneous length",
    )
    return length


def audit(data):
    b = data["board"]
    require(
        [b["width"], b["height"], b["thickness"]] == [265, 370, 5.62]
        and b["outline"] == [[0, 0], [265, 0], [265, 370], [0, 370], [0, 0]]
        and b["ground_inset"] == EDGE,
        "S44 envelope",
    )
    layers = data["layers"]
    require(
        [layer["id"] for layer in layers] == list(range(1, 45))
        and all(
            isfinite(layer["z"]) and abs(layer["z"] - (layer["id"] - 1) * 5.62 / 43) <= EPS
            for layer in layers
        ),
        "44 ordered exercise layers",
    )
    expected = {(p, lane, d) for p in range(1, 65) for lane in range(8) for d in ("TX", "RX")}
    require(
        len(data["pairs"]) == len(expected)
        and {(p["port"], p["lane"], p["dir"]) for p in data["pairs"]} == expected,
        "lane coverage",
    )
    returns = {v["id"]: v for v in data["returns"]}
    require(len(returns) == len(data["returns"]) == 4096, "duplicated return")
    used, features, skews = set(), [], []
    for pair in data["pairs"]:
        z = pair["layer"]
        port = pair["port"]
        stem = f"P{port:02}_L{pair['lane']}_{pair['dir']}"
        require(
            pair["id"] == stem
            and 1 < z < 44
            and pair["connector"] == f"J{(port - 1) // 4 + 1:02}"
            and pair["asic_boundary"] == "ASIC_" + "NESW"[(port - 1) // 16]
            and pair["card"] == ("A" if port <= 32 else "B"),
            f"{stem}: interface",
        )
        require(
            pair["refs"] == [z - 1, z + 1]
            and layers[z - 1]["refs"] == pair["refs"]
            and layers[z - 1]["kind"] == "signal"
            and all(
                layers[h - 1]["kind"] == "gnd" and layers[h - 1]["net"] == "GND" for h in pair["refs"]
            ),
            f"{stem}: broken reference",
        )
        lp, ln = (check_trace(pair[k], stem + "_" + k, z, layers, returns, used, features) for k in "PN")
        skews.append(abs(lp - ln))
    for v in returns.values():
        require(
            v["net"] == "GND"
            and v["kind"] == "return"
            and (v["start"], v["end"]) == (1, 44)
            and v["diameter"] == 0.7
            and v["drill"] == 0.4,
            "return via",
        )
        features.append(("GND", 0, xy(v), xy(v), v["diameter"] / 2))
    for h in data["holes"]:
        require(h["kind"] == "NPTH" and h["clearance"] >= 1.0, "mounting clearance")
        features.append((h["id"], 0, xy(h), xy(h), h["diameter"] / 2, h["clearance"]))
    checker = Clearance()
    for f in features:
        checker.insert(*f)
    # Ground cutouts are constructed separately by layout.route. Account for
    # their nominal radial allowance without claiming to solve a poured plane.
    plane, signal = min(
        ((v["antipad"] - v["diameter"]) / 2, v["id"])
        for pair in data["pairs"]
        for sign in ("P", "N")
        for v in pair[sign]["vias"]
    )
    require(plane + EPS >= GAP, "via plane clearance")
    nearest = (
        dict(kind="via_plane_clearance", signal_via=signal)
        if plane <= checker.minimum
        else dict(kind="discrete", objects=checker.nearest)
    )
    return dict(
        pairs=len(skews),
        conductors=len(skews) * 2,
        transitions=len(used),
        returns=len(returns),
        mounting=len(data["holes"]),
        minimum_gap_mm=round(min(checker.minimum, plane), 6),
        discrete_gap_mm=round(checker.minimum, 6),
        discrete_nearest=checker.nearest,
        via_plane_clearance_mm=round(plane, 6),
        nearest=nearest,
        max_geometric_skew_mm=round(max(skews), 6),
        scope="proxy discrete objects and nominal signal via antipads",
        release="BLOCKED",
    )
