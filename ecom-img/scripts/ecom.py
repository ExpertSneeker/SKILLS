"""Offline ecom-img coordinator. One writer, no model calls. See references/runtime.md."""
import argparse
from pathlib import Path
import re

from ecom_delivery import failure, recover, resume, review, save
from ecom_packets import coverage, merged_variants, stacked_copy
from ecom_paths import cli, encoded, read_json, require
from ecom_report import manifest, report
from ecom_run import Run, create


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", default=Path.cwd(), type=Path)
    p.add_argument("--work", default="output")
    p.add_argument("--brief", action="store_true", help="只回下个动作、必要编号及当前构图摘要")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("guide", help="仅读技能内的参考读法、美术方向和三版构图")
    for cmd, args in {"coverage": "json", "init": "json", "freeze": "figure json", "revise": "job json",
                      "start": "figure", "save": "attempt source", "receipt": "json", "review": "json",
                      "fail": "attempt kind reason", "recover": "attempt", "resume": "note",
                      "status": "", "report": "", "handoff": ""}.items():
        sc = sub.add_parser(cmd)
        for arg in args.split():
            sc.add_argument(arg)
    preview = sub.add_parser("preview", help="只读预览图序或单图合并后的构图，不调用生图")
    preview.add_argument("plan")
    preview.add_argument("figure", nargs="?")
    preview.add_argument("packet", nargs="?")
    preview.add_argument("--offset", type=int, default=0, help="图序起始行，从 0 计")
    show = sub.add_parser("show")
    show.add_argument("key", help="图号或任务号，例如 04 或 04-01")
    show.add_argument("--part", choices=("figure", "variant", "prompt", "review", "overview", "rhythm"),
                      default="figure")
    show.add_argument("--offset", type=int, default=0)
    return p


def guide():
    """Read complete, named sections, independent of line numbers and the product workspace."""
    refs = Path(__file__).resolve().parents[1] / "references"
    sections = {}
    for name, headings in (("buyer-intent", ("参考图的表达",)),
                           ("design-and-prompt", ("美术方向与整套节奏", "三版差异与单版完整"))):
        source = (refs / (name + ".md")).read_text(encoding="utf-8-sig")
        parts = {part.partition("\n")[0]: part.partition("\n")[2].strip()
                 for part in source.split("\n## ")[1:]}
        for title in headings:
            require(parts.get(title), "找不到设计章节：" + title)
            sections[title] = parts[title]
    return sections


def excerpt(value, limit):
    line = " ".join(value.split())
    if len(line) <= limit:
        return line
    tail = limit // 3
    left, right = limit - tail - 1, len(line) - tail
    # A truncated colour can look like a valid, different shorthand colour.
    if "#" in line:
        for colour in re.finditer(r"#[0-9A-Fa-f]{6}", line):
            if colour.start() < left < colour.end():
                left = colour.start()
            if colour.start() < right < colour.end():
                right = colour.end()
    return line[:left].rstrip() + "…" + line[right:].lstrip()


def preview(plan, figure=None, packet=None, offset=0):
    """Bounded planning notes only. No workspace, validation of assets or aesthetic scoring."""
    require(offset >= 0, "offset 无效")
    require((figure is None) == (packet is None), "单图预览需同时指定图号和版本文件")
    figures = plan["figures"]
    defaults = plan.get("defaults", {})
    if figure is None:
        rows = []
        for item in figures[offset:offset + 8]:
            fig = {**defaults, **item}
            rows.append([excerpt(fig["id"], 8), excerpt(fig.get("proof", ""), 88),
                         excerpt(fig.get("reading") or fig.get("goal", ""), 96)])
        return {"total": len(figures), "rows": rows}

    require(not offset, "单图预览不使用 offset")
    matches = [f for f in figures if f["id"] == figure]
    require(len(matches) == 1, "找不到唯一图号")
    fig = {**defaults, **matches[0]}
    require(isinstance(packet["variants"], list) and 1 <= len(packet["variants"]) <= 3,
            "预览一张图的 1 至 3 版")
    versions = merged_variants(plan, packet)
    common = {}
    variants = [{"direct": i} for i in range(1, len(versions) + 1)]
    # Leave space for the shared visual direction without growing a three-version preview.
    limits = {"layout": 144, "view": 50, "style": 64}
    if fig.get("copy"):
        limits.update(copy_layout=88, font=72)
    if fig.get("colors"):
        limits["color_detail"] = 84
    for field, limit in limits.items():
        values = [v.get(field) or "" for v in versions]
        if not any(values):
            continue
        if len(values) > 1 and len(set(values)) == 1:
            common[field] = excerpt(values[0], limit)
        else:
            for row, value in zip(variants, values):
                row[field] = excerpt(value, limit)
    zones = [c["zone"] for c in fig.get("colors", [])]
    return {"figure": figure, **({"visual": lead(plan["visual"], 80)} if plan.get("visual") else {}),
            "proof": excerpt(fig.get("proof", ""), 160),
            "goal": excerpt(fig.get("goal", ""), 100), "reading": excerpt(fig.get("reading") or "", 100),
            "zones": excerpt(" / ".join(zones), 150), "copy_count": len(fig.get("copy", [])),
            "common": common, "variants": variants}


def show(run, key, part, offset):
    require(offset >= 0, "offset 无效")
    if part == "rhythm":
        # Only the same direct in the current run. Never infer a draft from a neighbouring job.
        require(not offset, "相邻图预览不使用 offset")
        current = run.job(key)
        ids = list(run.figures)
        index = ids.index(current["fig"])
        rows = []
        for fid in ids[max(0, index - 2):index + 3]:
            fig = run.figures[fid]
            job = run.job(f"{fid}-{current['variant']:02}")
            row = {"job": job["job"], "revision": job["revision"]}
            if job["revision"]:
                data = run.draft(job["job"], "variant")
                row["layout"] = excerpt(data["layout"], 108)
                row["style"] = excerpt(data["style"], 48)
                if fig.get("copy"):
                    row["copy_layout"] = excerpt(data["copy_layout"], 64)
                    row["font"] = excerpt(data["font"], 58)
            else:
                row["plan"] = excerpt(fig.get("reading") or fig["goal"], 108)
            rows.append(row)
        return {"focus": key, "rows": rows}
    if part == "overview":
        items = list(run.figures.values())
        return {"total": len(items), "rows": [[i["id"], i["question"][:100], i["proof"][:120]]
                                             for i in items[offset:offset + 8]]}
    if part == "figure":
        spec = run.figures[key]
        value = {**{k: run.plan[k] for k in ("product", "dimensions", "facts", "unit", "language")},
                 **spec, "shared": run.plan.get("shared", {})}
    elif part == "review":
        value = run.call(run.job(key)["attempt"])["review"]
    elif part == "prompt":
        value = run.draft(key)["prompt"]
    else:
        value = run.draft(key, "variant")
    content = value if isinstance(value, str) else encoded(value)
    return {"text": content[offset:offset+2400],
            "next_offset": offset + 2400 if len(content) > offset + 2400 else None}


def lead(value, limit):
    """Cards show the beginning only. Never splice a directive onto an unrelated ending."""
    line = " ".join(value.split())
    if len(line) <= limit:
        return line
    head = re.sub(r"#[0-9a-fA-F]{0,5}$", "", line[:limit - 1])
    return head.rstrip() + "…"


def composition(fig, previous=None, upcoming=None):
    focus = {"aim": lead(fig["proof"], 54)}
    if fig.get("refs"):
        focus["ref"] = lead(" / ".join(r["form"] for r in fig["refs"]), 55)
    reading = fig.get("reading")
    focus["reading"] = (lead(reading, 58) if isinstance(reading, str) and reading.strip()
                        else "先说出本图什么最抓眼，怎样带到卖点。指定形式照做。")
    for name, other in (("prev", previous), ("next", upcoming)):
        if other:
            idea = other.get("reading")
            focus[name] = lead(idea if isinstance(idea, str) and idea.strip() else other["goal"], 36)
    if fig["frame"] == "detail":
        focus["detail"] = "只写拍法，按需补成品局部，勿传独立样片。核对配色。"
    return focus


def differences(values, limit):
    """Show meaningful overrides when a long common lead would make them look identical."""
    if len(set(values)) == 1:
        return lead(values[0], limit)
    rows = [lead(v, limit) for v in values]
    if len(set(rows)) == len(set(values)):
        return rows
    # Only remove a prefix all variants share. Avoid cutting a colour in two.
    first, last = min(values), max(values)
    size = next((i for i, (a, b) in enumerate(zip(first, last)) if a != b), len(first))
    if size < limit - 1:
        return rows
    prefix = re.sub(r"#[0-9a-fA-F]{0,5}$", "", first[:size])
    return {"shared": lead(prefix, limit),
            "each": [lead(v[len(prefix):], limit) for v in values]}


def treatment(fig, versions):
    """Summarise only the effective fields. A shared string appears once, lists follow job order."""
    card = {}
    for field, limit in (("layout", 46), ("style", 26), ("copy_layout", 30), ("font", 28)):
        if field in ("copy_layout", "font") and not fig["copy"]:
            continue
        card[field] = differences([v[field] for v in versions], limit)
    if fig["frame"] == "detail" or fig.get("color_mode") == "original":
        card["photos"] = [sum("photo" in src for src in v["inputs"]) for v in versions]
        card["color"] = fig.get("color_mode", "target") if fig.get("colors") else "none"
    return card


def nearby_layouts(run, fid):
    """Compare only after composing. Do not seed a new design with the previous A version."""
    ids = list(run.figures)
    pos = ids.index(fid)
    if not pos:
        return []
    previous = run.jobs(ids[pos - 1])
    if not previous or not all(row["revision"] for row in previous):
        return []
    # Unlabelled, de-duplicated glimpses. The same three layouts in any order give
    # the same reminder. Keep the actual job order intact in before_start.
    return sorted({lead(run.draft(row["job"], "variant")["layout"], 27) for row in previous})


def art_brief(run, result):
    """Return only on planning edges, outside the database, handoff and worker packets."""
    if result.get("next") not in ("freeze", "start") or result.get("pause"):
        return {}
    fid = result["figure"]
    fig = run.figures[fid]
    if result["next"] == "freeze":
        ids = list(run.figures)
        i = ids.index(fid)
        focus = composition(fig, run.figures[ids[i-1]] if i else None,
                            run.figures[ids[i+1]] if i+1 < len(ids) else None)
        if run.plan.get("visual"):
            focus["visual"] = lead(run.plan["visual"], 80)
        focus["each"] = ("参考只取表达。放大最打动人的关系，缩小看明暗、字形和主体怎样呼应。"
                         "同样准确时选更有感染力的。先画面后编号，每版合写 layout 和 style，保留有用的重复。")
        if stacked_copy(run.plan["platform"], fig):
            focus["spacing"] = "按上下贴接排字。靠边大字试留半个自身字高，小字约一字高，按疏密调，已有留空不叠加，背景可满幅。"
        return {"compose": focus}
    versions = [run.draft(job, "variant") for job in result["jobs"]]
    card = treatment(fig, versions)
    check = "缩小看，最抢眼的一处有没有把卖点带出来？保留固定要求与有用的共性。核对证据、光源和字色，冲突先 revise。"
    if len(versions) > 1 and isinstance(card["layout"], str):
        check = "构图共用。比色、固定要求或有助理解就保留。若遗漏本图证据，先 revise。"
    if fig["frame"] == "detail" and 1 in card["photos"]:
        check += "单张全貌能看清所示细节吗？按需补局部实拍。勿用独立样片。"
    if all(not run.job(job)["attempt"] for job in result["jobs"]):
        nearby = nearby_layouts(run, fid)
        if nearby:
            card["previous"] = nearby
    return {"before_start": card, "check": check}


def compact(result):
    if "level" in result:
        return result
    keys = ("next", "figure", "jobs", "dispatch", "issues", "shared_issue", "checkpoint_due",
            "pause", "handoff", "compose", "before_start", "check")
    if result.get("next") in ("review", "reconcile", "download", "recover", "collect"):
        keys += ("attempts",)
    return {k: result[k] for k in keys if k in result}


def main(argv=None):
    a = parser().parse_args(argv)
    cmd = a.command
    if cmd == "guide":
        return guide()
    if cmd == "preview":
        return preview(read_json(a.plan), a.figure, read_json(a.packet) if a.packet else None, a.offset)
    if cmd == "coverage":
        return coverage(read_json(a.json))
    if cmd == "init":
        create(a.root, a.work, read_json(a.json))
    with Run(a.root, a.work, readonly=cmd in ("status", "show")) as run:
        extra = {}
        if cmd == "show":
            return show(run, a.key, a.part, a.offset)
        if cmd == "freeze":
            run.freeze(a.figure, read_json(a.json))
        elif cmd == "revise":
            run.revise(a.job, read_json(a.json))
        elif cmd == "start":
            extra["dispatch"] = run.issue(a.figure)
        elif cmd == "save":
            save(run, a.attempt, a.source)
        elif cmd == "receipt":
            receipt = read_json(a.json)
            attempt = receipt["attempt"]
            call = run.call(attempt)
            if receipt["state"] in ("generated", "completed", "success"):
                require(receipt["inputs"] == len(run.draft(call["job"])["inputs"]), "实际输入数与冻结包不一致")
                save(run, attempt, receipt["source"])
            else:
                require(receipt["state"] in ("not_sent", "unknown", "download", "quota", "invalid"),
                        "明确技术失败须核对实际调用后使用 fail")
                failure(run, attempt, receipt["state"], receipt["reason"])
        elif cmd == "fail":
            failure(run, a.attempt, a.kind, a.reason)
        elif cmd == "review":
            review(run, read_json(a.json))
        elif cmd == "resume":
            resume(run, a.note)
        elif cmd == "recover":
            recover(run, a.attempt)
        elif cmd == "handoff":
            extra["handoff"] = ".ecom/HANDOFF.json"
            run.handoff()
        if cmd == "status":
            result = run.summary()
            result.update(art_brief(run, result))
            return compact(result) if a.brief else result
        # Queue state is authoritative, even after an interrupted projection.
        run.fence()
        result = run.checkpoint()
        if cmd in ("init", "report", "handoff", "save", "receipt", "recover", "review", "fail"):
            manifest(run)
        if cmd == "report":
            extra.update(report(run))
        if "dispatch" in extra:
            result.pop("attempts", None)
        result.update(extra)
        if cmd not in ("report", "handoff") and not result.get("checkpoint_due"):
            result.update(art_brief(run, result))
        return compact(result) if a.brief else result


if __name__ == "__main__":
    cli(main)
