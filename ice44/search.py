"""Standalone Chinese/English FTS5 for the public reference-study notes, never for blind work."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from urllib.parse import urlsplit

from . import reference as ref
from .geometry import require

SOURCE = ref.HERE / "notes.json"


def validate(cards):
    session = json.loads((ref.HERE / "evidence/session.json").read_bytes())
    clips = {
        session["lecture"] + f"&t={t}s#t={t}": f"{t // 60:02}:{t % 60:02}"
        for t in (entry["second"] for entry in session["frames"])
    }
    seen = set()
    require(isinstance(cards, list) and cards, "empty notes")
    for c in cards:
        require(
            c.get("scope") == "reference-study"
            and re.fullmatch(r"ICE\d\d", c["id"])
            and c["id"] not in seen
            and c.get("refs"),
            "scope, id or references",
        )
        seen.add(c["id"])
        for r in c["refs"]:
            u = urlsplit(r["url"])
            if r.get("kind") == "lab":
                require(u.path.startswith("../ice44/") and not (u.scheme or u.netloc), "unexpected path")
                location = ref.HERE / u.path[len("../ice44/") :]
                require(
                    location.resolve().is_relative_to(ref.HERE) and location.is_file(),
                    "missing evidence",
                )
            elif r.get("kind") == "video":
                require(r["url"] in clips and clips[r["url"]] in r["label"], "unreviewed video position")
            else:
                require(
                    r.get("kind") == "doc"
                    and u.scheme == "https"
                    and u.hostname
                    and not u.username
                    and not u.password,
                    "unexpected source",
                )
            require(r["label"], "empty label")
    return cards


def notes():
    # Direct CLI, on-disk FTS, and in-memory lookups share the same source of trust.
    from . import verdict

    require(SOURCE == ref.HERE / "notes.json", "unregistered notes")
    ref.frozen(ref.HERE)
    verdict.seal(ref.HERE)
    return validate(json.loads(SOURCE.read_bytes()))


def terms(text):
    # Printed counts have thousands separators. A list like 1,2,3 must stay a list.
    text = re.sub(
        r"(?<![0-9,])[0-9]{1,3}(?:,[0-9]{3})+(?![0-9,])", lambda m: m[0].replace(",", ""), text
    )
    for word in re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*|[\u3400-\u9fff]+", text.casefold()):
        if word[0].isascii():
            yield word
        elif len(word) == 1:
            yield word
        else:
            for i in range(len(word) - 1):
                yield word[i : i + 2]


def records(cards):
    def join(s):
        return " ".join(terms(s))

    return [
        (c["id"], join(c["title"]), join(c["tags"]), join(c["evidence"] + " " + c["action"]))
        for c in cards
    ]


def populate(db):
    cards = notes()
    db.execute("CREATE TABLE registry(sha TEXT)")
    db.execute("INSERT INTO registry VALUES (?)", (ref.digest(SOURCE),))
    db.execute("CREATE VIRTUAL TABLE ice USING fts5(id,title,tags,body)")
    db.executemany("INSERT INTO ice VALUES (?,?,?,?)", records(cards))
    db.commit()
    return dict(cards=len(cards), scope="reference-study", source=ref.digest(SOURCE))


def build(dest):
    if dest.exists():
        raise FileExistsError(dest)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        path = Path(tmp) / "refs.sqlite"
        with closing(sqlite3.connect(path)) as db:
            report = populate(db)
            require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "index integrity")
        os.link(path, dest)
    return report


def query(text, path=None, limit=3):
    require(1 <= limit <= 50 and len(text) <= 512, "query limits")
    if path is not None:
        require(path.is_file() and not path.is_symlink(), "missing index")
    words = list(dict.fromkeys(terms(text)))
    if not words:
        return []
    with closing(
        sqlite3.connect(
            path.resolve().as_uri() + "?mode=ro&immutable=1" if path else ":memory:", uri=True
        )
    ) as db:
        if path is None:
            populate(db)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        cards = notes()
        require(
            db.execute("SELECT id,title,tags,body FROM ice ORDER BY rowid").fetchall() == records(cards),
            "edited or missing FTS document",
        )
        require(
            db.execute("SELECT sha FROM registry").fetchall() == [(ref.digest(SOURCE),)], "stale index"
        )
        if stamp := re.search(r"(?<![0-9:])([0-9]{1,2}):([0-5][0-9])(?![0-9:])", text):
            fragment = "t=" + str(int(stamp[1]) * 60 + int(stamp[2]))
            return [
                c
                for c in cards
                if any(
                    r["kind"] == "video" and urlsplit(r["url"]).fragment == fragment for r in c["refs"]
                )
            ][:limit]
        mapping = {n["id"]: n for n in cards}
        # Stable BM25 order within each exact-match group. FTS5 tokenizes
        # underscores, so explicitly prefer the intact net, package or pin.
        exact = {
            w
            for w in words
            if re.fullmatch(r"ice[0-9]{2}|[a-z][a-z0-9]*[._-][a-z0-9._-]+|[0-9]{4,}|[0-9]+[rv][0-9]+", w)
        }
        hits = db.execute(
            "SELECT id FROM ice WHERE ice MATCH ? ORDER BY bm25(ice,30,5,4,1),id",
            (" OR ".join('"' + w + '"' for w in words),),
        )
        cards = [mapping[k] for (k,) in hits]
        if exact:

            def matches(c):
                tokens = set(
                    terms(" ".join(c[k] for k in ("id", "title", "tags", "action", "evidence")))
                )
                return (c["id"].casefold() in exact, len(tokens & exact))

            cards.sort(key=matches, reverse=True)
        return cards[:limit]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    cmd = p.add_subparsers(dest="action", required=True)
    cmd.add_parser("build").add_argument("dest", type=Path)
    find = cmd.add_parser("find")
    find.add_argument("text")
    find.add_argument("--index", type=Path)
    args = p.parse_args()
    print(
        json.dumps(
            build(args.dest) if args.action == "build" else query(args.text, args.index),
            ensure_ascii=False,
            indent=2,
        )
    )
