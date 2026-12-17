"""R7–R12 private cross-index. Logical pins, copper witnesses, native checks and line origins."""

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from . import balance, stitch, widen, guided, ledger, maplink, pinmap, reference as ref, trace
from .compare import save
from .geometry import require


def evidence(name):
    return ledger.read(ref.HERE / "evidence" / f"{name}.json")


def schema(db):
    db.executescript("""
        PRAGMA foreign_keys=ON;
        PRAGMA trusted_schema=OFF;
        CREATE TABLE meta(name TEXT PRIMARY KEY, digest TEXT NOT NULL);
        CREATE TABLE network(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, pins INTEGER, groups_with_pins INTEGER, other INTEGER);
        CREATE INDEX names ON network(name COLLATE NOCASE);
        CREATE TABLE body(k TEXT PRIMARY KEY, net INTEGER REFERENCES network, first INTEGER, last INTEGER, root TEXT);
        CREATE TABLE legend(label TEXT PRIMARY KEY, k TEXT UNIQUE REFERENCES body,
          wire TEXT REFERENCES network(name), x REAL, y REAL, side INTEGER, page INTEGER, unit INTEGER);
        CREATE INDEX by_wire ON legend(wire);
        CREATE TABLE parent(obj INTEGER PRIMARY KEY, segment INTEGER, chain INTEGER,
          layer INTEGER, piece INTEGER, pieces INTEGER, width_nm INTEGER, wire TEXT REFERENCES network(name));
        CREATE INDEX primitive ON parent(segment);
        CREATE TABLE edits(obj INTEGER PRIMARY KEY REFERENCES parent,old_x1 REAL,old_y1 REAL,
          old_x2 REAL,old_y2 REAL,x1 REAL,y1 REAL,x2 REAL,y2 REAL);
        CREATE TABLE resized(obj INTEGER PRIMARY KEY REFERENCES parent,width_nm INTEGER);
        CREATE TABLE added(obj INTEGER PRIMARY KEY,k TEXT UNIQUE REFERENCES body,label TEXT REFERENCES legend,wire TEXT REFERENCES network(name),origin TEXT,width_mm REAL);
        CREATE TABLE recess(k TEXT PRIMARY KEY REFERENCES body,payload TEXT);
        CREATE TABLE projection(id INTEGER PRIMARY KEY,via TEXT REFERENCES recess,mate TEXT REFERENCES body,gap_xy_mm REAL);
        CREATE TABLE retired(dot INTEGER PRIMARY KEY,payload TEXT);
        CREATE TABLE signal(wire TEXT PRIMARY KEY REFERENCES network(name), payload TEXT);
        CREATE TABLE finding(uid INTEGER PRIMARY KEY, kind TEXT, x REAL, y REAL, layer INTEGER);
        CREATE TABLE object(id INTEGER PRIMARY KEY, wire TEXT REFERENCES network(name),
          origin TEXT, k TEXT REFERENCES body, first INTEGER, last INTEGER, width_mm REAL);
        CREATE INDEX by_net ON object(wire);
        CREATE INDEX by_body ON object(k);
        CREATE TABLE sides(uid INTEGER REFERENCES finding, side INTEGER, seq INTEGER,
          obj INTEGER REFERENCES object,PRIMARY KEY(uid,side,seq)) WITHOUT ROWID;
        CREATE INDEX by_obj ON sides(obj);
    """)


def edition(adjustments, revision, points):
    if revision is None:
        revision = 8 if adjustments else 7
    require(
        revision in range(7, 13)
        and bool(adjustments) == (revision >= 8)
        and bool(points) == (revision >= 11),
        "wrong supplementary data",
    )
    return revision


def resize(db, edits):
    for oid, definition in sorted(edits.items()):
        row = db.execute("SELECT layer,width_nm,wire FROM parent WHERE obj=?", (oid,)).fetchone()
        require(row and tuple(row) == definition and row[1] < widen.THRESHOLD, "unknown previous width")
        db.execute("INSERT INTO resized VALUES (?,?)", (oid, widen.NEW))


def markers(db, data):
    active = {r[0]: r[1] for r in db.execute("SELECT k,first FROM body WHERE k LIKE 'A%'")}
    drop = data["drop"]
    require(not active.keys() & drop.keys(), "retired copper remains active")
    seen = set()
    for index, (pair, entry) in enumerate(data["points"].items(), 1):
        keys = pair.split()
        retired = sorted(k for k in keys if k in drop)
        require(
            len(set(keys)) == 2
            and retired
            and entry["touch"]
            and all((drop[k]["layer"] if k in drop else active.get(k)) == entry["layer"] for k in keys),
            "unknown point witness",
        )
        seen.update(retired)
        db.execute(
            "INSERT INTO retired VALUES (?,?)",
            (index, json.dumps(dict(entry, objects=keys, removed=retired))),
        )
    require(seen == drop.keys(), "unlocated remnant")
    return len(data["points"])


def late_changes(db, parents, revision, points):
    """Keep the raw width in parent. Index the current one and every changed endpoint separately."""
    stats = {}
    for rev, key in ((9, "widen"), (10, "balance"), (11, "islands")):
        if rev > revision:
            break
        case = evidence(key)
        require(
            case["source"] == evidence(f"model{rev}")["source"]
            and case["parent"] == evidence(f"model{rev - 1}")["source"],
            "wrong revision chain",
        )
        db.execute("INSERT INTO meta VALUES (?,?)", (key, case["source"]))
        if rev == 9:
            changed, _ = widen.read(parents)
            require(
                len(changed) == case["edited"] and round(case["target_mm"] * 1e6) == widen.NEW,
                "width audit mismatch",
            )
            resize(db, changed)
            stats["widened"] = len(changed)
        elif rev == 10:
            details = case["proof"]
            require(
                case["modified"] == list(balance.IDS) and details["path"] == balance.PATH,
                "different timing exercise",
            )
            for index, oid in enumerate(case["modified"], 4):
                record = db.execute(
                    "SELECT wire,layer,chain FROM parent JOIN resized USING(obj) WHERE obj=?", (oid,)
                ).fetchone()
                require(
                    record
                    and tuple(record) == (details["net"], details["layer"], int(details["path"][1:])),
                    "unknown translated section",
                )
                xy = [
                    v / 1e6
                    for field in ("old_nm", "new_nm")
                    for pair in details[field][index : index + 2]
                    for v in pair
                ]
                db.execute("INSERT INTO edits VALUES (?,?,?,?,?,?,?,?,?)", (oid, *xy))
            stats["repositioned"] = len(case["modified"])
        elif rev == 11:
            require(ref.digest(points) == case["markers"], "point map mismatch")
            stats["retired_contacts"] = markers(db, ledger.read(points))
            require(stats["retired_contacts"] == case["point_only"], "point count mismatch")
            db.execute("INSERT INTO meta VALUES ('points',?)", (case["markers"],))
    additions = [(stitch.LINE, stitch.KEY, "U1.E99", "E99", stitch.WIDTH)]
    if revision >= 11:
        additions += [
            (v["editor_id"], "W_FEED" + str(v["editor_id"]), pin, "FEED11", v["feed_width_mm"])
            for pin, v in sorted(evidence("islands")["feeds"].items())
        ]
    for oid, k, label, kind, width in additions:
        found = db.execute(
            """SELECT l.wire FROM legend l JOIN network n ON n.name=l.wire JOIN body b ON b.net=n.id
                WHERE l.label=? AND b.k=? AND b.first=1 AND b.last=1""",
            (label, k),
        ).fetchone()
        require(found, "unindexed added connection")
        db.execute("INSERT INTO added VALUES(?,?,?,?,?,?)", (oid, k, label, found[0], kind, width))
    return dict(stats, additions=len(additions))


def populate(db, index, graph, parents, clocks, adjustments=None, revision=None, points=None):
    """The R7 reinforcement alters neither the terminal map nor the TSC and PLL signal chains."""
    revision = edition(adjustments, revision, points)
    report = evidence("lineage7")
    witness = evidence("clocks")
    require(
        ref.digest(parents) == report["mapping"]
        and ref.digest(clocks) == witness["witnesses"]
        and witness["native"] == evidence(f"model{revision}")["roundtrip"]["evidence"]["nets.tdx"]
        and witness["ledger"] == ref.digest(index),
        "different input revision",
    )
    db.execute("ATTACH DATABASE ? AS base", (ledger.registered(index, "R6")[1],))
    db.execute("ATTACH DATABASE ? AS model", (trace.checked(graph, revision),))
    db.executemany(
        "INSERT INTO meta VALUES (?,?)",
        [
            ("contacts", ref.digest(graph)),
            ("parents", report["mapping"]),
            ("clock", witness["witnesses"]),
            ("index", witness["ledger"]),
            (f"R{revision}", evidence(f"model{revision}")["source"]),
        ],
    )
    db.execute("""INSERT INTO network SELECT n.id,CASE WHEN n.name='' THEN 'ANON_'||n.id ELSE n.name END,
        g.pins,g.groups_with_pins,g.other FROM base.nets n JOIN model.nets g ON n.id=g.id AND n.name=g.name ORDER BY n.id""")
    db.execute("INSERT INTO body SELECT k,net,first,last,root FROM model.node ORDER BY k")
    parts = pinmap.read(index)
    keys = {}

    def coords():
        for i, part, label, x, y, side in db.execute("""
             SELECT p.id,p.part,p.label,c.x_mm,c.y_mm,c.side FROM base.pins p
             JOIN base.pin_xy c ON c.id=p.id JOIN model.node b ON 'P'||p.id=b.k
              AND p.net=b.net AND p.label=b.pin WHERE p.net!=0 ORDER BY p.id"""):
            key = label if not label.startswith("?.") else "ANONPART" + str(part) + label[1:]
            keys[key] = "P" + str(i)
            yield i, part, label, x, y, side

    pins = maplink.pins(parts, pinmap.paginate(parts), coords())
    db.executemany(
        "INSERT INTO legend VALUES (?,?,?,?,?,?,?,?)", ((key, keys[key], *p) for key, p in pins.items())
    )
    with parents.open() as f:
        db.executemany(
            "INSERT INTO parent VALUES (?,?,?,?,?,?,?,?)", (line.rstrip().split("\t") for line in f)
        )
    if adjustments:
        study = evidence("pcie")
        require(
            study["changes"] == ref.digest(adjustments)
            and study["parent"] == report["source"]
            and study["source"] == evidence("model8")["source"],
            "unknown edits",
        )
        modifications = ledger.read(adjustments)["edits"]
        require(len(modifications) == study["edited"], "missing edits")
        for oid, r in sorted(modifications.items(), key=lambda item: int(item[0])):
            origin = db.execute(
                "SELECT segment,layer,width_nm,wire FROM parent WHERE obj=?", (int(oid),)
            ).fetchone()
            require(
                origin
                and tuple(origin) == (r["parent"], r["layer"], round(r["width"] * 1e6), r["wire"]),
                "source mismatch",
            )
            db.execute(
                "INSERT INTO edits VALUES (?,?,?,?,?,?,?,?,?)",
                (int(oid), *r["before"][0], *r["before"][1], *r["after"][0], *r["after"][1]),
            )
        db.execute("INSERT INTO meta VALUES ('edits',?)", (study["changes"],))
    changes = late_changes(db, parents, revision, points)
    route = db.execute("SELECT * FROM base.route ORDER BY label")
    for item in route:
        info = dict(item)
        require(pins[info["asic"]][0] == pins[info["contact"]][0] == info["label"], "wrong TSC net")
        db.execute(
            "INSERT INTO signal VALUES (?,?)", (info["label"], json.dumps(dict(info, circuit="TSC")))
        )
    time = ledger.read(clocks)
    for row in time["chains"]:
        for i, name in enumerate(row["names"], 1):
            pair = time["copper"][name]
            require(pins[pair["first"]][0] == pins[pair["last"]][0] == name, "clock terminal mismatch")
            db.execute(
                "INSERT INTO signal VALUES (?,?)",
                (
                    name,
                    json.dumps(
                        dict(
                            row,
                            circuit="PLL0",
                            section=i,
                            xy_mm=pair["xy_mm"],
                            layers=pair["wire_layers"],
                        )
                    ),
                ),
            )
    check = {
        "networks": "SELECT count(*) FROM network",
        "pins": "SELECT count(*) FROM legend l JOIN body b ON l.k=b.k JOIN network n ON b.net=n.id AND n.name=l.wire",
        "lines": "SELECT count(*) FROM parent p JOIN body b ON 'W'||p.chain=b.k AND p.layer=b.first AND p.layer=b.last JOIN network n ON b.net=n.id AND n.name=p.wire",
        "segments": "SELECT count(DISTINCT segment) FROM parent",
        "signals": "SELECT count(*) FROM signal",
        "circuits": "SELECT count(*) FROM network WHERE pins>0",
        "pages": "SELECT max(page) FROM legend",
        "bodies": "SELECT count(*) FROM body",
    }
    stats = {k: db.execute(q).fetchone()[0] for k, q in check.items()}
    require(
        stats
        == dict(
            networks=5850,
            pins=34292,
            lines=175975,
            segments=59727,
            signals=2144,
            circuits=5837,
            pages=43,
            bodies=sum(trace.record(revision)["normal"]["objects"].values()),
        ),
        "unaccounted circuit",
    )
    return dict(stats, **changes)


def assign(db, objects, reports):
    """The complete set of sub-limit lines must match the native reports one to one."""
    limit = round(guided.RULES["min_wid"] * 1e6)
    thin = {
        item[0]
        for item in db.execute(
            "SELECT p.obj FROM parent p LEFT JOIN resized r USING(obj) WHERE COALESCE(r.width_nm,p.width_nm)<?",
            (limit,),
        )
    }
    linked = set()
    used = set()
    origins = Counter()
    for key, o in objects.items():
        oid = o["id"]
        require(
            key == str(oid)
            and o["origin"]
            in {
                "BRD",
                "PCIE8",
                "WIDTH9",
                "BALANCE10",
                "FEED11",
                "GUIDED",
                "E99",
                "area",
                "via",
                "terminal",
            },
            "invalid object",
        )
        lo, hi = o["span"]
        if o["origin"] in ("BRD", "PCIE8", "WIDTH9", "BALANCE10"):
            changed = db.execute("SELECT x1,y1,x2,y2 FROM edits WHERE obj=?", (oid,)).fetchone()
            require(
                (changed is not None) == (o["origin"] in ("PCIE8", "BALANCE10")),
                "wrong physical revision",
            )
            if changed:
                require(tuple(changed) == (*o["ends"][0], *o["ends"][1]), "different XY")
            row = db.execute(
                "SELECT wire,layer,coalesce(r.width_nm,p.width_nm),r.obj FROM parent p LEFT JOIN resized r USING(obj) WHERE p.obj=?",
                (oid,),
            ).fetchone()
            require(
                row and (row[3] is not None) == (o["origin"] in ("WIDTH9", "BALANCE10")),
                "different width revision",
            )
            require(
                row and lo == hi and tuple(row[:3]) == (o["net"], lo, round(o["width"] * 1e6)),
                "unmatched original",
            )
        elif o["origin"] in ("FEED11", "E99"):
            row = db.execute("SELECT wire,origin,width_mm FROM added WHERE obj=?", (oid,)).fetchone()
            require(
                row and lo == hi == 1 and tuple(row) == (o["net"], o["origin"], o["width"]),
                "unverified addition",
            )
        elif "width" in o:
            require(o["width"] >= guided.RULES["min_wid"], "unregistered narrow line")
        else:
            row = db.execute(
                "SELECT n.name,b.first,b.last FROM body b JOIN network n ON n.id=b.net WHERE k=?",
                (o["key"],),
            ).fetchone()
            require(row and tuple(row) == (o["net"], lo, hi), "unmatched non-line")
        db.execute(
            "INSERT INTO object VALUES (?,?,?,?,?,?,?)",
            (oid, o["net"], o["origin"], o.get("key"), lo, hi, o.get("width")),
        )
    for i, r in enumerate(reports, 1):
        require(
            i == r["uid"] and r["at"] and len(r["sides"]) == 2 and any(r["sides"]), "invalid finding"
        )
        db.execute("INSERT INTO finding VALUES (?,?,?,?,?)", (i, r["kind"], *r["at"], r["layer"]))
        for side, group in enumerate(r["sides"]):
            for seq, oid in enumerate(group):
                require(str(oid) in objects, "unknown DRC object")
                db.execute("INSERT INTO sides VALUES (?,?,?,?)", (i, side, seq, oid))
                used.add(oid)
        if r["kind"] == "thin copper":
            ids = [v for side in r["sides"] for v in side]
            require(len(ids) == 1 and ids[0] in thin and ids[0] not in linked, "unmatched line report")
            linked.add(ids[0])
            origins[objects[str(ids[0])]["origin"]] += 1
    require(linked == thin and len(used) == len(objects), "unreported narrow line or orphan object")
    return dict(
        thin_origins=dict(origins), thin_lines=len(linked), objects=len(used), findings=len(reports)
    )


def backlinks(db, mapped, pairs):
    for key, item in mapped.items():
        actual = db.execute(
            "SELECT name,first,last FROM body b JOIN network n ON b.net=n.id WHERE b.k=?", (key,)
        ).fetchone()
        require(actual and tuple(actual) == (item["net"], *item["span"]), "unexpected via owner")
        db.execute("INSERT INTO recess VALUES (?,?)", (key, json.dumps(item)))
    for index, (a, b, gap) in enumerate(pairs, 1):
        row = db.execute("SELECT first FROM body WHERE k=?", (b,)).fetchone()
        require(a in mapped and row and mapped[a]["span"][1] < row[0] and gap < 0, "changed rear via")
        db.execute("INSERT INTO projection VALUES (?,?,?,?)", (index, a, b, gap))


def rings(db, missing):
    """One row per affected via, preserving the span in body."""
    from . import masks

    db.execute("CREATE TABLE exceptions(k TEXT PRIMARY KEY REFERENCES body, layers TEXT NOT NULL)")
    for key, layers in sorted(missing.items()):
        bounds = db.execute("SELECT first,last FROM body WHERE k=?", (key,)).fetchone()
        require(
            bounds
            and re.fullmatch(r"V[1-9][0-9]*", key)
            and layers
            and tuple(sorted(layers)) == tuple(layers),
            "invalid ring omission",
        )
        masks.mask(*bounds, layers)
        db.execute("INSERT INTO exceptions VALUES (?,?)", (key, json.dumps(layers)))


def deltas(db, study):
    db.execute("""CREATE TABLE pair_delta(pair TEXT PRIMARY KEY, p TEXT UNIQUE REFERENCES network(name),
                    n TEXT UNIQUE REFERENCES network(name), payload TEXT NOT NULL)""")
    for name, item in sorted(study.items()):
        samples = item["profile"]
        peak = item["peak"]
        data = dict(
            item,
            pair=name,
            stations=len(samples),
            peak_mm=samples[peak][1],
            station_mm=samples[peak][0],
            splice_mm=[samples[i][1] for i in (0, -1)],
            timing_verified=False,
        )
        del data["profile"]
        db.execute(
            "INSERT INTO pair_delta VALUES (?,?,?,?)", (name, name + "P", name + "N", json.dumps(data))
        )


def powerlinks(db, data):
    db.execute("CREATE TABLE supply(k TEXT PRIMARY KEY, payload TEXT NOT NULL)")
    series = data["series"]
    reach = {v["key"]: v for v in data["branches"]}
    require(set(series) == reach.keys() and len(series) == len(reach), "different inductor chain")
    for i, key in enumerate(series):
        b = reach[key]
        body = dict(
            branch=b,
            diagram=2 + (int(key[:-1]) - 1) // 4,
            source_page=79 + int(key[:-1]),
            previous=series[i - 1] if i else None,
            next=series[i + 1] if i + 1 < len(series) else None,
            ordinal=i + 1,
            scope="core branch",
            dnp=[b["snubber_c"], b["snubber_r"]],
        )
        db.execute("INSERT INTO supply VALUES(?,?)", ("CORE-" + key, json.dumps(body)))
    for k, v in sorted(data["paths"].items()):
        db.execute(
            "INSERT INTO supply VALUES(?,?)",
            (
                "CAP-" + k,
                json.dumps(dict(scope="two local core contacts", path=v, impedance_verified=False)),
            ),
        )


def strips(db, data):
    db.execute(
        "CREATE TABLE density(layer INTEGER PRIMARY KEY, summary TEXT NOT NULL, grid TEXT NOT NULL)"
    )
    db.executemany(
        "INSERT INTO density VALUES (?,?,?)",
        (
            (int(n), json.dumps(data["layers"][n]), json.dumps(data["grid"][n]))
            for n in sorted(data["layers"], key=int)
        ),
    )


def webrows(db, proof):
    require(
        proof["source"] == evidence("model12")["source"]
        and proof["release"] == "BLOCKED"
        and proof["manufacturing_signoff"] is False
        and proof["axial_gap_mm"] is None
        and all(proof[k].keys() == {str(i) for i in range(1, 45)} for k in ("closest", "foreign")),
        "wrong hole scope",
    )
    db.execute("CREATE TABLE web(k TEXT PRIMARY KEY, layer INTEGER NOT NULL, payload TEXT NOT NULL)")
    for token, group in (("WEB-", "closest"), ("WEB-X-", "foreign")):
        for layer in range(1, 45):
            item = proof[group][str(layer)]
            require(
                len(set(item["ids"])) == 2 and 0 < item["gap_mm"] <= proof["band_mm"],
                "unknown hole bound",
            )
            db.execute(
                "INSERT INTO web VALUES(?,?,?)",
                (token + str(layer), layer, json.dumps(item, sort_keys=True)),
            )


def resolve(db, term):
    """Query using strict IDs, or all reports attached to an exact wire or terminal."""
    q = term.upper().strip()
    require(re.fullmatch(r"[A-Z0-9][A-Z0-9_.-]{0,128}", q), "use an exact investigation key")

    def rows(sql, arg):
        return [dict(r) for r in db.execute(sql, (arg,))]

    versions = [r[0] for r in db.execute("SELECT name FROM meta WHERE name GLOB 'R[0-9]*'")]
    require(len(versions) <= 1, "ambiguous version")
    revision = "S44-" + (versions[0] if versions else "R7")
    result = dict(key=q, revision=revision, release="BLOCKED")
    if revision == "S44-R12" and re.fullmatch(r"WEB-(?:X-)?[1-9][0-9]?", q):
        entry = rows("SELECT layer,payload FROM web WHERE k=?", q)
        require(entry, "unknown web layer")
        return dict(
            result,
            scope="different networks" if q.startswith("WEB-X-") else "shared layer",
            layer=entry[0]["layer"],
            axial_gap_mm=None,
            **json.loads(entry[0]["payload"]),
        )
    if revision == "S44-R12" and re.fullmatch(
        r"(?:CORE-(?:1[0-6]|[1-9])[AB]|CAP-P?C[1-9][0-9]{0,6})", q
    ):
        entry = rows("SELECT payload FROM supply WHERE k=?", q)
        require(entry, "unknown phase or capacitor")
        return dict(result, **json.loads(entry[0]["payload"]))
    if revision == "S44-R12" and (
        key := re.fullmatch(r"CU-([1-9][0-9]?)(?:\.([1-9][0-9]?)\.([1-9][0-9]?))?", q)
    ):
        entry = rows("SELECT summary,grid FROM density WHERE layer=?", int(key[1]))
        require(entry, "unknown layer")
        result.update(scope="nominal copper", fill=json.loads(entry[0]["summary"]), measured=False)
        if key[2]:
            x, y = int(key[2]) - 1, int(key[3]) - 1
            require(x < 37 and y < 27, "unknown cell")
            result.update(
                tile_pct=json.loads(entry[0]["grid"])[y][x],
                bounds_mm=[10 * x, 10 * y, 10 * x + 10, min(10 * y + 10, 265)],
                axes="BRD +X right, +Y up",
            )
        return result
    if revision == "S44-R12" and re.fullmatch(r"TSC[0-9]{2}_(?:TD|RD)[0-7]", q):
        pair = rows("SELECT payload FROM pair_delta WHERE pair=?", q)
        require(pair, "unknown pair")
        return dict(result, scope="pair geometry", delta=json.loads(pair[0]["payload"]))
    if expanded := re.fullmatch(r"BD-([1-9][0-9]{0,9})", q):
        group = rows(
            "SELECT p.*,r.payload FROM projection p JOIN recess r ON p.via=r.k WHERE p.id=?",
            int(expanded[1]),
        )
        require(group, "unknown extra projection")
        row = group[0]
        return dict(
            result, scope="extra recess projection", recess=json.loads(row.pop("payload")), **row
        )
    if dot := re.fullmatch(r"DOT-([1-9][0-9]{0,9})", q):
        matched = rows("SELECT payload FROM retired WHERE dot=?", int(dot[1]))
        require(matched, "unknown historical point")
        return dict(result, scope="R10 point", **json.loads(matched[0]["payload"]))
    if key := re.fullmatch(r"(DRC|SEG|ID)-([1-9][0-9]{0,9})", q):
        tag, number = key.groups()
        value = int(number)
        scope = {"DRC": "f.uid", "ID": "o.id", "SEG": "p.segment"}[tag]
        if tag != "DRC":
            result["parent"] = rows(
                "SELECT p.*,COALESCE(r.width_nm,p.width_nm) AS active_width_nm,e.old_x1,e.old_y1,e.old_x2,e.old_y2,e.x1,e.y1,e.x2,e.y2 FROM parent p LEFT JOIN edits e ON p.obj=e.obj LEFT JOIN resized r ON r.obj=p.obj WHERE "
                + ("p.segment" if tag == "SEG" else "p.obj")
                + "=? ORDER BY p.piece",
                value,
            )
            if tag == "SEG" and (parts := result["parent"]):
                require(
                    all(
                        part["piece"] == i and part["pieces"] == len(parts)
                        for i, part in enumerate(parts, 1)
                    ),
                    "incomplete source segment",
                )
            result["added"] = rows("SELECT * FROM added WHERE obj=?", value) if tag == "ID" else []
            require(
                result["parent"]
                or result["added"]
                or (tag == "ID" and db.execute("SELECT 1 FROM object WHERE id=?", (value,)).fetchone()),
                "unknown original object",
            )
    else:
        pins = rows("SELECT * FROM legend WHERE label=?", q)
        nets = rows("SELECT * FROM network WHERE name=? COLLATE NOCASE", q)
        bodies = rows("SELECT b.*,n.name FROM body b JOIN network n ON n.id=b.net WHERE b.k=?", q)
        require(
            len(pins) + len(nets) + len(bodies) == 1,
            "unrecognized or ambiguous network, terminal or object",
        )
        if pins:
            result["pin"] = pins[0]
            name = pins[0]["wire"]
        elif bodies:
            name = bodies[0]["name"]
            result["body"] = bodies[0]
            if revision == "S44-R12" and q.startswith("V"):
                found = rows("SELECT layers FROM exceptions WHERE k=?", q)
                result["omitted_rings"] = json.loads(found[0]["layers"]) if found else []
            if item := rows("SELECT payload FROM recess WHERE k=?", q):
                result["recess"] = json.loads(item[0]["payload"])
            result["projected"] = [
                f"BD-{i}"
                for (i,) in db.execute(
                    "SELECT id FROM projection WHERE via=? OR mate=? ORDER BY id", (q, q)
                )
            ]
        else:
            name = nets[0]["name"]
        result["network"] = rows("SELECT * FROM network WHERE name=?", name)[0]
        result["contacts"] = rows(
            "SELECT label,page,unit FROM legend WHERE wire=? ORDER BY page,label LIMIT 8", name
        )
        result["contacts_omitted"] = result["network"]["pins"] - len(result["contacts"])
        result["added"] = rows("SELECT * FROM added WHERE wire=? ORDER BY obj", name)
        result["resized_segments"] = db.execute(
            "SELECT count(*) FROM resized CROSS JOIN parent USING(obj) WHERE wire=?", (name,)
        ).fetchone()[0]
        if revision == "S44-R12" and re.fullmatch(r"TSC[0-9]{2}_(?:TD|RD)[0-7][PN]", name):
            result["delta"] = json.loads(
                rows("SELECT payload FROM pair_delta WHERE pair=?", name[:-1])[0]["payload"]
            )
        if signal := rows("SELECT payload FROM signal WHERE wire=?", name):
            result["signal"] = json.loads(signal[0]["payload"])
        if bodies:
            scope, value = "o.k", q
        else:
            scope, value = "o.wire", name
    where = (
        """FROM finding f JOIN sides s ON s.uid=f.uid JOIN object o ON o.id=s.obj
        LEFT JOIN parent p ON p.obj=s.obj WHERE """
        + scope
        + "=?"
    )
    result["scope"] = {
        "o.k": "object",
        "o.wire": "whole net",
        "p.segment": "source segment",
        "o.id": "native ID",
        "f.uid": "single report",
    }[scope]
    result["issues"] = db.execute("SELECT count(DISTINCT f.uid) " + where, (value,)).fetchone()[0]
    result["examples"] = rows("SELECT DISTINCT f.* " + where + " ORDER BY f.uid LIMIT 12", value)
    result["examples_omitted"] = result["issues"] - len(result["examples"])
    if scope == "f.uid":
        require(result["issues"] == 1, "unknown report")
        result["elements"] = rows(
            """SELECT s.side,o.*,p.segment,p.chain,p.piece,p.pieces
            """
            + where
            + " ORDER BY s.side,s.seq",
            value,
        )
    return result


def lookup(path, term):
    signature = ref.digest(path)
    revision = next(
        (
            n
            for n in range(12, 6, -1)
            if (ref.HERE / f"evidence/catalog{n}.json").is_file()
            and evidence(f"catalog{n}")["sha256"] == signature
        ),
        None,
    )
    require(revision is not None, "unregistered study database")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.row_factory = sqlite3.Row
        require(
            dict(db.execute("SELECT * FROM meta"))[f"R{revision}"]
            == evidence(f"model{revision}")["source"],
            "wrong model",
        )
        return resolve(db, term)


def build(
    index,
    graph,
    parents,
    clocks,
    positions,
    output,
    adjustments=None,
    revision=None,
    points=None,
    marks=None,
    sweep=None,
    profile=None,
    tandem=None,
    tiles=None,
    power=None,
):
    revision = edition(adjustments, revision, points)
    require(
        bool(profile) == bool(tandem) == bool(tiles) == bool(power) == (revision == 12),
        "R12 needs masked vias, length profiles, copper density and core power diagram",
    )
    require(bool(marks) == bool(sweep) == (revision >= 11), "R11 needs the matching recess check")
    report = evidence(f"locations{revision}")
    checked = evidence("whole")[f"R{revision}"]
    require(
        report["source"] == checked["source"] == evidence(f"model{revision}")["source"]
        and checked["log_sha256"] == report["tagged"]
        and report["index"] == ref.digest(positions),
        "stale locations",
    )
    data = ledger.read(positions)
    output.mkdir()
    dest = output / f"SMB-R{revision}.sqlite"
    with closing(sqlite3.connect(dest, uri=True)) as db:
        db.row_factory = sqlite3.Row
        schema(db)
        with db:
            stats = populate(db, index, graph, parents, clocks, adjustments, revision, points)
            if revision >= 11:
                from . import recess

                case = recess.study(revision)
                mapped, pairs = recess.read(marks, sweep, revision)
                backlinks(db, mapped, pairs)
                db.execute(
                    "INSERT INTO meta VALUES ('fabrication',?)",
                    (ref.digest(ref.HERE / "evidence/fabrication.json"),),
                )
                stats.update(marked_holes=len(mapped), additional_projections=len(pairs))
                db.executemany(
                    "INSERT INTO meta VALUES (?,?)",
                    [
                        (key, evidence(case)[key])
                        for key in ("input_marks", "copper", "expanded", "rays")
                    ],
                )
            if profile:
                from . import masks
                from . import density, core

                webrows(db, evidence("webs"))
                db.execute(
                    "INSERT INTO meta VALUES ('webs',?)", (ref.digest(ref.HERE / "evidence/webs.json"),)
                )
                require(
                    resolve(db, "WEB-27")["gap_mm"] == 0.2032
                    and resolve(db, "WEB-X-12")["gap_mm"] == 0.295148,
                    "wrong layer spacing",
                )
                stats.update(web_queries=88)
                supply = core.checked(power)
                powerlinks(db, supply)
                db.execute("INSERT INTO meta VALUES ('core',?)", (ref.digest(power),))
                require(
                    resolve(db, "CORE-16A")["next"] == "1B"
                    and resolve(db, "CAP-C1762")["path"]["ground"]["via"] == "V256841",
                    "bad core references",
                )
                stats.update(core_branches=len(supply["branches"]), core_decoupling=len(supply["paths"]))
                for branch in supply["branches"]:
                    pin = branch["stage"] + ".28"
                    require(
                        resolve(db, pin)["pin"]["wire"] == core.Branch(**branch).leg,
                        "stage mapping mismatch",
                    )
                strips(db, density.load(tiles, evidence("density")))
                db.execute("INSERT INTO meta VALUES ('tiles',?)", (ref.digest(tiles),))
                stats.update(tiles=44 * 37 * 27)
                require(resolve(db, "CU-44.37.27")["bounds_mm"][-1] == 265, "copper tile crosslink")
                from .tandem import read

                study = read(tandem, report["source"])
                deltas(db, study)
                db.execute("INSERT INTO meta VALUES ('tandem',?)", (ref.digest(tandem),))
                stats.update(
                    profiles=len(study), stations=sum(len(v["profile"]) for v in study.values())
                )
                require(
                    resolve(db, "TSC07_RD4N")["delta"] == resolve(db, "TSC07_RD4")["delta"],
                    "profile crosslink",
                )
                missing = masks.read_omissions(profile)
                rings(db, missing)
                stats.update(
                    omitted_rings=sum(len(item) for item in missing.values()), affected_vias=len(missing)
                )
                db.execute("INSERT INTO meta VALUES ('ring_map',?)", (ref.digest(profile),))
            # A via lookup needs the R12 ring exceptions and pair lengths.
            if revision >= 11:
                require(
                    resolve(db, "BD-95")["gap_xy_mm"] < 0
                    and resolve(db, "V271716")["recess"]["closest"][0] == 12,
                    "recess crosslinks incomplete",
                )
            stats.update(assign(db, data["objects"], data["findings"]))
            require(
                Counter(r["kind"] for r in data["findings"]) == checked["violations"], "missing reports"
            )
            db.execute("INSERT INTO meta VALUES ('locations',?)", (report["index"],))
            db.execute("INSERT INTO meta VALUES ('whole',?)", (checked["log_sha256"],))
        sources = dict(db.execute("SELECT * FROM meta"))
        require(
            db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            and db.execute("PRAGMA foreign_key_check").fetchone() is None,
            "invalid index",
        )
        require(
            resolve(db, "U1.E99")["pin"]["wire"] == "SG"
            and resolve(db, "U25.3")["signal"]["section"] == 1
            and resolve(db, "TSC00_TD0P")["signal"]["contact"] == "J17.A2",
            "missing crosslink",
        )
        sample = resolve(db, "DRC-" + str(stats["findings"]))
        for elem in sample["elements"]:
            if elem["segment"] is not None:
                require(resolve(db, "SEG-" + str(elem["segment"]))["issues"] > 0, "orphaned parent")
    result = dict(
        revision=f"S44-R{revision}", sha256=ref.digest(dest), sources=sources, release="BLOCKED", **stats
    )
    save(output / "catalog.json", result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="action", required=True)
    b = subs.add_parser("build")
    for name in ("index", "graph", "parents", "clocks", "positions", "output"):
        b.add_argument(name, type=Path)
    b.add_argument("--adjustments", type=Path)
    b.add_argument("--revision", type=int, choices=range(7, 13))
    b.add_argument("--points", type=Path)
    b.add_argument("--marks", type=Path)
    b.add_argument("--sweep", type=Path)
    b.add_argument("--profile", type=Path)
    b.add_argument("--tandem", type=Path)
    b.add_argument("--tiles", type=Path)
    b.add_argument("--power", type=Path)
    q = subs.add_parser("lookup")
    q.add_argument("path", type=Path)
    q.add_argument("term")
    args = vars(p.parse_args())
    cmd = build if args.pop("action") == "build" else lookup
    print(json.dumps(cmd(**args), indent=2, ensure_ascii=False))
