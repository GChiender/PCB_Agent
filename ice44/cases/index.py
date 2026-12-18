"""A reconstructible, separate FTS5 index of the error and correct path for each case."""

from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory

from ..geometry import require
from ..search import terms


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def insert(db, bank):
    meta = dict(
        cases=len(bank),
        branches=2 * len(bank),
        scope="after-submission",
        source=sha256(encode(bank).encode()).hexdigest(),
        release="BLOCKED",
    )
    db.executescript("""
        CREATE TABLE registry (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE scenarios (id TEXT PRIMARY KEY, card TEXT UNIQUE, stage TEXT, kind TEXT, record TEXT);
        CREATE TABLE choices (case_id TEXT, branch TEXT CHECK (branch IN ('wrong','right')),
            code TEXT UNIQUE, statement TEXT, cause TEXT, repair TEXT, retest TEXT, boundary TEXT,
            PRIMARY KEY(case_id,branch));
        CREATE TABLE links (origin TEXT, target TEXT, PRIMARY KEY(origin,target));
        CREATE TABLE refs (case_id TEXT, source TEXT, kind TEXT, label TEXT, url TEXT);
        CREATE VIRTUAL TABLE words USING fts5(code UNINDEXED, title, tags, statement, remedy, facts);
    """)
    db.executemany("INSERT INTO registry VALUES (?,?)", sorted(meta.items()))
    for key in sorted(bank):
        c = bank[key]
        db.execute(
            "INSERT INTO scenarios VALUES (?,?,?,?,?)",
            (key, c["card"], c["stage"], c["kind"], encode(c)),
        )
        db.executemany("INSERT INTO links VALUES (?,?)", [(key, k) for k in c["related"]])
        db.executemany(
            "INSERT INTO refs VALUES (?,?,?,?,?)",
            [(key, r["source"], r["kind"], r["label"], r["url"]) for r in c["refs"]],
        )
        for name, end in (("wrong", "-E"), ("right", "-C")):
            db.execute(
                "INSERT INTO choices VALUES (?,?,?,?,?,?,?,?)",
                (key, name, key + end, c[name], c["cause"], c["repair"], c["test"], c["limit"]),
            )
            fields = [
                c["title"],
                c["stage"] + " " + c["tags"],
                c[name],
                c["cause"] + " " + c["repair"] + " " + c["test"],
                c["evidence"] + " " + c["limit"],
            ]
            db.execute(
                "INSERT INTO words VALUES (?,?,?,?,?,?)",
                (key + end, *(" ".join(terms(f)) for f in fields)),
            )
    db.commit()
    require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "index integrity")
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    return meta


def memory(bank):
    db = sqlite3.connect(":memory:")
    try:
        insert(db, bank)
        return db
    except Exception:
        db.close()
        raise


def build(bank, out):
    out = Path(out)
    if out.exists() or out.is_symlink():
        raise FileExistsError(out)
    with TemporaryDirectory(dir=out.parent) as tmp:
        path = Path(tmp) / "new.sqlite"
        with closing(sqlite3.connect(path)) as db:
            meta = insert(db, bank)
        os.link(path, out)
    return meta


def open_index(bank, path):
    """Check the index including postings. Do not rely on its own source hash."""
    path = Path(path)
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size <= 16 * 1024 * 1024,
        "invalid index",
    )
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        with closing(memory(bank)) as expected:
            schema = "SELECT name,type,tbl_name,sql FROM sqlite_master ORDER BY name"
            objects = expected.execute(schema).fetchall()
            require(db.execute(schema).fetchall() == objects, "unregistered schema")
            require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "invalid SQLite data")
            # Iterate only locally generated table names. Compare content and the entire inverted index.
            for name, kind, *_ in objects:
                if kind == "table":
                    row_order = (
                        "segid,term"
                        if name == "words_idx"
                        else "k"
                        if name == "words_config"
                        else "rowid"
                    )
                    sql = f"SELECT * FROM {name} ORDER BY {row_order}"
                    require(
                        db.execute(sql).fetchall() == expected.execute(sql).fetchall(), "changed " + name
                    )
        return db
    except sqlite3.Error as exc:
        db.close()
        raise ValueError("unreadable case index") from exc
    except Exception:
        db.close()
        raise


STOP = set(
    terms(
        "为什么 如何 怎么 怎样 做 处理 有没有 能否 可以 是否 是不是 什么 为什么 哪些 需要 多少 为何 几个 直接 的 吗 什么情况"
    )
)
OBJECT = re.compile(
    r"(?:[a-z]+[0-9]+\.[a-z0-9]+|tsc[0-9]+_[a-z0-9]+|anon_[0-9]+|[av][0-9]{5,}(?:_[0-9]+)?)"
)


def search(db, text, limit=5):
    require(
        type(limit) is int and 1 <= limit <= 100 and isinstance(text, str) and len(text) <= 512,
        "query limits",
    )
    text = text.strip()
    if re.fullmatch(r"(?i)(?:C[0-9]+(?:-[a-z]+)?|ICE[0-9]+)", text):
        code = text.upper()
        rows = db.execute(
            """SELECT record FROM scenarios WHERE id=? OR card=? OR
            id=(SELECT case_id FROM choices WHERE code=?)""",
            (code, code, code),
        )
        return [json.loads(row[0]) for row in rows]
    words = [
        w
        for w in dict.fromkeys(terms(text))
        if w not in STOP and not (len(w) == 2 and not w.isascii() and set(w) & set("的是了呢吗"))
    ]
    if not words:
        return []
    # User input is plain text. Never interpret FTS expressions as instructions.
    expr = " OR ".join('"' + word + '"' for word in words)
    sql = """SELECT record FROM words JOIN choices ON words.code=choices.code
       JOIN scenarios ON id=case_id WHERE words MATCH ?
       ORDER BY bm25(words,0,10,4,5,3,1),words.code"""
    rows = {}
    for (raw,) in db.execute(sql, (expr,)):
        record = json.loads(raw)
        rows.setdefault(record["id"], record)
    query = text.casefold()
    keys = {
        w
        for w in words
        if re.fullmatch(r"[a-z]+[0-9]+[a-z0-9]*|[a-z][a-z0-9]*[._-][a-z0-9._-]+|[0-9]{4,}", w)
    }

    identifiers = {w for w in words if OBJECT.fullmatch(w)}

    def rank(c):
        values = [
            c[k].casefold()
            for k in ("title", "wrong", "right", "cause", "repair", "test", "limit", "evidence")
        ]
        title = set(terms(values[0]))
        tokens = set(terms(" ".join(values) + " " + c["tags"]))
        return query in values, len(keys & title), len(keys & tokens)

    if identifiers:
        rows = {
            k: c
            for k, c in rows.items()
            if identifiers
            <= set(
                terms(
                    " ".join(
                        c[f]
                        for f in (
                            "title",
                            "tags",
                            "wrong",
                            "right",
                            "cause",
                            "repair",
                            "test",
                            "evidence",
                            "limit",
                        )
                    )
                )
            )
        }
    return sorted(rows.values(), key=rank, reverse=True)[:limit]
