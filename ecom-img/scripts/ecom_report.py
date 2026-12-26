"""Rebuild handoff and audit views from the durable event history, never from file counts."""
from collections import Counter
import json

from ecom_delivery import rejection_path
from ecom_paths import digest, encoded, inside, read_json, require, write
from ecom_run import FINAL


def publish(run, path, content):
    """Only replace a previous projection of this run. Refuse unrelated files."""
    if path.exists():
        if path.suffix == ".jsonl":
            with path.open(encoding="utf-8") as f:
                first = f.readline()
            require(first and json.loads(first).get("run") == run.run, "清单冲突，未覆盖")
        else:
            with path.open(encoding="utf-8") as f:
                require(f.readline().strip() == f"<!-- ecom-img {run.run} -->", "报告冲突，未覆盖")
    write(path, content)


def manifest(run):
    rows = [dict(run=run.run, status="STARTED", platform=run.plan["platform"],
                 product=run.plan["product"], tool=run.tool, timestamp=run.meta("started"))]
    for e in run.sql("SELECT * FROM events ORDER BY n"):
        fig, direct = e["job"].split("-")
        data = json.loads(e["details"])
        if "revision" in data:
            data["prompt_id"] = f"{e['job']}-v{data['revision']}"
        rows.append(dict(run=run.run, timestamp=e["time"], task_id=e["attempt"], figure=fig,
                         direct="direct" + direct, status=e["status"], **data))
    publish(run, run.final(run.manifest), "".join(encoded(r) + "\n" for r in rows))


def audit(run):
    problems, good, rejections = [], [], Counter()
    for call in run.sql("SELECT * FROM calls WHERE sha IS NOT NULL ORDER BY rowid"):
        key = call["job"]
        try:
            if call["state"] in ("SAVING", "REJECTING"):
                continue
            require(digest(run.file("packets/" + call["id"] + ".json")) == call["packet_hash"],
                    "生成包变化")
            path = run.final(call["filename"])
            note = json.loads(call["review"]) if call["review"] else None
            if call["state"] in ("REVISE", "QA_FAILED"):
                rejections[key] += 1
                path = rejection_path(run, call, rejections[key])
                require(read_json(run.final("驳回/" + path.stem + ".json")) == note, "驳回记录变化")
                if run.tool == "seedream":
                    require(digest(run.final("驳回/" + path.stem + ".call.json")) ==
                            note["record_sha256"], "驳回调用记录变化")
            elif call["state"] == "PASSED" and run.tool == "seedream":
                require(digest(run.final("_records/" + path.stem + ".call.json")) ==
                        note["record_sha256"], "调用记录变化")
            require(digest(path) == call["sha"], "图片哈希变化")
            if call["state"] == "PASSED":
                good.append(key)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            problems.append(f"{key} 调用 {call['id']} {str(exc)[:300]}")
    return problems, good


def report(run):
    problems, good = audit(run)
    jobs = run.jobs()
    counts = Counter(j["status"] for j in jobs)
    total = len(jobs)
    waiting = sum(n for k, n in counts.items() if k not in FINAL)
    # Count actual submissions of a revised draft, not the number of rejected images.
    redone = run.sql("""SELECT COUNT(*) FROM events e WHERE status='REVISION'
        AND EXISTS(SELECT 1 FROM events prev WHERE prev.job=e.job AND prev.status='REVISE'
                   AND prev.attempt=e.attempt AND prev.n<e.n)
        AND EXISTS(SELECT 1 FROM events after WHERE after.job=e.job
                   AND after.status='CALLING' AND after.n>e.n)""").fetchone()[0]
    unconfirmed = sum(counts[k] for k in ("UNRESOLVED", "CALLING", "SAVING", "DOWNLOAD", "REJECTING"))
    if problems:
        result = "文件待核实"
    elif waiting:
        result = "结果待核实" if unconfirmed else "未完成"
    elif len(good) == total:
        result = "完整交付"
    elif good:
        result = "部分交付"
    else:
        result = "整套技术失败" if counts["TECHNICAL_REJECT"] == total else "无通过版本"
    lines = [f"<!-- ecom-img {run.run} -->", f"# {run.plan['product']} · {result}", "",
             f"计划 {total}，通过且文件完好 {len(good)}，验收重生派发 {redone}，"
             f"验收未通过 {counts['QA_FAILED']}，最终技术失败 {counts['TECHNICAL_REJECT']}，"
             f"未结束 {waiting}（含待核实 {unconfirmed}）。", "",
             f"工具 {run.tool}，审核范围按各图号验收包。完整记录见 {run.folder}/{run.manifest}。", ""]
    lines += ["- " + issue for issue in problems]
    if run.meta("pause"):
        lines.append("- 暂停待处理 " + run.meta("pause")["detail"])
    for j in jobs:
        if j["job"] not in good:
            label = "文件待核实" if j["status"] == "PASSED" else j["status"]
            f = run.figures[j["fig"]]
            stem = f"{j['fig']}_{run.plan['product']}_{f['name']}_direct{j['variant']:02}"
            lines.append(f"- {stem} · {label} {(j['note'] or '').strip()}")
    publish(run, inside(run.work, "REPORT.md"), "\n".join(lines) + "\n")
    return {"level": result, "passed_intact": len(good), "qa_reissued": redone,
            "unconfirmed": unconfirmed, "file_issues": len(problems), "report": "REPORT.md"}
