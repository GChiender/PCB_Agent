"""Local rebuild of the private, immutable per-net and page index. Never for blind input."""

import argparse
from contextlib import closing
from itertools import pairwise
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from . import assembly, reference as ref, redraw
from .compare import rows
from .trunk import stretch
from .geometry import require

TALK = "864932c076c4c3bbc9298b9c64e504c3315106baa752782a50f6e5e859e56a8d"
TAG = "IceCube-B0001-05/R3F/1"
# These retain the raw integer BRD coordinates, zero-based layer fields and object IDs.
RAW = {
    "layers": "idx name$",
    "charts": "chart x y detail$",
    "nets": "id name$",
    "components": "id refdes$ x y turn side footprint$ mask flag",
    "pads": "id template$ layers drill t0 w0 h0 t14 w14 h14 t16 w16 h16 t23 w23 h23",
    "pins": "id part net label$ x1 y1 x2 y2 flags",
    "poses": "pin x y turn mask dx dy",
    "vias": "id net x y kind flags template$ span wrapper drill",
    **{
        name: "body net subtype layer segment width x1 y1 x2 y2 dir cx# cy# radius#"
        for name in ("regions", "cutouts", "traces", "edges")
    },
}


def read(path):
    return json.loads(path.read_bytes())


def version(rev):
    require(rev in ("R3F", "R6"), "unknown route version")
    return (
        (TAG, "guided.json", 659984)
        if rev == "R3F"
        else ("IceCube-B0001-05/R6/1", "repair.json", 660076)
    )


def guide_check(folder):
    if (folder / "repair.json").exists():
        expected = read(ref.HERE / "evidence/repair.json")
        require(read(folder / "repair.json") == expected, "changed repair record")
        for name in ("trunks.json", "runs.json", "rejects.json", "geometry.json"):
            require(ref.digest(folder / name) == expected["evidence"][name], "incorrect R6 " + name)
        return "R6"
    evidence = read(ref.HERE / "evidence/guided.json")["evidence"]
    for name in ("trunks.json", "runs.json", "rejects.json", "S44-R3.lht"):
        require(ref.digest(folder / name) == evidence[name], "guided file not verified: " + name)
    return "R3F"


def pair(table, key):
    p, n = table[key + "P"], table[key + "N"]
    require(
        p["function"][:-1] == n["function"][:-1]
        and {x["function"][-1] for x in (p, n)} == {"P", "N"}
        and len(set(p["pads"] + n["pads"])) == 4
        and p["layer"] == n["layer"]
        and p["pads"][1].split(".")[0] == n["pads"][1].split(".")[0],
        "polarity or endpoints",
    )
    return p, n


def lookup(db, tag):
    key = tag.strip().upper()
    require(
        re.fullmatch(r"TSC\d\d_[RT]D[0-7][PN]?|(?:U1|J\d+)\.[A-Z]{1,2}\d+", key),
        "exact TSC or terminal required",
    )
    items = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM route WHERE label IN (?,?,?) OR asic=? OR contact=? ORDER BY label DESC",
            (key, key + "P", key + "N", key, key),
        )
    ]
    require(bool(items), "no exact match")
    return items


def raw_index(db, folder):
    stat = {}

    def column(token):
        return token.rstrip("$#") + " " + {"$": "TEXT", "#": "REAL"}.get(token[-1], "INTEGER")

    for name, spec in RAW.items():
        fields = spec.split()
        db.execute("CREATE TABLE " + name + "(" + ",".join(map(column, fields)) + ")")
        count = db.executemany(
            "INSERT INTO " + name + " VALUES (" + ",".join("?" for _ in fields) + ")", rows(folder, name)
        ).rowcount
        stat[name] = count
    for name, key in [
        ("nets", "name"),
        ("nets", "id"),
        ("components", "refdes"),
        ("components", "id"),
        ("pins", "net"),
        ("pins", "label"),
        ("pins", "part"),
        ("vias", "net"),
        ("vias", "id"),
        ("regions", "net"),
        ("cutouts", "subtype"),
        ("traces", "net"),
        ("edges", "body"),
        ("poses", "pin"),
        ("pads", "id"),
    ]:
        db.execute(f"CREATE INDEX {name}_{key} ON {name}({key})")
    db.execute("CREATE TABLE via_span(id INTEGER PRIMARY KEY, first_layer INTEGER, last_layer INTEGER)")
    db.executemany(
        "INSERT INTO via_span VALUES (?,?,?)",
        ((k, a, b) for k, _, x, y, a, b, *rest in assembly.holes(folder)),
    )
    db.execute(
        "CREATE TABLE pin_xy(id INTEGER PRIMARY KEY,x_mm REAL,y_mm REAL,angle_deg REAL,side INTEGER)"
    )
    db.executemany(
        "INSERT INTO pin_xy VALUES (?,?,?,?,?)",
        (
            (k, round(t[0] * ref.UNIT, 6), round(t[1] * ref.UNIT, 6), angle * 0.001, side)
            for k, part, net, tag, t, side, angle, *_ in assembly.pins(folder)
        ),
    )
    return stat


def board_index(db, verified, guide):
    table = read(verified / "tsc.json")
    runs, paths = [read(guide / f) for f in ("runs.json", "trunks.json")]
    returns = redraw.locate_returns(verified / "tables", table)
    matched = {r["launch"]: (key, round(r["d"], 6)) for key, r in returns.items()}
    db.execute("""CREATE TABLE route(label TEXT PRIMARY KEY, net INTEGER UNIQUE, layer INTEGER,
      asic TEXT UNIQUE, contact TEXT UNIQUE, function TEXT UNIQUE, asic_page INTEGER, contact_page INTEGER,
      harness TEXT, source_mm REAL, final_mm REAL, new_mm REAL, mate TEXT, swapped_label INTEGER,
      via_a INTEGER, via_b INTEGER, sg_a INTEGER, sg_b INTEGER, sg_a_mm REAL, sg_b_mm REAL,
      FOREIGN KEY (mate) REFERENCES route(label) DEFERRABLE INITIALLY DEFERRED)""")
    db.execute("""CREATE TABLE guided(label TEXT, seq INTEGER, part TEXT,
       width_mm REAL,x1_mm REAL,y1_mm REAL,x2_mm REAL,y2_mm REAL,PRIMARY KEY(label,seq),
       FOREIGN KEY (label) REFERENCES route(label)) WITHOUT ROWID""")
    for key, run in sorted(runs.items()):
        for j, record in enumerate(pair(table, key)):
            name = key + "PN"[j]
            path = paths[name]
            mid = run["starts"][j] + 1
            launches = [
                next(v[0] for v in record["vias"] if p[4] <= v[2] <= p[6] and p[5] <= v[3] <= p[7])
                for label in record["pads"]
                for p in record["pins"]
                if p[3] == label
            ]
            (sg1, d1), (sg2, d2) = [matched[v] for v in launches]
            v = (
                name,
                record["lines"][0][1],
                record["layer"],
                *record["pads"],
                record["function"],
                *record["sheets"],
                record["harness"],
                round(record["length_mm"], 6),
                round(sum(stretch(pts) for pts, w in path), 6),
                round(stretch(path[mid][0]), 6),
                key + "NP"[j],
                int(record["function"][-1] != name[-1]),
                *launches,
                sg1,
                sg2,
                d1,
                d2,
            )
            db.execute("INSERT INTO route VALUES (" + ",".join("?" for _ in v) + ")", v)
            seq = 0
            for i, (pts, width) in enumerate(path):
                db.executemany(
                    "INSERT INTO guided VALUES (?,?,?,?,?,?,?,?)",
                    (
                        (name, seq + k, "fit" if i == mid else "kept", round(width, 6), *a, *b)
                        for k, (a, b) in enumerate(pairwise(pts))
                    ),
                )
                seq += len(pts) - 1
    bom = read(verified / "bom-details.json")
    db.execute("CREATE TABLE bom(refdes TEXT PRIMARY KEY, rev07 TEXT, rev08 TEXT)")
    db.executemany(
        "INSERT INTO bom VALUES (?,?,?)",
        (
            (k, bom["first"].get(k), bom["second"].get(k))
            for k in sorted(set(bom["first"]) | set(bom["second"]))
        ),
    )
    db.execute("CREATE TABLE harness(name TEXT PRIMARY KEY, owner TEXT, source_row INTEGER)")
    db.executemany(
        "INSERT INTO harness VALUES (?,?,?)",
        ((k, v["owner"], v["row"]) for k, v in bom["assembly_cables"].items()),
    )
    db.execute("CREATE TABLE fixing(refdes TEXT PRIMARY KEY,x_mm REAL,y_mm REAL,radius_mm REAL)")
    db.executemany(
        "INSERT INTO fixing VALUES (?,?,?,?)",
        ((k, *v) for k, v in read(verified / "mechanical.json")["ME_by_ref"].items()),
    )


def validate(db, line_count=659984):
    def scalar(q):
        return db.execute(q).fetchone()[0]

    require(
        scalar("PRAGMA quick_check") == "ok" and not db.execute("PRAGMA foreign_key_check").fetchall(),
        "invalid SQLite",
    )
    require(
        scalar(
            "SELECT COUNT(*) FROM route r JOIN pins p ON (r.net=p.net AND p.label IN (r.asic,r.contact))"
        )
        == 4096,
        "BRD vs ledger endpoints",
    )
    require(
        scalar(
            "SELECT COUNT(*) FROM route r JOIN route m ON r.mate=m.label WHERE m.mate=r.label AND r.layer=m.layer"
        )
        == 2048,
        "pair join",
    )
    require(
        scalar(
            "SELECT COUNT(*) FROM route r JOIN via_span v ON v.id IN (r.via_a,r.via_b,r.sg_a,r.sg_b) "
            "WHERE v.first_layer=1 AND v.last_layer=26"
        )
        == 8192,
        "launch hole join",
    )
    require(
        scalar(
            'SELECT COUNT(*) FROM route r JOIN pages p ON p.doc="icesmb.pdf" '
            "AND p.page IN (r.asic_page,r.contact_page) WHERE instr(p.body,r.label)>0"
        )
        == 4096,
        "schematic citations",
    )
    for table, want in dict(
        guided=line_count,
        route=2048,
        pin_xy=34445,
        via_span=55673,
        bom=7241,
        harness=8,
        fixing=90,
        pages=228,
    ).items():
        require(scalar("SELECT COUNT(*) FROM " + table) == want, "missing " + table)
    return True


def build(verified, guide, sources, talk, dest):
    manifest = ref.checked_tables(verified)
    tag, report, line_count = version(guide_check(guide))
    ref.sources(sources)
    require(ref.digest(talk) == TALK, "wrong slide deck")
    if dest.exists():
        raise FileExistsError(dest)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        path = Path(tmp) / "SMB.sqlite"
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("BEGIN")
            raw = raw_index(db, verified / "tables")
            board_index(db, verified, guide)
            db.execute("CREATE VIRTUAL TABLE pages USING fts5(doc UNINDEXED,page UNINDEXED,body)")
            for doc in ("ice.pdf", "icesmb.pdf", "assembly.pdf", "ice-talk.pdf"):
                text = ref.pdf_text(talk if doc == "ice-talk.pdf" else sources / doc)
                db.executemany(
                    "INSERT INTO pages VALUES (?,?,?)", ((doc, i, p) for i, p in enumerate(text, 1))
                )
            db.execute("CREATE TABLE provenance(name TEXT PRIMARY KEY,value TEXT)")
            meta = dict(
                version=tag,
                tables=ref.digest(ref.HERE / "evidence/tables.json"),
                talk=TALK,
                guided=ref.digest(ref.HERE / "evidence" / report),
                **manifest,
            )
            db.executemany("INSERT INTO provenance VALUES (?,?)", meta.items())
            db.commit()
            validate(db, line_count)
        os.link(path, dest)
    return dict(
        tag=tag,
        raw=raw,
        guided=line_count,
        pages=228,
        reviewed_contacts=4096,
        bytes=dest.stat().st_size,
        sha256=ref.digest(dest),
    )


def registered(path, revision=None):
    signature = ref.digest(path)
    for rev, name in (("R6", "ledger6"), ("R3F", "ledger")):
        if revision is None or rev == revision:
            if signature == read(ref.HERE / "evidence" / (name + ".json"))["sha256"]:
                return rev, path.resolve().as_uri() + "?mode=ro&immutable=1"
    raise ValueError("unregistered ledger")


def net(path, tag):
    rev, uri = registered(path)
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.row_factory = sqlite3.Row
        meta = dict(db.execute("SELECT name,value FROM provenance"))
        board_tag, report, _ = version(rev)
        require(
            meta["version"] == board_tag
            and meta["talk"] == TALK
            and meta["tables"] == ref.digest(ref.HERE / "evidence/tables.json")
            and meta["guided"] == ref.digest(ref.HERE / "evidence" / report),
            "wrong ledger revision",
        )
        return lookup(db, tag)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    b = sub.add_parser("build")
    for item in ("verified", "guide", "sources", "talk", "dest"):
        b.add_argument(item, type=Path)
    n = sub.add_parser("net")
    n.add_argument("path", type=Path)
    n.add_argument("tag")
    opts = vars(p.parse_args())
    action = opts.pop("action")
    print(json.dumps((build if action == "build" else net)(**opts), ensure_ascii=False, indent=2))
