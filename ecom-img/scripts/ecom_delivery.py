"""File receipts, visual decisions and recovery. No network, synthesis or image editing."""
from datetime import datetime, timezone
import json
import hashlib
import os
from pathlib import Path
import shutil

from PIL import Image

from ecom_packets import review_packet
from ecom_paths import (atomic_file, digest, encoded, inside, read_json, require, text,
                        write)
from ecom_run import now


def inspect_image(path):
    with Image.open(path) as image:
        ext = {"PNG": ".png", "JPEG": ".jpg"}.get(image.format)
        require(ext and not getattr(image, "is_animated", False), "不支持该图片格式")
        require(path.suffix.lower().replace(".jpeg", ".jpg") == ext, "扩展名与实际格式不符")
        image.verify()
    with Image.open(path) as image:
        image.load()
        width, height = image.size
        require(width > 0 and height > 0, "尺寸无效")
    return width, height


def packet_for(run, call):
    path = run.file("packets/" + call["id"] + ".json")
    require(digest(path) == call["packet_hash"], "调用包已变化")
    return read_json(path)


def seed_record(run, packet):
    out = run.final(packet["filename"] + ".png")
    path = run.final("_records/" + out.stem + ".call.json")
    record = read_json(path)
    require(Path(record["output_path"]) == out and record["size"] == packet["resolution"]
            and record["prompt_sha256"] == hashlib.sha256(packet["prompt"].encode()).hexdigest()
            and [(Path(i["path"]), i["sha256"]) for i in record["inputs"]] ==
                [(Path(i["path"]), i["sha256"]) for i in packet["inputs"]]
            and record["attempt_count"] in (1, 2), "Seedream 记录与调用包不匹配")
    return record


def check_source(run, call, source, packet):
    require(source.is_absolute() and source.is_file() and not source.is_symlink(), "需明确源文件绝对路径")
    path = source.resolve()
    require(path == source and path.suffix.lower() in (".png", ".jpg", ".jpeg"), "异常源路径")
    if run.tool == "seedream":
        record = seed_record(run, packet)
        require(path == Path(packet["output"]) and record["state"] == "completed"
                and digest(path) == record["output_sha256"], "Seedream 结果未完成或哈希不符")
    else:
        if run.tool == "agy":
            home = Path.home() / ".gemini" / "antigravity" / "brain"
            require(path.stem == packet["ImageName"] or path.stem.startswith(packet["ImageName"] + "_"),
                    "AGY ImageName 不匹配")
        else:
            home = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "generated_images"
            require(path.suffix.lower() == ".png", "ImageGen 只接收原生 PNG")
        require(path.is_relative_to(home.resolve()), "来源不在当前适配器的结果目录")
        require(not any(Path(row[0]) == path for row in run.sql(
            "SELECT source FROM calls WHERE source IS NOT NULL")), "该源文件已归属其他调用")
    stamp = path.stat().st_mtime
    require(datetime.fromisoformat(call["started"]).timestamp() - 2 <= stamp
            <= datetime.now(timezone.utc).timestamp() + 2, "源时间与本次调用不符")
    return path


def copy_verified(source, dest, sha):
    """Replayable publish. Do not replace an existing file or unlink an unverified source."""
    if not dest.exists():
        require(source.is_file() and digest(source) == sha, "源已变化或丢失，暂停保存")
        with source.open("rb") as src, atomic_file(dest, replace=False) as out:
            shutil.copyfileobj(src, out)
    require(digest(dest) == sha, "目标冲突或已损坏，未覆盖")


def move_verified(source, dest, sha):
    copy_verified(source, dest, sha)
    if source.exists():
        require(digest(source) == sha, "文件已变化，暂停归档")
        source.unlink()


def save(run, attempt, source):
    call = run.call(attempt)
    require(call["state"] in ("CALLING", "UNRESOLVED", "DOWNLOAD"), "该调用不等待保存")
    packet = packet_for(run, call)
    path = check_source(run, call, Path(source), packet)
    sha = digest(path)
    w, h = inspect_image(path)
    filename = call["filename"] + path.suffix.lower()
    if run.tool != "seedream":
        require(not run.final(filename).exists(), "同名文件已存在")
    run.sql("UPDATE calls SET source=?,sha=?,filename=?,width=?,height=? WHERE id=?",
            (str(path), sha, filename, w, h, attempt))
    run.change(call["job"], "SAVING")
    run.fence()
    recover(run, attempt)


def recover(run, attempt):
    call = run.call(attempt)
    key = call["job"]
    job = run.job(key)
    path = run.final(call["filename"])
    if call["state"] == "REJECTING":
        archive(run, call, path)
        return
    require(call["state"] == "SAVING", "没有待恢复的本地操作")
    copy_verified(Path(call["source"]), path, call["sha"])
    require(inspect_image(path) == (call["width"], call["height"]), "目标尺寸变化")
    packet = review_packet(run.plan, run.figures[job["fig"]], run.draft(key), path, attempt)
    packet["image_sha256"] = call["sha"]
    write(run.file("reviews/" + attempt + ".json"), packet, replace=False)
    run.change(key, "SAVED")
    run.set_meta("streak", [])
    run.event(key, "SAVED", target_path=str(path), target_sha256=call["sha"],
              source_path=call["source"], source_sha256=call["sha"], width=call["width"],
              height=call["height"], call_start=call["started"], revision=call["revision"],
              image_name="ec_" + attempt if run.tool == "agy" else path.stem)


def rejection_path(run, call, n):
    name = Path(call["filename"])
    return run.final(f"驳回/{name.stem}-驳回-r{n}{name.suffix}")


def archive(run, call, path):
    key = call["job"]
    number = run.job(key)["qa"] + 1
    dest = rejection_path(run, call, number)
    note = json.loads(call["review"])
    if run.tool == "seedream":
        record = run.final("_records/" + path.stem + ".call.json")
        target = run.final("驳回/" + dest.stem + ".call.json")
        move_verified(record, target, note["record_sha256"])
    sidecar = run.final("驳回/" + dest.stem + ".json")
    write(sidecar, note, replace=False)
    move_verified(path, dest, call["sha"])
    run.event(key, "QA_REJECTED", rejected_path=str(dest), target_sha256=call["sha"],
              revision=call["revision"], rejection=number, checks=note["checks"])
    failures = {k: v[1] for k, v in note["checks"].items() if v[0] == "fail"}
    status = "QA_FAILED" if number == 3 else "REVISE"
    run.sql("UPDATE jobs SET qa=? WHERE job=?", (number, key))
    run.change(key, status, " | ".join(k + " " + v for k, v in failures.items()),
               ",".join(sorted(failures)))
    run.event(key, status, failed=list(failures))


def review(run, reply):
    attempt = reply["attempt"]
    call = run.call(attempt)
    key = call["job"]
    require(call["state"] == "SAVED", "只验收已保存的当前调用")
    path = run.final(call["filename"])
    require(digest(path) == call["sha"], "成图发生变化，不能使用旧验收")
    fig = run.figures[run.job(key)["fig"]]
    expected = review_packet(run.plan, fig, run.draft(key), path, attempt)
    require(read_json(run.file("reviews/" + attempt + ".json")) ==
            dict(expected, image_sha256=call["sha"]), "验收包已变化")
    for actual in run.draft(key)["inputs"]:
        if actual["role"] in ("edit target", "detail/structure"):
            relative = Path(actual["path"]).relative_to(run.root).as_posix()
            require(digest(inside(run.root, relative)) == actual["sha256"],
                    "验收所依据的实拍已经变化，请先核实")
    checks = reply["checks"]
    require(isinstance(checks, dict) and set(checks) == set(expected["checks"]), "验收项缺失或超出范围")
    for name, pair in checks.items():
        require(isinstance(pair, list) and len(pair) == 2 and pair[0] in ("pass", "fail", "na")
                and text(pair[1], name, 160), "需逐项给出结论和视觉依据")
        if name in ("proof", "copy", "dimensions", "color", "fit") or (
                name == "shape" and (fig["frame"] == "whole" or fig["kind"] == "主图")):
            require(pair[0] != "na", f"{name} 是本图必验项，不能略过")
    rejected = any(v[0] == "fail" for v in checks.values())
    note = dict(attempt=attempt, checks=checks, revision=call["revision"], source=call["source"],
                sha256=call["sha"], time=now())
    if run.tool == "seedream":
        note["record_sha256"] = digest(run.final("_records/" + path.stem + ".call.json"))
    run.sql("UPDATE calls SET review=?,reviewed=? WHERE id=?", (encoded(note), note["time"], attempt))
    if rejected:
        run.change(key, "REJECTING")
        run.fence()
        recover(run, attempt)
    else:
        run.change(key, "PASSED")
        run.event(key, "PASSED", target_path=str(path), target_sha256=call["sha"], checks=checks)


def failure(run, attempt, kind, reason):
    """Unknown is never a retry signal. A quota pause needs affirmative proof of no result."""
    call = run.call(attempt)
    key = call["job"]
    job = run.job(key)
    require(call["state"] in ("CALLING", "UNRESOLVED", "DOWNLOAD"), "该调用不等待结果")
    reason = text(reason, "reason", 240)
    require(kind in ("quota", "invalid", "unknown", "download", "technical", "no_image", "not_sent"),
            "未识别的错误类型")
    if call["state"] == "DOWNLOAD":
        require(kind == "download", "仅恢复已生成的下载")
    record = None
    if run.tool == "seedream" and kind != "unknown":
        packet = packet_for(run, call)
        if run.final("_records/" + packet["filename"] + ".call.json").exists():
            record = seed_record(run, packet)
            if kind == "download":
                require(record["state"] == "download_pending", "没有待下载记录")
            else:
                require(record["state"] == "failed" and kind != "not_sent",
                        "Seedream 结果不可判为明确失败")
        else:
            require(kind in ("invalid", "quota", "not_sent"), "缺乏 Seedream 调用证据")
    if kind in ("quota", "invalid"):
        run.set_meta("pause", {"reason": kind, "detail": reason})
    if kind == "unknown":
        status = "UNRESOLVED"
    elif kind == "download":
        require(record, "只有 Seedream 可按记录下载")
        pending = record.get("pending_output") and Path(packet["output"]).is_file()
        status = "DOWNLOAD" if pending or record["download_attempt_count"] < 2 else "TECHNICAL_REJECT"
    elif not record and kind in ("quota", "invalid", "not_sent"):
        status = "READY"
    else:
        retry = not job["tech"]
        if record:
            retry = retry and record.get("retry_eligible") and record["attempt_count"] == 1
        status = ("TECH_EDIT" if record else "TECH_RETRY") if retry else "TECHNICAL_REJECT"
        if retry:
            run.sql("UPDATE jobs SET tech=1 WHERE job=?", (key,))
        if kind in ("technical", "no_image"):
            recent = (run.meta("streak") + [kind])[-2:]
            run.set_meta("streak", recent)
            if recent == [kind, kind]:
                run.set_meta("pause", {"reason": "repeated_" + kind, "detail": reason})
    run.change(key, status, reason, kind)
    run.event(key, status, reason=reason, kind=kind)


def resume(run, note):
    require(run.meta("pause"), "没有待解除的暂停")
    run.set_meta("pause", None)
    run.set_meta("streak", [])
    run.event(run.jobs()[0]["job"], "RESUMED", detail=text(note, "note", 240))
