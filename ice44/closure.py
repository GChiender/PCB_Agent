"""Verify R5 to R6 topology and every high-speed contact against the independent ledger."""

import argparse
from collections import Counter
from contextlib import closing
from pathlib import Path
import sqlite3

from . import ledger, reference as ref, trace
from .compare import save
from .geometry import require


def require_path(path, z, a, b):
    require(
        len(path) == 4
        and path[0][0].startswith("P")
        and path[-1][2].startswith("P")
        and path[1][2].startswith("W")
        and [x[1] for x in path] == [1, z, z, 1]
        and path[0][2] == path[1][0] == "V" + str(a)
        and path[1][2] == path[2][0]
        and path[2][2] == path[3][0] == "V" + str(b)
        and a != b,
        "incorrect pad-via-trace path",
    )


def signal_paths(db):
    layers = Counter()
    pins = set()
    nets = set()
    for label, net, asic, contact, z, via_a, via_b in db.execute(
        "SELECT label,net,asic,contact,layer,via_a,via_b FROM layout.route"
    ):
        u, n = trace.pin(db, asic)
        v, m = trace.pin(db, contact)
        require(
            n == m == str(net)
            and db.execute("SELECT name FROM main.nets WHERE id=?", (n,)).fetchone() == (label,),
            "pin or net not aligned",
        )
        nodes = {k: (a, b) for k, a, b in db.execute("SELECT k,first,last FROM node WHERE net=?", (n,))}
        edges = db.execute("SELECT a,b,layer FROM node JOIN joins ON k=a WHERE net=?", (n,))
        require_path(trace.witness(nodes, edges, u, v), z, via_a, via_b)
        layers[z] += 1
        pins.update((u, v))
        nets.add(label)
    require(
        len(pins) == 4096 and nets == ref.expected() and layers == {k: 256 for k in ref.TX + ref.RX},
        "incomplete path coverage",
    )
    return layers, pins, nets


def compare(mesh5, mesh6, index5, index6):
    with closing(sqlite3.connect(trace.checked(mesh6, 6), uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("ATTACH DATABASE ? AS prior", (trace.checked(mesh5, 5),))
        db.execute("ATTACH DATABASE ? AS base", (ledger.registered(index5, "R3F")[1],))
        db.execute("ATTACH DATABASE ? AS layout", (ledger.registered(index6, "R6")[1],))
        for table in ("node", "joins", "foreign_overlap", "nets"):
            for a, b in (("main", "prior"), ("prior", "main")):
                require(
                    not db.execute(
                        f"SELECT * FROM {a}.{table} EXCEPT SELECT * FROM {b}.{table} LIMIT 1"
                    ).fetchall(),
                    "changed contact relation " + table,
                )
        require(
            db.execute("SELECT COUNT(*) FROM joins").fetchone()[0] == 866607
            and not db.execute("SELECT * FROM foreign_overlap LIMIT 1").fetchall(),
            "contact counts",
        )
        changed = [
            name
            for (name,) in db.execute(
                "SELECT label FROM (SELECT * FROM base.route EXCEPT SELECT * FROM layout.route) ORDER BY label"
            )
        ]
        require(changed == ["TSC05_TD1N", "TSC05_TD1P"], "wrong pair edits")
        for a, b in (("base", "layout"), ("layout", "base")):
            delta = set(
                n
                for (n,) in db.execute(
                    f"SELECT DISTINCT label FROM (SELECT * FROM {a}.guided EXCEPT SELECT * FROM {b}.guided)"
                )
            )
            require(delta == set(changed), "unrelated trace edits")
        layers, pins, nets = signal_paths(db)
    return dict(
        model="S44-R6",
        unchanged_touches=866607,
        changed=changed,
        paths=len(nets),
        pins=len(pins),
        layers=dict(layers),
        release="BLOCKED",
        sources={
            n: ref.digest(path)
            for n, path in [
                ("mesh5", mesh5),
                ("mesh6", mesh6),
                ("original_guided", index5),
                ("repaired", index6),
            ]
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("mesh5", "mesh6", "index5", "index6", "dest"):
        p.add_argument(k, type=Path)
    args = vars(p.parse_args())
    dest = args.pop("dest")
    save(dest, compare(**args))
