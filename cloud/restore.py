#!/usr/bin/env python3
"""Inspect a trusted downloaded PCB catalog and restore only one requested file."""

import argparse
from contextlib import closing
import hashlib
from itertools import groupby
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def readonly(path):
    require(path.is_file() and not path.is_symlink(), f'缺少普通数据库文件 {path.name}')
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)
    db.execute('PRAGMA trusted_schema=OFF')
    db.execute('PRAGMA query_only=ON')
    return db


def verify_part(folder, name, size, digest):
    require(isinstance(name, str) and re.fullmatch(r'part-[0-9]{4,}\.sqlite', name), '分库名称无效')
    path = folder / name
    require(
        not path.is_symlink() and path.is_file() and path.stat().st_size == size,
        f'分库缺失或长度不符 {name}',
    )
    h = hashlib.sha256()
    with path.open('rb') as src:
        while data := src.read(1024 * 1024):
            h.update(data)
    require(h.hexdigest() == digest, f'分库 SHA-256 不匹配 {name}')
    return path


def restore(db, folder, key, out):
    require(not os.path.lexists(out), '输出已存在，拒绝覆盖')
    row = db.execute('SELECT id,bytes,sha256 FROM files WHERE path=?', (key,)).fetchone()
    require(row, '目录中没有该路径')
    fid, size, digest = row
    spans = db.execute(
        '''SELECT s.offset,s.bytes,p.filename,p.bytes,p.sha256
        FROM spans s LEFT JOIN parts p ON s.part_id=p.id
        WHERE s.file_id=? ORDER BY s.offset''',
        (fid,),
    )
    pos = 0
    total = hashlib.sha256()
    # Write private, non-executable bytes. Link only after validating the complete stream.
    dst = tempfile.NamedTemporaryFile(dir=out.parent, prefix='.restore-', delete=False)
    tmp = Path(dst.name)
    try:
        with dst:
            for start, count, name, part_size, part_hash in spans:
                require(start == pos and count > 0 and start + count <= size, '文件分段不连续')
                part = verify_part(folder, name, part_size, part_hash)
                with closing(readonly(part)) as chunks:
                    rows = chunks.execute(
                        'SELECT offset,data FROM chunks WHERE file_id=? ORDER BY offset', (fid,)
                    )
                    for off, data in rows:
                        require(
                            off == pos
                            and isinstance(data, bytes)
                            and data
                            and pos + len(data) <= start + count,
                            '块偏移或大小无效',
                        )
                        dst.write(data)
                        total.update(data)
                        pos += len(data)
                require(pos == start + count, '分段内缺块')
            require(pos == size and total.hexdigest() == digest, '恢复文件长度或 SHA-256 不匹配')
            dst.flush()
            os.fsync(dst.fileno())
        os.link(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    print(json.dumps(dict(path=key, bytes=pos, sha256=digest), ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description='只读查询已下载的云目录，校验分库并还原一个文件')
    parser.add_argument('catalog', type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        '--list', dest='search', nargs='?', const='', help='按路径子串列出，省略关键词列全表'
    )
    group.add_argument('--file', help='要恢复的完整目录键')
    parser.add_argument('--out', type=Path, help='指定尚不存在的新文件，父目录需已存在')
    args = parser.parse_args()
    if (args.file is not None) != (args.out is not None):
        parser.error('--file 与 --out 须配套使用')
    with closing(readonly(args.catalog)) as db:
        if args.file is not None:
            restore(db, args.catalog.parent, args.file, args.out)
        else:
            rows = db.execute(
                '''SELECT f.path, f.bytes, f.sha256, p.filename
                FROM files f LEFT JOIN spans s ON s.file_id=f.id
                LEFT JOIN parts p ON s.part_id=p.id
                WHERE instr(f.path,?)>0 ORDER BY f.path, s.offset''',
                (args.search,),
            )
            for (path, size, digest), group in groupby(rows, key=lambda r: r[:3]):
                parts = [r[3] for r in group if r[3] is not None]
                print(
                    json.dumps(
                        dict(path=path, bytes=size, sha256=digest, parts=parts), ensure_ascii=False
                    )
                )


if __name__ == '__main__':
    try:
        main()
    except (OSError, sqlite3.Error, ValueError, TypeError) as exc:
        print(f'恢复中止 · {exc}', file=sys.stderr)
        sys.exit(2)
