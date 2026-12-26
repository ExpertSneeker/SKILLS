"""Shared path and JSON handling for the offline ecom-img helpers."""
import contextlib
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
from pathlib import Path, PureWindowsPath

PHOTOS = "2560px拍摄图"
MANIFEST = "_manifest.json"
CACHE = "_inspection_cache.json"
IMAGE_EXTS = {".jpg", ".jpeg", ".png"}
RESERVED = {PHOTOS, "产品拍摄原图", "面料&色块图", "检测报告", "需求表"}


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def text(value, name, limit=500):
    require(isinstance(value, str) and 0 < len(value.strip()) <= limit and "\x00" not in value,
            f"缺少或过长的字段 {name}（最多 {limit} 字符）")
    return value.strip()


def component(value):
    name = text(value, "name", 255)
    require(len(name.encode("utf-16-le")) <= 510, "路径分段过长")
    require(name == value and not name.endswith(".") and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            and not re.match(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)", name, re.I),
            "文件名或目录名无效")
    return name


def inside(root, relative):
    """Never follow symlinks/junctions, including ones pointing back into root."""
    require(isinstance(relative, str) and "\\" not in relative and
            not PureWindowsPath(relative).drive, "路径必须为相对 POSIX 路径")
    base = Path(root).resolve()
    path = base
    for part in relative.split("/"):
        path = path / component(part)
        require(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
                "不允许符号链接或目录联接")
    require(path.resolve().is_relative_to(base) and path.resolve() != base, "路径越界")
    return path


def workspace(root, work):
    require(not component(work).startswith(".") and work not in RESERVED and
            not any(w in work for w in ("原图", "禁止读取")), "不能使用该工作区")
    return inside(root, work)


def read_json(path):
    if str(path) == "-":
        return json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as fp:
        for block in iter(lambda: fp.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


@contextlib.contextmanager
def atomic_file(path, *, replace=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as out:
            yield out
            out.flush()
            os.fsync(out.fileno())
        if replace:
            os.replace(tmp, path)
        else:
            os.link(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def write(path, value, *, replace=True):
    if isinstance(value, bytes):
        data = value
    else:
        data = (value if isinstance(value, str) else encoded(value)).encode("utf-8")
    if not replace and Path(path).exists():
        require(Path(path).is_file() and Path(path).read_bytes() == data,
                f"同名文件内容冲突，未覆盖 {path.name}")
        return
    with atomic_file(path, replace=replace) as fp:
        fp.write(data)


def cli(main):
    try:
        result = main()
        if result is not None:
            print(encoded(result))
    except (ValueError, OSError, KeyError, TypeError, IndexError, AttributeError, sqlite3.Error) as exc:
        print(encoded({"error": str(exc)[:360]}), file=sys.stderr)
        raise SystemExit(2) from None
