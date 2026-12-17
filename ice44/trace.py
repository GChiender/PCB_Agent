"""Layer-by-layer geometric witnesses. No current or high-frequency model."""

import argparse
from collections import defaultdict, deque
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from . import ledger, reference as ref
from .geometry import require


def pin(db, label):
    key = label.strip().upper()
    require(re.fullmatch(r"[A-Z][A-Z0-9_]*\.[A-Z0-9_]+", key), "exact refdes.pin required")
    rows = db.execute("SELECT k,net FROM node WHERE pin=?", (key,)).fetchall()
    require(len(rows) == 1, "unresolved or ambiguous terminal")
    return rows[0]


def witness(nodes, edges, start, goal):
    """BFS on witnessed touch events. Within an object there is no length metric."""
    require(start != goal and start in nodes and goal in nodes, "missing or repeated terminal")
    graph = defaultdict(list)
    for a, b, z in edges:
        require(
            a in nodes
            and b in nodes
            and a != b
            and all(1 <= nodes[k][0] <= z <= nodes[k][1] <= 44 for k in (a, b)),
            "invalid join on layer " + str(z),
        )
        graph[a].append((z, b))
        graph[b].append((z, a))
    seen = {start: None}
    queue = deque([start])
    while queue and goal not in seen:
        a = queue.popleft()
        for z, b in sorted(graph[a]):
            if b not in seen:
                seen[b] = (a, z)
                queue.append(b)
    require(goal in seen, "no electrical path shown in this geometry")
    result = []
    end = goal
    while end != start:
        a, z = seen[end]
        result.append((a, z, end))
        end = a
    return result[::-1]


LATER = {7: "stitch", 8: "pcicheck", 9: "wcheck", 10: "balanced", 11: "finalcheck", 12: "ringcheck"}


def report_file(revision, profile=False):
    if revision in LATER:
        name = LATER[revision] + ("-profile" if profile else "")
    else:
        require(revision in (4, 5, 6) and not profile, "unknown revision")
        name = f"continuity{revision}"
    return ref.HERE / "evidence" / (name + ".json")


def record(revision, profile=False):
    return ledger.read(report_file(revision, profile))


def version(sha):
    for rev in (6, 5, *LATER):
        for profile in (False, True) if rev in LATER else (False,):
            if report_file(rev, profile).is_file() and record(rev, profile)["graph"] == sha:
                return rev, profile
    raise ValueError("wrong contact graph")


def checked(path, revision, profile=False):
    expected = record(revision, profile)
    require(
        ref.digest(path) == expected["graph"] and expected["model"] == "S44-R" + str(revision),
        "unknown or modified contact database",
    )
    return path.resolve().as_uri() + "?mode=ro&immutable=1"


def style(rev, profile):
    if rev == 12:
        return "no lateral tap on ringless layers"
    return "layer profile" if profile else "uniform"


def find(path, a, b):
    rev, profile = version(ref.digest(path))
    with closing(sqlite3.connect(checked(path, rev, profile), uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        u, n = pin(db, a)
        v, m = pin(db, b)
        require(n == m, "terminals are on different nets")
        name, pins, groups, others = db.execute(
            "SELECT name,pins,groups_with_pins,other FROM nets WHERE id=?", (n,)
        ).fetchone()
        require(name and groups == 1 and not others, "incomplete geometry")
        nodes = {
            k: (first, last)
            for k, first, last in db.execute("SELECT k,first,last FROM node WHERE net=?", (n,))
        }
        edges = db.execute("SELECT a,b,layer FROM node JOIN joins ON k=a WHERE net=?", (n,))
        proof = witness(nodes, edges, u, v)
    return dict(
        model=f"S44-R{rev}",
        net=name,
        via_faces=style(rev, profile),
        from_pin=a.strip().upper(),
        to_pin=b.strip().upper(),
        pins=pins,
        touches=[dict(a=i, layer=z, b=j) for i, z, j in proof],
        coverage="geometric witness only",
        release="BLOCKED",
    )


def compare(old, new):
    """Compare actual touch triples, not just totals or connected component counts."""
    with closing(sqlite3.connect(checked(new, 5), uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("ATTACH DATABASE ? AS old", (checked(old, 4),))

        def scalar(q):
            return db.execute(q).fetchone()[0]

        joins = scalar("SELECT COUNT(*) FROM joins")
        equal = scalar("""SELECT COUNT(*) FROM joins j JOIN old.joins b ON j.rowid=b.rowid
                        WHERE j.a=b.a AND j.b=b.b AND j.layer=b.layer""")
        require(
            joins == equal == scalar("SELECT COUNT(*) FROM old.joins") == 866607,
            "physical adjacency changed",
        )
        stable = scalar("""SELECT COUNT(*) FROM node n JOIN old.node o ON o.k=n.k
                         WHERE n.net=o.net AND n.first=o.first AND n.last=o.last
                           AND n.pin IS o.pin AND n.root=o.root""")
        require(
            stable == scalar("SELECT COUNT(*) FROM node")
            and scalar("SELECT COUNT(*) FROM old.node") - stable == 21675,
            "island or connectivity change",
        )
        require(
            scalar("SELECT COUNT(*) FROM nets WHERE name<>'' AND (other>0 OR groups_with_pins<>1)") == 0
            and scalar("SELECT COUNT(*) FROM foreign_overlap") == 0,
            "unresolved named net",
        )
        collisions = db.execute("""SELECT layer,x.name,y.name,COALESCE(b.pin,b.k) FROM old.foreign_overlap f
             JOIN old.node a ON a.k=f.a JOIN old.node b ON b.k=f.b JOIN old.nets x ON x.id=a.net
             JOIN old.nets y ON y.id=b.net ORDER BY layer,a.k,b.k""").fetchall()
        require(len(collisions) == 18, "missing prior findings")
        return dict(
            unchanged_touches=equal,
            retained_nodes=stable,
            initial_conflicts=collisions,
            geometric_conflicts=0,
            isolated_named_groups=0,
            unresolved_anonymous_groups=scalar("SELECT SUM(other) FROM nets WHERE name=''"),
            release="BLOCKED",
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("a")
    p.add_argument("b")
    print(json.dumps(find(**vars(p.parse_args())), indent=2))
