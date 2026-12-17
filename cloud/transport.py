"""Append-only NAS delivery for immutable PCB database snapshots."""

import contextlib
import getpass
import hashlib
import os
import re
import stat
import sys
import types
import warnings
from datetime import date
from pathlib import Path

_CLIENT_PATH = Path.home() / ".config/pcb-agent/dsm.py"
_CLIENT_HASH = os.environ.get("PCB_AGENT_DSM_SHA256", "")
_TARGET = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2})/图像/PCB-Agent-[0-9a-f]{16}/(?:part-[0-9]{4}|catalog)\.sqlite"
)


def _client():
    # Execute the verified bytes directly, without loading a stale .pyc.
    if not _CLIENT_PATH.is_file():
        raise PermissionError("未配置独立的 NAS 客户端，请参阅 cloud/README.md")
    data = _CLIENT_PATH.read_bytes()
    if hashlib.sha256(data).hexdigest() != _CLIENT_HASH:
        raise PermissionError("群晖客户端已变化，需重新核验后再连接")
    client = types.ModuleType("pcb_dsm")
    exec(compile(data, str(_CLIENT_PATH), "exec"), client.__dict__)
    return client


def probe():
    """Explicit TLS pin check only. No login or request is sent."""
    client = _client()
    with contextlib.closing(client.Pinned()) as conn:
        conn.connect()
    return dict(host=client.HOST, port=5001, root=client.ROOT, tls_verified=True)


def _secret(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        value = getpass.getpass(prompt)
    if not value:
        raise KeyboardInterrupt
    return value


def _login(client, dsm):
    dsm.conn.connect()
    dsm.conn.close()
    print(f"已确认 NAS 证书。只新增及回读 {client.HOST} 下的 {client.ROOT} 内 PCB 批次。")
    user = input("NAS 用户名（留空退出） ").strip()
    if not user:
        raise KeyboardInterrupt
    password = _secret("NAS 密码（不回显） ")
    try:
        dsm.login(user, password)
    except client.APIError as exc:
        if exc.code != 403:
            raise
        dsm.conn.close()
        dsm.login(user, password, _secret("本次动态验证码（不回显） "))
    finally:
        del password


class NAS:
    def __init__(self):
        self._dsm = None

    def __enter__(self):
        if self._dsm is not None or not sys.stdin.isatty():
            raise RuntimeError("请在本机交互终端单独启动 PCB 归档")
        client = _client()
        dsm = client.DSM()
        try:
            _login(client, dsm)
            dsm.confirm_root()
            if not (dsm.root_ok and dsm.physical and dsm.physical.endswith(client.ROOT[5:])):
                raise PermissionError("群晖授权根的实际目录无法核实")
        except BaseException:
            with contextlib.suppress(Exception):
                dsm.close()
            raise
        self._dsm = dsm
        return self

    def __exit__(self, exc_type, exc, tb):
        dsm, self._dsm = self._dsm, None
        try:
            dsm.close()
        except Exception:
            if exc_type is None:
                raise

    def publish(self, rel: str, local: Path, size: int, sha256: str):
        if self._dsm is None:
            raise RuntimeError("需先通过 NAS 上下文登录")
        match = _TARGET.fullmatch(rel)
        if not match:
            raise ValueError("超出 PCB 归档路径范围")
        date.fromisoformat(match[1])
        expected = (size, sha256)
        if type(size) is not int or size <= 0 or not re.fullmatch(r"[0-9a-f]{64}", sha256):
            raise ValueError("数据库大小或摘要无效")
        # Pin the opened file across network calls even if the pathname is replaced.
        with os.fdopen(os.open(local, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size != size:
                raise ValueError("归档原件类型或大小不符")
            digest = hashlib.sha256()
            while block := f.read(1024 * 1024):
                digest.update(block)
            if digest.hexdigest() != sha256:
                raise ValueError("归档原件摘要不符")
            previous = self._dsm.check(rel)
            if previous is not None:
                if previous != expected:
                    raise FileExistsError(f"同名归档不符，未覆盖 {rel}")
                return "reused"
            self._dsm.add(rel, Path(f"/proc/self/fd/{f.fileno()}"))
            if self._dsm.check(rel) != expected:
                raise IOError(f"新增归档未通过远端回读 {rel}")
            return "added"
