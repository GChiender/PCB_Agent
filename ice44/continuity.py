"""Contact graph on the 44-layer context. Geometry only, never a fabrication check.

Each pad, via, unbroken trace or connected copper region is a vertex. A projected
overlap creates an edge only inside the two objects' real layer ranges, and only
between objects assigned to the same net. Keep foreign overlaps for review.
"""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from itertools import groupby
from pathlib import Path
import sqlite3

from . import assembly, ledger, planes, reference as ref
from .compare import rows, save, segments
from .geometry import require
from .trunk import section


class Mesh:
    def __init__(self, names):
        self.names = names
        self.members = {}
        self.faces = defaultdict(list)
        self.parent = {}
        self.bridges = []
        self.conflicts = []

    def add(self, key, net, start, stop, shape, pin=None, sides=None):
        require(
            1 <= start <= stop <= 44
            and (start == stop or key[0] in "PV")
            and key not in self.members
            and net in self.names
            and not shape.is_empty
            and shape.is_valid
            and shape.geom_type == "Polygon"
            and shape.area > 0,
            "duplicate, split or invalid object " + key,
        )
        self.members[key] = (net, start, stop, pin)
        self.parent[key] = key
        if sides:
            require(
                start == 1
                and stop == 44
                and key.startswith("P")
                and len(sides) == 2
                and all(a.is_valid and a.area > 0 for a in sides),
                "outer drill lands",
            )
        for z in range(start, stop + 1):
            current = sides[(z == 44)] if sides and z in (1, 44) else shape
            self.faces[z].append((key, current))

    def find(self, key):
        while self.parent[key] != key:
            self.parent[key] = self.parent[self.parent[key]]
            key = self.parent[key]
        return key

    def link(self, x, y, z):
        if self.members[x][0] != self.members[y][0]:
            self.conflicts.append((x, y, z))
            return
        a, b = self.find(x), self.find(y)
        self.parent[max(a, b)] = min(a, b)
        self.bridges.append((x, y, z))

    def solve(self, verbose=False):
        import shapely as sh

        for z, records in sorted(self.faces.items()):
            # Intersect every pair once. Query large planes as the prepared
            # operand, avoiding repeated point-in-polygon on 100k-vertex rings.
            small = [p for p in records if not p[0].startswith("A")]
            large = [p for p in records if p[0].startswith("A")]

            def pairs(left, right, unique):
                if not left or not right:
                    return
                tree = sh.STRtree([g for k, g in right])
                ia, ib = tree.query([g for k, g in left], predicate="intersects")
                for i, j in zip(ia.tolist(), ib.tolist()):
                    if not unique or i < j:
                        self.link(left[i][0], right[j][0], z)

            pairs(small, small, True)
            pairs(large, large, True)
            pairs(large, small, False)
            if verbose:
                print(z, len(records), len(self.bridges), len(self.conflicts), flush=True)
        self.bridges.sort()
        self.conflicts.sort()

    def nets(self):
        roots = defaultdict(set)
        pads = defaultdict(set)
        terminals = Counter()
        for key, (net, _, __, pin) in self.members.items():
            root = self.find(key)
            roots[net].add(root)
            if pin:
                pads[net].add(root)
                terminals[net] += 1
        return {
            net: dict(
                name=self.names[net],
                pins=terminals[net],
                pin_groups=len(pads[net]),
                islands_without_pins=len(rr - pads[net]),
            )
            for net, rr in roots.items()
        }


def paths(portions):
    """No implicit joints. Group consecutive centre-line sections of equal width."""
    import shapely as sh

    geometry = []
    end = None
    for width, run in groupby(portions, key=lambda p: p[1]):
        line = []
        for points, _ in run:
            require(
                len(points) >= 2 and width > 0 and (end is None or tuple(points[0]) == end),
                "broken chain",
            )
            line.extend(points[:-1])
            end = tuple(points[-1])
        line.append(end)
        geometry.append(sh.LineString(line).buffer(width / 2, quad_segs=16))
    require(geometry, "empty chain")
    return sh.union_all(geometry) if len(geometry) > 1 else geometry[0]


def land(point, angle, profile):
    import shapely as sh
    from shapely.affinity import rotate

    x, y = [round(v * ref.UNIT, 6) for v in point]
    kind, w, h = profile[-3:]
    a, b = w * ref.UNIT / 2, h * ref.UNIT / 2
    # Match Context's round slot proxies and rectangular custom pad envelopes.
    if kind == 2 or profile[2]:
        return sh.Point(x, y).buffer(a, quad_segs=16)
    require(kind in (5, 6, 22), "unknown contact type")
    return rotate(sh.box(x - a, y - b, x + a, y + b), angle * 0.001, origin=(x, y))


def read(verified, guide, model=None):
    import shapely as sh

    ref.checked_tables(verified)
    ledger.guide_check(guide)
    folder = verified / "tables"
    mesh = Mesh(dict(rows(folder, "nets")))
    for k, part, n, label, centre, side, angle, profile, *_ in assembly.pins(folder):
        if n == "0":
            continue
        top, bot = (1, 44) if profile[2] else (44, 44) if side else (1, 1)
        if model:
            model.mesh_pin(mesh, k, n, top, bot, centre, side, angle, profile, label)
        else:
            mesh.add("P" + k, n, top, bot, land(centre, angle, profile), label)
    for k, n, x, y, a, b, d, w, *_ in assembly.holes(folder):
        disk = sh.Point(x * ref.UNIT, y * ref.UNIT).buffer(w * ref.UNIT / 2, quad_segs=16)
        mesh.add("V" + k, n, a, b, disk)
    guided = ledger.read(guide / "trunks.json")
    for k, group in groupby(segments(folder), key=lambda r: r[0]):
        chain = list(group)
        net = str(chain[0][1])
        name = mesh.names[net]
        z = chain[0][3] + 1
        require(all(r[:4] == chain[0][:4] for r in chain), "layer or net changes within a trace")
        route = guided.pop(name) if name in guided else [section(r) for r in chain]
        mesh.add("W" + str(k), net, z, z, paths(route))
    require(not guided, "unaccounted guided route")
    for z, k, n, area, step in model.sheets() if model else planes.artwork(folder):
        mesh.add("A" + str(k), str(n), z, z, area)
    require(
        Counter(k[0] for k in mesh.members)
        == dict(P=34292, V=55673, W=12115, A=model.bodies if model else 7990),
        "incomplete copper interpretation",
    )
    return mesh


def summary(mesh):
    nets = mesh.nets()
    named = {v["name"]: v for v in nets.values() if v["name"]}
    require(
        len(named) == 5182
        and all(t["pins"] >= 2 for t in named.values())
        and all(named[k]["pins"] == 2 for k in ref.expected()),
        "lost terminals",
    )
    high = {name for name in ref.expected() if named[name]["pin_groups"] == 1}
    split = sorted(k for k, v in named.items() if v["pin_groups"] != 1)
    foreign = Counter("".join(sorted([x[0], y[0]])) for x, y, z in mesh.conflicts)
    affected = {mesh.names[mesh.members[k][0]] for x, y, z in mesh.conflicts for k in (x, y)}
    return dict(
        named=len(named),
        joined=len(named) - len(split),
        split=len(split),
        tsc_joined=len(high),
        tsc_foreign=len(affected & ref.expected()),
        single_contact_unnamed=sum(not t["name"] and t["pins"] == 1 for t in nets.values()),
        uncontacted_groups=sum(v["islands_without_pins"] for v in nets.values()),
        layers=len(mesh.faces),
        objects=dict(Counter(k[0] for k in mesh.members)),
        contacts=len(mesh.bridges),
        foreign_overlaps=dict(foreign),
        foreign_objects_by_net=len(affected - {""}),
        release="BLOCKED",
        electrical_signoff=False,
    )


def export(mesh, dest, candidate=False, corrected=False):
    """Private adjacency and component IDs. Retain a witness for every bridge."""
    with closing(sqlite3.connect(dest)) as db:
        with db:
            db.executescript("""
                CREATE TABLE node(k TEXT PRIMARY KEY,net TEXT,first INTEGER,last INTEGER,pin TEXT,root TEXT);
                CREATE TABLE nets(id TEXT PRIMARY KEY,name TEXT,pins INTEGER,groups_with_pins INTEGER,other INTEGER);
                CREATE TABLE joins(a TEXT,b TEXT,layer INTEGER);
                CREATE TABLE foreign_overlap(a TEXT,b TEXT,layer INTEGER);
                CREATE TABLE sources(name TEXT PRIMARY KEY,sha TEXT);
            """)
            db.executemany(
                "INSERT INTO node VALUES (?,?,?,?,?,?)",
                ((k, *v, mesh.find(k)) for k, v in mesh.members.items()),
            )
            db.executemany(
                "INSERT INTO nets VALUES (?,?,?,?,?)",
                (
                    (k, v["name"], v["pins"], v["pin_groups"], v["islands_without_pins"])
                    for k, v in mesh.nets().items()
                ),
            )
            db.executemany("INSERT INTO joins VALUES (?,?,?)", mesh.bridges)
            db.executemany("INSERT INTO foreign_overlap VALUES (?,?,?)", mesh.conflicts)
            db.executemany(
                "INSERT INTO sources VALUES (?,?)",
                (
                    (n, ref.digest(ref.HERE / "evidence" / n))
                    for n in (
                        (
                            "revision.json",
                            "surfaces.json",
                            "tables.json",
                            ("repair.json" if corrected else "guided.json"),
                        )
                        if candidate
                        else ("context.json", "tables.json", "guided.json")
                    )
                ),
            )
            db.execute("CREATE INDEX by_net ON node(net)")
            db.execute("CREATE INDEX by_label ON node(pin)")
            db.execute("CREATE INDEX from_a ON joins(a)")
            db.execute("CREATE INDEX from_b ON joins(b)")
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "damaged graph")


def build(verified, guide, output):
    mesh = read(verified, guide)
    mesh.solve(verbose=True)
    data = summary(mesh)
    output.mkdir()
    dest = output / "contacts.sqlite"
    export(mesh, dest)
    data["graph"] = ref.digest(dest)
    data["context"] = ledger.read(ref.HERE / "evidence/context.json")["source"]
    save(output / "continuity.json", data)
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("verified", "guide", "output"):
        p.add_argument(k, type=Path)
    print(build(**vars(p.parse_args())))
