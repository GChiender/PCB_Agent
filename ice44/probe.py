"""Exhaustively exercise the registered S44-R12 object index without exporting the artwork."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from . import catalog, reference as ref
from .compare import save
from .geometry import require

GROUPS = {
    "segments": "SELECT DISTINCT 'SEG-'||segment FROM parent",
    "native": """SELECT 'ID-'||obj FROM parent UNION SELECT 'ID-'||obj FROM added
                  UNION SELECT 'ID-'||id FROM object""",
    "reports": "SELECT 'DRC-'||uid FROM finding",
    "extra": "SELECT 'BD-'||id FROM projection",
    "retired": "SELECT 'DOT-'||dot FROM retired",
    "hole_web": "SELECT k FROM web",
    "core": "SELECT k FROM supply",
    "pairs": "SELECT pair FROM pair_delta",
    "layers": "SELECT 'CU-'||layer FROM density",
    "cells": """WITH RECURSIVE x(a) AS (SELECT 1 UNION ALL SELECT a+1 FROM x WHERE a<37),
             y(b) AS (SELECT 1 UNION ALL SELECT b+1 FROM y WHERE b<27)
             SELECT 'CU-'||layer||'.'||a||'.'||b FROM density,x,y""",
    "network": "SELECT name FROM network",
    "terminal": "SELECT label FROM legend",
    "physical": "SELECT k FROM body",
}


def run_group(db, name, sql):
    seen = set()
    for (key,) in db.execute(sql):
        require(key not in seen, "duplicate key")
        seen.add(key)
        result = catalog.resolve(db, key)
        require(result["key"] == key and result["release"] == "BLOCKED", "incorrect key")
        if name == "network":
            pins = db.execute("SELECT count(*) FROM legend WHERE wire=?", (key,)).fetchone()[0]
            require(pins == len(result["contacts"]) + result["contacts_omitted"], "wrong pin count")
        elif name == "terminal":
            require(
                result["pin"]["label"] == key and result["network"]["name"] == result["pin"]["wire"],
                "wrong terminal",
            )
        elif name == "physical":
            require(
                result["body"]["k"] == key and result["network"]["id"] == result["body"]["net"],
                "wrong copper",
            )
        elif name == "reports":
            require(
                len(result["elements"]) == 2 and len({o["k"] for o in result["elements"]}) == 2,
                "unbound report",
            )
        elif name == "segments":
            require(all(r["segment"] == int(key[4:]) for r in result["parent"]), "wrong original")
        elif name == "cells":
            require(0 <= result["tile_pct"] <= 100, "nonphysical cell")
        if "examples" in result:
            require(
                result["examples_omitted"] >= 0
                and result["examples_omitted"] + len(result["examples"]) == result["issues"],
                "wrong count",
            )
    require(seen, "empty group")
    return len(seen)


def audit(path):
    sig = ref.digest(path)
    registered = catalog.evidence("catalog12")
    require(sig == registered["sha256"], "unregistered study database")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.row_factory = sqlite3.Row
        expected = catalog.evidence("model12")["source"]
        require(dict(db.execute("SELECT * FROM meta"))["R12"] == expected, "wrong revision")
        counts = {}
        for name, sql in GROUPS.items():
            counts[name] = run_group(db, name, sql)
            print(name, counts[name], flush=True)
        tall = db.execute("""SELECT count(*),max(n),sum(n-50)
              FROM (SELECT segment,count(*) AS n FROM parent GROUP BY segment HAVING count(*)>50)""").fetchone()
    require(ref.digest(path) == sig, "changed while testing")
    return dict(
        source=expected,
        index=sig,
        groups=counts,
        total=sum(counts.values()),
        longer_than_50=tall[0],
        largest=tall[1],
        past_preview=tall[2],
        release="BLOCKED",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("index", type=Path)
    p.add_argument("report", type=Path)
    args = p.parse_args()
    save(args.report, audit(args.index))
