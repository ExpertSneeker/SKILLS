"""Repeatable offline stress. No network; source fixtures are synthetic bytes."""
import argparse
from collections import Counter
import os
from pathlib import Path
import statistics
import tempfile
import time
from unittest.mock import patch

from PIL import Image

from ecom import main
from ecom_paths import PHOTOS, MANIFEST, CACHE, digest, write, read_json, encoded
from materials import FIELDS


def stress(figures=72, mode="hybrid", faults=False):
    if not 1 <= figures <= 9999:
        raise ValueError("图号数须为 1 到 9999")
    base = Path(__file__).resolve().parents[1] / "references"
    plan = read_json(base / "example-plan.json")
    spec = read_json(base / "example-freeze.json")
    plan.update(mode=mode, pilot=["01"])
    plan["figures"] = [dict(plan["figures"][0], id=f"{i+1:02}") for i in range(figures)]
    started = time.perf_counter()
    sizes, handoffs, by_cmd = [], [], Counter()
    preview_sizes, with_previews = [], []
    preview_window = 0
    counts, window, windows, max_status = Counter(), [], [], 0
    injected, jobs, reviews = Counter(), Counter(), Counter()
    assignments = {}
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"CODEX_HOME": tmp}):
        home = Path(tmp).resolve()
        project = home / "回放"
        photo = project / PHOTOS / "_DSC9901.JPG"
        photo.parent.mkdir(parents=True)
        Image.new("RGB", (52, 52)).save(photo)
        write(photo.parent / MANIFEST, {"files": [{"target_path": photo.name, "target_sha256": digest(photo)}]})
        write(photo.parent / CACHE, {"files": [{"target_path": photo.name, "sha256": digest(photo),
                                               **{f:"离线占位" for f in FIELDS}}]})
        write(project / "需求表.xlsx", "离线回放")
        write(project / "DESIGN.md", "# 视觉风格\n模拟基准")
        write(project / "plan.json", plan)
        write(project / "freeze.json", spec)
        (home / "generated_images").mkdir()
        w = project / "output/.ecom"

        def step(cmd, *args):
            nonlocal max_status
            # Each call, including recovery, starts with a new DB connection and no conversation.
            result = main(["--root", str(project), "--brief", cmd] + [str(x) for x in args])
            n = len(encoded(result))
            sizes.append(n)
            window.append(n)
            by_cmd[cmd] = max(by_cmd[cmd], n)
            counts[cmd] += 1
            if (w / "NEXT.json").exists():
                max_status = max(max_status, len((w / "NEXT.json").read_text(encoding="utf8")))
            assert len(result.get("jobs", [])) <= 3 and n < 3000
            return result

        state = step("init", project / "plan.json")
        while state["next"] != "report":
            assert len(sizes) < figures * 50 + 100, "调度未收敛"
            if state.get("checkpoint_due"):
                step("handoff")
                handoffs.append(len((w / "HANDOFF.json").read_text(encoding="utf8")))
                windows.append(sum(window))
                with_previews.append(sum(window) + preview_window)
                window.clear()
                preview_window = 0
                state = step("status")
            action = state["next"]
            if action == "freeze":
                assert state["compose"]["reading"] and "before_start" not in state
                # High-use scenario: read each page once and compare every figure before freezing.
                offset = int(state["figure"]) - 1
                views = [["--offset", str(offset)]] if offset % 8 == 0 else []
                views.append([state["figure"], str(project / "freeze.json")])
                for view in views:
                    result = main(["preview", str(project / "plan.json"), *view])
                    preview_sizes.append(len(encoded(result)))
                    preview_window += preview_sizes[-1]
                state = step("freeze", state["figure"], project / "freeze.json")
            elif action == "start":
                assert state["before_start"]["layout"] and "compose" not in state
                dispatch = step("start", state["figure"])["dispatch"]
                assert step("status")["next"] == "collect"
                for d in reversed(dispatch):
                    a = d["attempt"]
                    key = d["job"]
                    assignments[a] = key
                    jobs[key] += 1
                    packet = w / "packets" / (a + ".json")
                    assert digest(packet) == d["sha256"]
                    assert read_json(packet)["proof"] in read_json(packet)["prompt"]
                    if faults and jobs[key] == 1:
                        fig, variant = map(int, key.split("-"))
                        if variant == 1 and fig % 7 == 0:
                            injected["technical"] += 1
                            state = step("fail", a, "technical", "模拟确定失败")
                            continue
                        if variant == 2 and fig % 9 == 0:
                            injected["unknown"] += 1
                            state = step("fail", a, "unknown", "模拟超时")
                            assert step("status")["next"] == "reconcile"
                        if variant == 3 and fig % 11 == 0:
                            injected["quota"] += 1
                            state = step("fail", a, "quota", "模拟明确未生成")
                            continue
                    src = home / "generated_images" / (a + ".png")
                    Image.new("RGB", (47, 39), (counts["receipt"]%256, counts["start"]%256, 8)).save(src)
                    write(home / "receipt.json", dict(attempt=a, state="generated", inputs=1, source=str(src)))
                    state = step("receipt", home / "receipt.json")
            elif action == "review":
                for a in state["attempts"]:
                    p = read_json(w / "reviews" / (a + ".json"))
                    assert "prompt" not in p and "refs" not in p
                    checks = {k: ["pass","离线合成回执，仅验证流程"] for k in p["checks"]}
                    key = assignments[a]
                    reviews[key] += 1
                    if faults and int(key.split("-")[0]) % 5 == 0 and reviews[key] == 1:
                        checks["proof"] = ["fail", "模拟关键证据被挡"]
                        injected["qa"] += 1
                    write(home / "qa.json", dict(attempt=a, checks=checks))
                    state = step("review", home / "qa.json")
            elif action == "revise":
                for key in state["jobs"]:
                    patch_file = home / "patch.json"
                    write(patch_file, {"fix":"调整拍摄角度", "changes":{"layout":f"改用近景 {key}"}})
                    state = step("revise", key, patch_file)
            elif action == "paused":
                state = step("resume", "模拟额度已恢复")
            else:
                raise AssertionError(state)
        result = step("report")
        assert result["passed_intact"] == 3 * figures and not result["file_issues"]
        assert result["qa_reissued"] == injected["qa"]
        assert sum(jobs.values()) == 3 * figures + sum(injected.values()) - injected["unknown"]
        windows.append(sum(window))
        with_previews.append(sum(window) + preview_window)
        assert len(preview_sizes) == figures + (figures + 7) // 8
        assert max(windows) < 10500, "发现长时间未交接的调度或批量验收"
        return dict(mode=mode, figures=figures, versions=figures * 3, counts=dict(counts),
                    injected=dict(injected), passed_intact=result["passed_intact"],
                    commands=len(sizes), max_chars=max(sizes), median_chars=statistics.median(sizes),
                    sum_chars=sum(sizes), max_by_command=dict(by_cmd), max_next_chars=max_status,
                    handoffs=len(handoffs), max_handoff=max(handoffs, default=0),
                    previews=len(preview_sizes), max_preview_chars=max(preview_sizes),
                    max_combined_chars_per_window=max(with_previews),
                    max_control_chars_per_window=max(windows), elapsed_s=round(time.perf_counter()-started,2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--figures", type=int, default=72)
    p.add_argument("--mode", choices=("standard", "hybrid", "batch"), default="hybrid")
    p.add_argument("--faults", action="store_true", help="注入超时、明确失败、额度暂停与验收驳回")
    a = p.parse_args()
    print(encoded(stress(a.figures, a.mode, a.faults)))
