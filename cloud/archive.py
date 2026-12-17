"""Append-only NAS archive. One temporary SQLite shard at a time, catalog last."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
import tempfile
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path, PurePosixPath

PROJECT = Path(__file__).resolve().parents[1]
LIBRARY = Path.home() / ".local/opt/pcb-agent-kicad/usr/share/kicad"
STATE = Path.home() / ".local/state/pcb-agent"
CHUNK = 1024 * 1024
LIMIT = 64 * CHUNK

if __name__ == "__main__":
    sys.path.insert(0, str(PROJECT))
from cloud import sources, transport  # noqa: E402  (isolated CLI bootstrap)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        while b := f.read(CHUNK):
            h.update(b)
    return h.hexdigest()


def files_under(base):
    if base.is_symlink() or not base.is_dir() or base.resolve() != base.absolute():
        raise ValueError(f"目录缺失或有符号链接 {base}")
    for path in base.rglob("*"):
        if any(v.startswith(".") or v == "__pycache__" for v in path.relative_to(base).parts):
            continue
        if path.is_symlink():
            if path == PROJECT / "tools/open-project" and os.readlink(path) == "kicad-cli":
                # Save a standalone executable copy for hosts without link support.
                yield path, PROJECT / "tools/kicad-cli"
                continue
            raise ValueError(f"未知链接 {path}")
        if path.is_file() and path.suffix not in (".pyc", ".kicad_prl", ".lck"):
            if re.search(
                r"(?i)(^|[-._])(credentials?|password|private|secrets?|token|cookies?|id_rsa)([-._]|$)|\.(pem|p12|key)$",
                path.name,
            ):
                raise ValueError(f"需单独核实的文件 {path.name}")
            yield path, path


def scope(base):
    # Only this project's documented files, no home directory, editor state or login material.
    for name in (
        "AGENTS.md",
        "README.md",
        "RESOURCES.md",
        "PCB-KiCad-examples.zip",
        "pcb",
        "schematic.py",
        "board.py",
        "design.py",
        "project.py",
        "preview.py",
        "preview.html",
    ):
        yield "pcb-agent/" + name, PROJECT / name
    for folder in (
        "examples",
        "output",
        "references",
        "tests",
        "evidence",
        "tools",
        "windows",
        "cloud",
    ):
        for logical, src in files_under(PROJECT / folder):
            yield "pcb-agent/" + logical.relative_to(PROJECT).as_posix(), src
    for folder in ("symbols", "footprints", "3dmodels"):
        for logical, src in files_under(LIBRARY / folder):
            yield "KiCad-9.0.9/" + logical.relative_to(LIBRARY).as_posix(), src
    for name in ("symbols", "footprints"):
        yield (
            f"KiCad-9.0.9/{name}/LICENSE.md",
            LIBRARY.parent / "doc" / ("kicad-" + name) / "LICENSE.md",
        )
    for rec in sources.FILES:
        yield "upstream/" + rec["path"], base / rec["path"]
    yield "upstream/source-manifest.json", base / "source-manifest.json"


def inventory(items):
    rows = []
    seen = set()
    for logical, path in sorted(items):
        if (
            not logical
            or logical.startswith("/")
            or ".." in PurePosixPath(logical).parts
            or re.search(r"[\\:\x00-\x1f]", logical)
            or PurePosixPath(logical).as_posix() != logical
            or logical in seen
        ):
            raise ValueError(f"路径无效或重复 {logical}")
        seen.add(logical)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or path.resolve() != path.absolute():
            raise ValueError(f"不接受链接或特殊文件 {logical}")
        rows.append((logical, info.st_size, digest(path), info.st_mode & 0o777, path))
    if not rows:
        raise ValueError("没有数据")
    return rows


def snapshot_id(rows):
    body = json.dumps(
        [1, LIMIT, CHUNK, sqlite3.sqlite_version, [r[:-1] for r in rows]],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(body.encode()).hexdigest()


def integrity(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("数据库完整性检查失败")


def build(rows, publish, limit=LIMIT):
    if limit < 1:
        raise ValueError("分片容量无效")
    with tempfile.TemporaryDirectory(prefix="pcb-shards-") as tmp:
        catalog = Path(tmp) / "catalog.sqlite"
        with closing(sqlite3.connect(catalog)) as index:
            index.executescript("""
            CREATE TABLE files(id INTEGER PRIMARY KEY,path TEXT UNIQUE,bytes INTEGER,sha256 TEXT,mode INTEGER);
            CREATE TABLE parts(id INTEGER PRIMARY KEY,filename TEXT UNIQUE,bytes INTEGER,sha256 TEXT);
            CREATE TABLE spans(file_id INTEGER,part_id INTEGER,offset INTEGER,bytes INTEGER,PRIMARY KEY(file_id,part_id));
            """)
            index.executemany(
                "INSERT INTO files VALUES(?,?,?,?,?)", ((i, *r[:-1]) for i, r in enumerate(rows, 1))
            )
            seq = 0
            used = 0
            part = None

            def finish():
                part.commit()
                integrity(part)
                part.close()
                n = target.stat().st_size
                h = digest(target)
                publish(target.name, target, n, h)
                index.execute("INSERT INTO parts VALUES(?,?,?,?)", (seq, target.name, n, h))
                target.unlink()

            try:
                for i, (name, size, want, _, path) in enumerate(rows, 1):
                    h = hashlib.sha256()
                    offset = 0
                    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
                        while offset < size:
                            if part is None:
                                seq += 1
                                target = Path(tmp) / f"part-{seq:04d}.sqlite"
                                part = sqlite3.connect(target)
                                part.execute(
                                    "CREATE TABLE chunks(file_id INTEGER,offset INTEGER,data BLOB,PRIMARY KEY(file_id,offset))"
                                )
                                used = 0
                            take = min(size - offset, limit - used)
                            index.execute(
                                "INSERT INTO spans VALUES(?,?,?,?)", (i, seq, offset, take)
                            )
                            used += take
                            while take:
                                b = f.read(min(take, CHUNK))
                                if not b:
                                    raise ValueError(f"文件被截短 {name}")
                                part.execute("INSERT INTO chunks VALUES(?,?,?)", (i, offset, b))
                                h.update(b)
                                offset += len(b)
                                take -= len(b)
                            if used == limit:
                                finish()
                                part = None
                        if f.read(1) or h.hexdigest() != want:
                            raise ValueError(f"入库期间文件变化 {name}")
                if part is not None:
                    finish()
            finally:
                if part is not None:
                    part.close()
            index.commit()
            integrity(index)
            if index.execute(
                "SELECT count(*) FROM files WHERE bytes != COALESCE((SELECT SUM(bytes) FROM spans WHERE file_id=files.id),0)"
            ).fetchone()[0]:
                raise ValueError("分段长度不符")
        h = digest(catalog)
        publish(catalog.name, catalog, catalog.stat().st_size, h)
        return dict(bytes=sum(r[1] for r in rows), files=len(rows), parts=seq, catalog_sha256=h)


def report(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(f.name, path)


def main():
    p = argparse.ArgumentParser(description="PCB Agent SQLite 归档及回读")
    p.add_argument("action", choices=["probe", "rehearse", "upload"])
    p.add_argument(
        "--sources", type=Path, default=Path(f"/tmp/pcb-nas-sources-{os.getuid()}/verified")
    )
    p.add_argument("--date", type=date.fromisoformat, default=date.today())
    args = p.parse_args()
    os.umask(0o077)
    STATE.mkdir(parents=True, exist_ok=True)
    if args.action == "probe":
        print(transport.probe())
        return
    with (STATE / "archive.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        base = args.sources.absolute()
        prod = args.action == "upload"
        print("正在核对所有源文件与版本。", flush=True)
        sources.collect(base, verify_only=True)
        rows = inventory(scope(base))
        batch = snapshot_id(rows)
        dest = f"{args.date.isoformat()}/图像/PCB-Agent-{batch[:16]}"
        print(dest, len(rows), "个文件", sum(r[1] for r in rows), "字节", flush=True)
        info = dict(action=args.action, batch=batch, destination=dest, verified=False, objects=[])
        record = STATE / (args.action + "-" + args.date.isoformat() + "-" + batch[:16] + ".json")
        if prod and record.exists() and json.loads(record.read_text()).get("verified"):
            print("已有同一版本的完整回读回执", record)
            return

        def publish(name, path, size, checksum):
            if prod:
                status = sink.publish(dest + "/" + name, path, size, checksum)
            else:
                if digest(path) != checksum or path.stat().st_size != size:
                    raise ValueError("本地摘要不一致")
                status = "local-check"
            info["objects"].append(dict(filename=name, bytes=size, sha256=checksum, status=status))
            print(name, status, flush=True)
            report(record, info)

        report(record, info)
        try:
            if prod:
                with transport.NAS() as sink:
                    result = build(rows, publish)
            else:
                result = build(rows, publish)
            info.update(result, verified=prod, completed=datetime.now(timezone.utc).isoformat())
        except BaseException as exc:
            info.update(stopped=type(exc).__name__)
            raise
        finally:
            report(record, info)
        print("NAS 全部回读完成" if prod else "仅本地演练完成，未传输", result, record)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("已取消，原件保留")
    except Exception as exc:
        sys.exit(f"未完成 · {exc}")
