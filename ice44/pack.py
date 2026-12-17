"""Stream private practice files to an explicit, deterministic ZIP. No recursive intake."""

import hashlib
import os
from pathlib import Path, PurePosixPath
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from .geometry import require
from .reference import digest


def safe(key):
    name = PurePosixPath(key)
    require(
        bool(name.parts)
        and not name.is_absolute()
        and ".." not in name.parts
        and name.as_posix() == key
        and not re.search(r"[\\:\x00-\x1f]", key),
        "invalid member path",
    )


def copy(src, dst=None):
    size = 0
    h = hashlib.sha256()
    while data := src.read(1 << 20):
        size += len(data)
        h.update(data)
        if dst is not None:
            dst.write(data)
    return {"bytes": size, "sha256": h.hexdigest()}


def build(root, allowed, target):
    """allowed is an explicit mapping from member paths to a pinned SHA-256 or None."""
    require(allowed and root.is_dir(), "empty archive scope")
    root = root.absolute()
    entries = {}
    with TemporaryDirectory(dir=target.parent) as tmp:
        path = Path(tmp) / "pending.zip"
        with ZipFile(path, "x") as z:
            for key, expected in sorted(allowed.items()):
                safe(key)
                src = root / key
                require(src.resolve() == src and src.is_file(), f"invalid input {key}")
                prior = src.stat()
                item = ZipInfo(key)
                item.compress_type = ZIP_DEFLATED
                if hasattr(item, "compress_level"):
                    item.compress_level = 3
                else:
                    item._compresslevel = 3  # Python 3.10-3.12
                item.file_size = prior.st_size
                item.external_attr = 0o100600 << 16
                with src.open("rb") as source, z.open(item, "w") as out:
                    row = copy(source, out)
                after = src.stat()
                require(
                    (prior.st_ino, prior.st_size, prior.st_mtime_ns)
                    == (after.st_ino, row["bytes"], after.st_mtime_ns),
                    f"changing input {key}",
                )
                require(expected is None or row["sha256"] == expected, f"unexpected input {key}")
                entries[key] = row
        manifest = dict(
            sha256=digest(path),
            bytes=path.stat().st_size,
            entries=entries,
            raw=sum(v["bytes"] for v in entries.values()),
        )
        verify(path, manifest)
        os.link(path, target)
    return manifest


def verify(path, manifest, recover=None):
    """Verify every member. Restore only requested files to explicit, unused destinations."""
    entries = manifest["entries"]
    recover = {} if recover is None else recover
    require(
        entries and recover.keys() <= entries.keys() and len(set(recover.values())) == len(recover),
        "invalid recovery plan",
    )
    require(
        path.stat().st_size == manifest["bytes"] and digest(path) == manifest["sha256"],
        "archive mismatch",
    )
    require(sum(v["bytes"] for v in entries.values()) == manifest["raw"], "uncompressed total mismatch")
    for target in recover.values():
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
    with ZipFile(path) as z:
        require(z.namelist() == sorted(entries), "member set differs")
        for key, row in entries.items():
            safe(key)
            info = z.getinfo(key)
            require(
                info.file_size == row["bytes"] and info.external_attr >> 16 == 0o100600,
                "bad member metadata",
            )
            with z.open(key) as src:
                require(copy(src) == row, f"bad contents {key}")
        for key, target in recover.items():
            with z.open(key) as src, target.open("xb") as dst:
                require(copy(src, dst) == entries[key], f"recovery mismatch {key}")
    return len(entries)
