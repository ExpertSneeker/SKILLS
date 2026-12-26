"""Read-only manifest/cache queries; write only on explicit prepare or merge."""
import argparse
import hashlib
from collections import Counter
from pathlib import Path, PureWindowsPath
import re

from ecom_paths import (CACHE, IMAGE_EXTS, MANIFEST, PHOTOS, cli, digest, encoded,
                        inside, read_json, require, workspace, write)

FIELDS = ("facts", "completeness", "viewpoint", "occlusion", "structure_3d")
GROUP = 6


def normalized_target(rel, sha):
    """Recover the suffix of a moved, hash-bound legacy record. Never open its old path."""
    require(isinstance(rel, str) and rel, "清单目标无效")
    if PureWindowsPath(rel).is_absolute():
        parts = rel.replace("\\", "/").split("/")
        require(re.fullmatch(r"[A-Za-z]:", parts[0]) and parts.count(PHOTOS) == 1
                and not any(p in ("", ".", "..") for p in parts)
                and isinstance(sha, str) and re.fullmatch("[0-9a-fA-F]{64}", sha),
                "旧路径缺登记哈希或路径不明确，需核对清单")
        rel = "/".join(parts[parts.index(PHOTOS) + 1:])
    require(not PureWindowsPath(rel).drive and "\\" not in rel and not any(
            part in ("", ".", "..") or "禁止读取" in part
            for part in rel.split("/")), "实拍目标路径不合规")
    return rel


def registry(root):
    path = inside(root, PHOTOS + "/" + MANIFEST)
    require(path.is_file(), "缺拍摄清单，仅文字规划，勿读取原图")
    rows = read_json(path).get("files")
    require(isinstance(rows, list) and rows, "拍摄清单为空")
    files, seen = {}, set()
    for row in rows:
        rel = normalized_target(row.get("target_path"), row.get("target_sha256"))
        require(isinstance(rel, str) and Path(rel).suffix.lower() in IMAGE_EXTS
                and rel.casefold() not in seen and row.get("status") != "failed",
                "清单目标缺失、重复或格式不受支持")
        seen.add(rel.casefold())
        files[rel] = row.get("target_sha256")
    return files


def selected(files, scopes):
    if not scopes:
        return list(files)
    chosen = set()
    for scope in scopes:
        group = ([r for r in files if "/" not in r] if scope == "." else
                 [r for r in files if r == scope or r.startswith(scope.rstrip("/") + "/")])
        require(group, "指定产品范围无登记实拍")
        chosen.update(group)
    return [r for r in files if r in chosen]


def photo(root, files, rel):
    require(rel in files, "未登记实拍")
    path = inside(root, PHOTOS + "/" + rel)
    sha = digest(path)
    require(not files[rel] or files[rel].lower() == sha, f"登记目标哈希变化，需核对清单 {rel}")
    return path, sha


def cache(root, files):
    path = inside(root, PHOTOS + "/" + CACHE)
    if not path.is_file():
        return {}
    try:
        data = read_json(path)
    except (ValueError, UnicodeError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        return {}
    valid, seen = {}, set()
    for row in data["files"]:
        if not isinstance(row, dict):
            continue
        # One legacy format used relative_path. Never use this fallback on manifest rows.
        try:
            rel = normalized_target(row.get("target_path", row.get("relative_path")), row.get("sha256"))
        except ValueError:
            continue
        if not isinstance(rel, str) or rel not in files:
            continue
        if rel in seen:
            valid.pop(rel, None)
            continue
        seen.add(rel)
        if all(isinstance(row.get(k), str) and row[k].strip() for k in (*FIELDS, "sha256")):
            valid[rel] = dict(target_path=rel, sha256=row["sha256"].lower(),
                              **{k: row[k] for k in FIELDS})
            if isinstance(row.get("sample_only"), bool):
                valid[rel]["sample_only"] = row["sample_only"]
    return valid


def scan(root, scopes):
    files = registry(root)
    entries = cache(root, files)
    missing, ok, blocked = [], {}, []
    for rel in selected(files, scopes):
        try:
            path, sha = photo(root, files, rel)
        except (OSError, ValueError) as exc:
            reason = "目标不存在或不可读" if isinstance(exc, OSError) else str(exc)[:120]
            blocked.append([rel, reason])
            continue
        if rel in entries and entries[rel]["sha256"] == sha:
            ok[rel] = entries[rel]
        else:
            missing.append({"target_path": rel, "path": str(path), "sha256": sha})
    return files, ok, missing, blocked


def inventory(root, scopes):
    files, ok, missing, blocked = scan(root, scopes)
    require(not blocked, f"当前范围有 {len(blocked)} 张登记目标缺失或异常，运行 materials.py 核对")
    return files, ok, missing


def find(root, scopes, query, offset):
    """Filter cached descriptions first. Only return rows verified against today's photos."""
    files = registry(root)
    entries = cache(root, files)
    needle = query.casefold()
    # A cached photo may also carry boolean metadata such as sample_only.
    keys = [key for key in selected(files, scopes) if key in entries and
            needle in " ".join(v for v in entries[key].values() if isinstance(v, str)).casefold()]
    results, invalid = [], []
    for key in keys[offset:offset + 4]:
        try:
            _, sha = photo(root, files, key)
            require(entries[key]["sha256"] == sha, "缓存已过期")
        except (ValueError, OSError):
            invalid.append(key)
            continue
        results.append({k: v[:120] if k in FIELDS else v for k, v in entries[key].items()})
    return {"candidates": len(keys), "results": results, "invalid": invalid,
            "next": offset + 4 if offset + 4 < len(keys) else None}


def prepare(work, missing):
    if not missing:
        return {}
    batch = hashlib.sha256(encoded(missing).encode()).hexdigest()[:16]
    groups = [missing[i:i + GROUP] for i in range(0, len(missing), GROUP)]
    for i, group in enumerate(groups, 1):
        path = inside(work, f".ecom/inspect/{batch}/{i:04}.json")
        write(path, group, replace=False)
    return {"inspect": batch, "groups": len(groups), "directory": str(path.parent)}


def group_file(work, batch, group, *, answer=False):
    require(len(batch) == 16 and all(c in "0123456789abcdef" for c in batch), "无效检查批次")
    require(1 <= group <= 99999, "无效分组")
    sub = "answers/" if answer else ""
    return inside(work, f".ecom/inspect/{batch}/{sub}{group:04}.json")


def verify(root, files, request, replies):
    require(isinstance(replies, list) and 0 < len(request) == len(replies) <= GROUP, "检查结果缺项")
    verified = {}
    for row, reply in zip(request, replies):
        rel = row["target_path"]
        path, sha = photo(root, files, rel)
        require(rel not in verified and reply.get("target_path") == rel
                and reply.get("sha256") == sha == row["sha256"]
                and str(path) == row["path"], "检查记录顺序、文件或哈希不匹配")
        require(all(isinstance(reply.get(k), str) and reply[k].strip() and len(reply[k]) <= 400
                    for k in FIELDS), "缺少检查字段或单项超过 400 字符")
        verified[rel] = dict(target_path=rel, sha256=sha, **{k: reply[k] for k in FIELDS})
        if "sample_only" in reply:
            require(isinstance(reply["sample_only"], bool), "sample_only 需要布尔值")
            verified[rel]["sample_only"] = reply["sample_only"]
    return verified


def stage(root, work, batch, group, replies):
    """The optional cataloger writes only its own result, never the shared cache."""
    request = read_json(group_file(work, batch, group))
    confirmed = verify(root, registry(root), request, replies)
    target = group_file(work, batch, group, answer=True)
    write(target, list(confirmed.values()), replace=False)
    return {"batch": batch, "group": group, "staged": len(confirmed)}


def merge(root, work, batch, group, replies=None, last=None):
    """Only the parent can publish. Re-verify all parts before committing any of them."""
    last = group if last is None else last
    require(0 <= last - group < 3 and (replies is None or group == last), "一次仅合并连续 1～3 组")
    files = registry(root)
    entries = cache(root, files)
    additions = {}
    for current in range(group, last + 1):
        request = read_json(group_file(work, batch, current))
        supplied = (read_json(group_file(work, batch, current, answer=True))
                    if replies is None else replies)
        part = verify(root, files, request, supplied)
        require(not additions.keys() & part.keys(), "检查组之间有重复文件")
        additions.update(part)
    entries.update(additions)
    write(inside(root, PHOTOS + "/" + CACHE),
          {"files": [entries[rel] for rel in files if rel in entries]})
    return {"merged": len(additions), "cache_rows": len(entries)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path.cwd())
    p.add_argument("--work", default="output")
    p.add_argument("--scope", action="append", help="已确认的 target_path 目录或文件，可重复")
    p.add_argument("--offset", type=int, default=0)
    cmd = p.add_mutually_exclusive_group()
    cmd.add_argument("--folders", action="store_true", help="只读清单，分页统计一级目录")
    cmd.add_argument("--find", metavar="TEXT", help="按事实或视角筛选已验证记录")
    cmd.add_argument("--prepare", action="store_true", help="仅生成模式，写入未命中分组")
    cmd.add_argument("--merge", nargs=3, metavar=("BATCH", "GROUP", "REPLY_JSON"))
    cmd.add_argument("--stage", nargs=3, metavar=("BATCH", "GROUP", "REPLY_JSON"))
    cmd.add_argument("--collect", nargs=3, metavar=("BATCH", "FIRST", "LAST"))
    a = p.parse_args()
    require(a.offset >= 0, "offset 无效")
    if a.folders:
        dirs = Counter(r.split("/")[0] if "/" in r else "." for r in registry(a.root))
        return {"total": len(dirs), "folders": list(dirs.items())[a.offset:a.offset + 16]}
    if a.merge or a.stage:
        batch, number, replies = a.merge or a.stage
        action = merge if a.merge else stage
        data = read_json(replies)
        require(isinstance(data, list), "回执须为非空数组")
        return action(a.root, workspace(a.root, a.work), batch, int(number), data)
    if a.collect:
        batch, first, last = a.collect
        return merge(a.root, workspace(a.root, a.work), batch, int(first), last=int(last))
    if a.find is not None:
        return find(a.root, a.scope, a.find, a.offset)
    files, ok, missing, blocked = scan(a.root, a.scope)
    result = {"registered": len(files), "in_scope": len(ok) + len(missing) + len(blocked),
              "cached": len(ok), "missing": len(missing), "blocked": len(blocked)}
    if blocked:
        result["blocked_sample"] = [[k[:220], reason] for k, reason in blocked[a.offset:a.offset+3]]
    if a.prepare:
        result.update(prepare(workspace(a.root, a.work), missing))
    else:
        result["sample_missing"] = [r["target_path"] for r in missing[a.offset:a.offset + GROUP]]
    return result


if __name__ == "__main__":
    cli(main)
