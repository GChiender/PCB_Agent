"""Fetch pinned PCB source snapshots and chip datasheets without executing them."""

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import tempfile
import time
import urllib.error
import urllib.request
import zipfile


# Repository, selected ref, peeled commit, size and digest of the downloaded ZIP.
PINS = """
biosshot/kicad-copilot v0.1.2 7a27d6c32ee3c8297c82aa180e14313e2e94f199 6127226 cf3f284b7657d68ae731a6fe3b710ad2231a1373f76d79f7bf86c9f2afa898d1
Gordian-EDA/agent main fb5364ba3b75c1c2fef9000aa0aace42828ff9dd 73771309 24873b6ffc87c4f928915945c5a15faaff70a797e738ce8945c37a6cc92545af
mixelpixx/KiCAD-MCP-Server v2.10.0 069e08bf48f44dc8ff648841eb76273d059b7e5d 2221390 877c5ba244f13ce2b4e8c41963ba1d4a022d497dd57b9f3aa61aa1b0e438ae0d
biosshot/easyeda-copilot v1.3.3 7c8dfe521bb8330a2c0f73c17ad94ff5c1da7c89 27151201 6045a1abed1291a36e28bdee1ec656fa34b1fd11244e1a5a40332113b6a75410
circuit-synth/circuit-synth v0.12.1 f52f491b57ff1b95d9acbcc48d3323f5be8ad96a 7706381 d489469b66b30919724efc94d01bdd30a54f557b4171527b871a325d0aedb9e2
2AMLogic/kicad-tools v0.35.0 8e42f6df3b7bfb2514a2e27f55cdd9c466fe6268 160479877 8bcdec012c86fe7635a84df2594b1ce03388e1ca10a287c913b4c56bfc388e24
drandyhaas/KiCadRoutingTools v0.24.18 e63874dfa7dd5845fb3fb1e4b51c823b40d36faf 37830076 334dc36ffb59395278a15a050c5b156dc61afd1a73a3af48fff22568668cb611
freerouting/freerouting v2.6.0 aa7d6c0a0dc8b2e861fe20a501839ac5a6a79519 1061540406 3eb18365c43f2f5a7b9b2b84feddba2c684c6cff534921115eee736debb35a23
tscircuit/tscircuit v0.0.3366 93be0cd272e2e1d8c65666f1a1ec2872350c2cf2 922637 5558abe97c43aaa9603db314cc08310a657b3e664beb9c6eaf4d970f5042bd65
uPesy/easyeda2kicad.py v1.0.1 20c754d0fc1fec94e7fab2112b66ea576e8db369 853650 941f7052e2065e3a3d1b87dae72f41617639f4b2ad48240e70a9ecac611c90f8
""".strip()

FILES = []
for pin in PINS.splitlines():
    repo, version, commit, size, digest = pin.split()
    FILES.append(
        dict(
            kind='source',
            project=repo,
            version=version,
            commit=commit,
            path=f'archives/{repo.replace("/", "--")}.zip',
            url=f'https://codeload.github.com/{repo}/zip/{commit}',
            bytes=int(size),
            sha256=digest,
        )
    )
FILES += [
    dict(
        kind='datasheet',
        project='ATmega328P',
        version='DS40002061B',
        commit=None,
        path='datasheets/ATmega328P-DS40002061B.pdf',
        url='https://ww1.microchip.com/downloads/en/DeviceDoc/ATmega48A-PA-88A-PA-168A-PA-328-P-DS-DS40002061B.pdf',
        bytes=33319446,
        sha256='b9b9d83cda56a95d999ea8d54fe5a540748ae9020e5e7ae19b913d384ba9320e',
    ),
    dict(
        kind='datasheet',
        project='RP2350',
        version='Release 9, f6dffdf503a8',
        commit=None,
        path='datasheets/RP2350-release9.pdf',
        url='https://datasheets.raspberrypi.com/rp2350/rp2350-datasheet.pdf',
        bytes=11097563,
        sha256='b048edd5bed92643912697e04c70f3e482c9b7db88375863d21faf1cae09c537',
    ),
]
CHUNK = 1024 * 1024


def verify_file(path, entry):
    """Verify length and digest before interpreting a PDF header or checking ZIP records."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size != entry['bytes']:
        raise ValueError(f'文件不存在、类型或大小不符 {path}')
    sha = hashlib.sha256()
    with path.open('rb') as src:
        while chunk := src.read(CHUNK):
            sha.update(chunk)
        if sha.hexdigest() != entry['sha256']:
            raise ValueError(f'SHA-256 不符 {path}')
        if entry['commit'] is None:
            src.seek(0)
            header = src.read(8)
            src.seek(max(0, entry['bytes'] - 1024))
            if not header.startswith(b'%PDF-') or not src.read().rstrip().endswith(b'%%EOF'):
                raise ValueError(f'PDF 文件不完整 {path}')
            return
    with zipfile.ZipFile(path) as zf:
        if zf.comment != entry['commit'].encode('ascii') or not zf.infolist() or zf.testzip():
            raise ValueError(f'代码提交或 ZIP 完整性不符 {path}')


def fetch(path, entry):
    """Bound disk usage to the pinned file size and publish only checked files."""
    with tempfile.TemporaryDirectory(dir=path.parent, prefix='.collect-') as work:
        tmp = Path(work) / 'response'
        media_type = 'application/pdf' if entry['commit'] is None else 'application/zip'
        request = urllib.request.Request(
            entry['url'],
            headers={'User-Agent': 'PCB-Agent/1.0 (project archive)', 'Accept': media_type},
        )
        for attempt in range(3):
            try:
                with (
                    urllib.request.urlopen(request, timeout=120) as src,
                    tmp.open('wb') as dst,
                ):
                    total = 0
                    while chunk := src.read(CHUNK):
                        total += len(chunk)
                        if total > entry['bytes']:
                            raise ValueError(f'上游文件大小超过固定值 {path.name}')
                        dst.write(chunk)
                if total != entry['bytes']:
                    raise http.client.IncompleteRead(b'', entry['bytes'] - total)
                break
            except (
                urllib.error.URLError,
                TimeoutError,
                ConnectionError,
                http.client.IncompleteRead,
            ) as exc:
                if attempt == 2 or isinstance(exc, urllib.error.HTTPError) and exc.code < 500:
                    raise
                time.sleep(2**attempt)
        verify_file(tmp, entry)
        os.link(tmp, path)


def catalogue():
    return dict(schema=1, files=FILES, count=len(FILES), bytes=sum(e['bytes'] for e in FILES))


def collect(root, verify_only=False):
    """A previous attempt may be resumed. Reject extra files, symlinks and conflicts."""
    root = Path(root)
    if root.is_symlink():
        raise ValueError(f'临时目录不可为软链接 {root}')
    if not verify_only:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not root.is_dir():
        raise ValueError(f'目录不存在 {root}')
    manifest = root / 'source-manifest.json'
    expected = {root / e['path'] for e in FILES}
    allowed = expected | {path.parent for path in expected} | {manifest}
    for item in root.rglob('*'):
        if item.is_symlink() or item not in allowed:
            raise ValueError(f'临时目录含未知文件或软链接 {item}')
    result = catalogue()
    raw = (json.dumps(result, indent=2, ensure_ascii=False) + '\n').encode()
    if manifest.exists() and (not manifest.is_file() or manifest.read_bytes() != raw):
        raise ValueError(f'已有清单不匹配 {manifest}')
    for entry in FILES:
        path = root / entry['path']
        if verify_only or path.exists() or manifest.exists():
            verify_file(path, entry)
        else:
            path.parent.mkdir(mode=0o700, exist_ok=True)
            fetch(path, entry)
        print(f"已核验 {entry['path']}  {entry['bytes']} B", flush=True)
    if not manifest.exists():
        if verify_only:
            raise ValueError('尚未生成完整清单')
        with tempfile.TemporaryDirectory(dir=root, prefix='.collect-') as work:
            tmp = Path(work) / 'manifest'
            tmp.write_bytes(raw)
            os.link(tmp, manifest)
    return result


def main():
    parser = argparse.ArgumentParser(description='PCB 参考源码与原厂手册的临时采集和验证')
    parser.add_argument('--out', type=Path, required=True, help='新建或接续专用临时目录')
    parser.add_argument('--verify-only', action='store_true', help='离线核实清单与所有原件')
    args = parser.parse_args()
    try:
        result = collect(args.out, args.verify_only)
    except (OSError, ValueError, zipfile.BadZipFile, http.client.HTTPException) as exc:
        parser.exit(2, f'采集未完成 · {exc}\n')
    print(f"合计 {result['count']} 份，{result['bytes']} 字节。仅在指定目录核验，未上传。")


if __name__ == '__main__':
    main()
