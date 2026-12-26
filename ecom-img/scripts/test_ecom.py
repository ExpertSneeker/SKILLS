"""End-to-end offline contracts. Every image below is a disposable test fixture."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import ecom
from ecom_delivery import failure, packet_for, recover, resume, review, save
from ecom_packets import CHECKS, SETTING, TOOLS, validate_plan, Inputs, compile_variant, merged_variants
from ecom_surface import artwork, check_prompt, sample_only
from ecom_paths import CACHE, MANIFEST, PHOTOS, digest, encoded, inside, read_json, workspace, write
from ecom_report import report
from ecom_run import Run, create
from materials import FIELDS, inventory, merge, prepare

EXAMPLES = Path(__file__).resolve().parents[1] / "references"


def fake_image(path, fmt="PNG", color="white"):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (43, 37), color).save(path, format=fmt)
    return path


def decision(attempt, fail=(), extras=("copy",)):
    return {"attempt": attempt,
            "checks": {k: ["fail" if k in fail else "pass", "支撑处与层板接触可见"]
                       for k in (*CHECKS, *extras)}}


class Workflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / "样本 1"
        self.root.mkdir()
        self.photos = self.root / PHOTOS
        self.photo = fake_image(self.photos / "_DSC9901.JPG", "JPEG")
        self.cache = {"target_path": self.photo.name, "sha256": digest(self.photo),
                      **{key: "视角明确" for key in FIELDS}}
        write(self.photos / MANIFEST, {"files": [{"target_path": self.photo.name,
                                                 "source_path": "NEVER EXPOSE ORIGINAL",
                                                 "target_sha256": digest(self.photo)}]})
        write(self.photos / CACHE, {"files": [self.cache]})
        write(self.root / "需求表.xlsx", "offline fixture")
        write(self.root / "DESIGN.md", "# 视觉风格\n日式自然光")
        env = patch.dict(os.environ, {"CODEX_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        self.plan = read_json(EXAMPLES / "example-plan.json")
        self.spec = read_json(EXAMPLES / "example-freeze.json")
        self.work = self.root / "output"
        self.opts = ["--root", str(self.root)]
        self.sources = self.home / "generated_images"

    def run_cmd(self, *args):
        return ecom.main([*self.opts, *(str(a) for a in args)])

    def test_continuous_page_spacing_follows_delivery_and_actual_copy(self):
        from ecom_packets import EDGE_NOTE
        for platform, kind, ratio, enabled in (
            ("amazon", "Basic A+", "8:5", True),
            ("amazon", "Premium A+", "22:9", True),
            ("temu", "详情页", "9:16", True),
            ("temu", "详情页", "1:1", True),
            ("temu", "详情页", "16:9", True),
            ("temu", "副图", "16:9", False),
            ("temu", "主图", "1:1", False),
            ("amazon", "副图", "8:5", False),
            ("rakuten", "副图", "1:1", False),
        ):
            for copy in ([], ["Take it with you", "12 in"]):
                with self.subTest(platform=platform, kind=kind, ratio=ratio, copy=copy):
                    self.plan.update(platform=platform)
                    self.plan["defaults"].update(kind=kind, ratio=ratio)
                    self.plan["figures"][0].update(
                        copy=copy, frame="whole" if kind == "主图" else "detail")
                    fig = validate_plan(self.plan)["09"]
                    inputs = Inputs(self.root, self.work, self.plan)
                    for item in merged_variants(self.plan, self.spec):
                        prompt = compile_variant(self.plan, fig, item, inputs)["prompt"]
                        self.assertEqual(prompt.count(EDGE_NOTE), int(enabled and bool(copy)))
                        if copy:
                            self.assertIn(item["copy_layout"], prompt)
                            self.assertEqual(prompt.count(artwork(copy)), 1)
                            if enabled:
                                self.assertLess(prompt.index(EDGE_NOTE), prompt.index(artwork(copy)))
                        else:
                            self.assertNotIn("【文案】", prompt)

    def test_continuous_layout_hint_is_available_before_freeze(self):
        self.plan["defaults"].update(kind="详情页", ratio="4:3")
        self.plan["figures"][0].update(copy=["Choose your size"])
        self.setup_plan(platform="temu")
        focus = self.run_cmd("--brief", "status")["compose"]
        self.assertIn("贴接", focus["spacing"])
        self.assertLess(len(encoded(focus)), 550)

    def test_spacing_reminder_stays_separate_from_the_artwork(self):
        from ecom_packets import EDGE_NOTE
        self.plan["defaults"].update(kind="Premium A+", ratio="22:9")
        self.plan["figures"][0].update(copy=["Easy reach"])
        with self.started(platform="amazon", count=3) as (run, ids):
            for attempt in ids:
                packet = packet_for(run, run.call(attempt))
                self.assertIn(EDGE_NOTE, packet["prompt"])
                self.assertNotIn(EDGE_NOTE, packet["proof"])
                self.assertEqual(packet["prompt"].count("Easy reach"), 1)

    def test_private_analysis_and_literal_copy_never_become_surface_directions(self):
        fig = self.plan["figures"][0]
        fig.update(copy=["織り目の美しさ"], reading="仅供选择实拍的纱线分析")
        self.spec["shared"]["person"] = "手部皮肤有真实纹理和轻微瑕疵，哑光。"
        self.spec["shared"]["allow"] = "内部验收只读纹理依据"
        with self.started() as (run, ids):
            packet = packet_for(run, run.call(ids[0]))
            body = packet["prompt"]
            self.assertEqual(body.count(fig["copy"][0]), 1)
            self.assertNotIn("内部验收", body)
            self.assertNotIn("材质纹理", body)
            self.assertNotIn("纱线分析", body)
            self.assertIn("皮肤有真实纹理", body)
            with self.assertRaises(ValueError):
                check_prompt(body.replace("【文案】", "【文案】再强化織り目"), fig["copy"])
            with self.assertRaises(ValueError):
                check_prompt(body.replace(artwork(fig["copy"]), ""), fig["copy"])

    def test_all_effective_prompt_inputs_and_overrides(self):
        f = validate_plan(self.plan)["09"]
        ins = Inputs(self.root, self.work, self.plan)
        for name in ("goal", "proof", "dimensions", "colors"):
            bad = "突出木纹"
            value = [dict(f["colors"][0], zone=bad)] if name == "colors" else bad
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                create(self.root, "output", dict(self.plan, figures=[dict(f, **{name: value})]))
            self.assertFalse((self.work / ".ecom/state.sqlite").exists())
        v = merged_variants(self.plan, self.spec)[0]
        for field in ("inputs", "preserve", "layout", "view", "scale", "style", "person",
                      "copy_layout", "font", "color_detail"):
            bad = "外壳呈拉丝效果"
            value = [dict(v["inputs"][0], use=bad)] if field == "inputs" else bad
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                compile_variant(self.plan, f, dict(v, **{field: value}), ins)
        for step in ("avoid coarse weave", "表面が木目", "Fine-grained leather", "不需要木纹", "让纹路更清晰"):
            with self.subTest(step=step), self.assertRaises(ValueError):
                compile_variant(self.plan, f, dict(v, style=step), ins)
        self.spec["shared"]["style"] = "粗糙的表面"
        self.spec["variants"][0]["style"] = "自然窗光，人物穿针织衫。"
        self.spec["variants"][1].pop("style", None)  # Old common style still reaches compile_variant.
        merged = merged_variants(self.plan, self.spec)
        self.assertIn("窗光", compile_variant(self.plan, f, merged[0], ins)["prompt"])
        with self.assertRaises(ValueError):
            compile_variant(self.plan, f, merged[1], ins)

    def test_independent_sample_is_display_only_and_not_the_edit_target(self):
        second = fake_image(self.photos / "other.jpg", "JPEG", color="gray")
        write(self.photos / MANIFEST, {"files": [
            {"target_path": p.name, "target_sha256": digest(p)} for p in (self.photo, second)]})
        write(self.photos / CACHE, {"files": [self.cache, dict(self.cache, target_path=second.name,
                                                  sha256=digest(second), sample_only=True)]})
        f = validate_plan(self.plan)["09"]
        ins = Inputs(self.root, self.work, self.plan)
        v = merged_variants(self.plan, self.spec)[0]
        sample = dict(photo=second.name, use="右下角色样")
        for subset in ([sample], [*v["inputs"], sample], [dict(sample, role="swatch")]):
            with self.subTest(subset=subset), self.assertRaises(ValueError):
                compile_variant(self.plan, f, dict(v, inputs=subset), ins)
        v["inputs"].append(dict(sample, role="swatch"))
        body = compile_variant(self.plan, f, v, ins)
        self.assertEqual([p["role"] for p in body["inputs"]], ["edit target", "swatch"])
        self.assertIn("Image 2 = swatch", body["prompt"])
        self.assertTrue(sample_only("anon.jpg", {"facts": "独立布样，边有缝线"}))
        self.assertFalse(sample_only("独立布袋.jpg", {"facts": "独立布袋和收纳盒"}))
        self.assertTrue(sample_only("面料/a.jpg"))
        self.assertFalse(sample_only("面料/b.jpg", {"facts": "成品包边与接缝"}))
        self.assertFalse(sample_only("布样/01.jpg", {"sample_only": False}))
        self.assertFalse(sample_only("fill.png", {"facts": "内芯结构示意"}))

    def test_frozen_prompt_rechecked_before_dispatch_without_mutating_history(self):
        self.setup_plan()
        with Run(self.root, "output") as run:
            run.freeze("09", self.spec)
            original = run.draft("09-01")
            old = dict(original, prompt=original["prompt"] + "强调整件编织纹")
            run.sql("UPDATE drafts SET body=? WHERE job=?", (encoded(old), "09-01"))
        with self.assertRaises(ValueError):
            self.run_cmd("start", "09")
        with Run(self.root, "output") as run:
            self.assertEqual(run.draft("09-01"), old)
            self.assertEqual(run.job("09-01")["status"], "READY")
            self.assertEqual(run.sql("SELECT count(*) FROM calls").fetchone()[0], 0)
            with self.assertRaises(ValueError):
                run.revise("09-01", {"fix": "重写", "changes": {"view": "突出木纹"}})
            run.revise("09-01", {"fix": "只取右侧", "changes": {"view": "右侧近景"}})
            self.assertEqual(len(run.issue("09")), 1)

    def test_guide_reads_whole_sections_without_opening_a_run(self):
        result = self.run_cmd("--brief", "guide")
        self.assertEqual(list(result), ["参考图的表达", "美术方向与整套节奏", "三版差异与单版完整"])
        self.assertIn("同类", result["美术方向与整套节奏"])
        self.assertLess(len(encoded(result)), 2400)
        self.assertFalse(self.work.exists())

    def test_design_notes_on_planning_edges_only(self):
        fig = self.plan["figures"][0]
        fig["reading"] = "私有构图想法"
        self.plan["figures"].append(dict(fig, id="15", reading="后图另一个想法"))
        self.spec["variants"][1]["font"] = "实拍暗区用反白"
        write(self.root / "p.json", self.plan)
        write(self.root / "f.json", self.spec)
        result = self.run_cmd("--brief", "init", self.root / "p.json")
        self.assertEqual(result["compose"]["reading"], fig["reading"])
        self.assertEqual(result["compose"]["next"], "后图另一个想法")
        self.assertIn("接触点", result["compose"]["ref"])
        before = self.run_cmd("--brief", "freeze", "09", self.root / "f.json")
        self.assertEqual(before["before_start"]["font"][1], "实拍暗区用反白")
        self.assertEqual(before["before_start"]["photos"], [1, 1, 1])
        self.assertEqual(before["before_start"]["color"], "target")
        self.assertIn("补局部实拍", before["check"])
        self.assertEqual(self.run_cmd("--brief", "status"), before)
        self.assertNotIn("before_start", self.run_cmd("--brief", "handoff"))
        write(self.root / "edit.json", dict(fix="更新", changes={"layout": "改让亮边穿过光影"}))
        edited = self.run_cmd("--brief", "revise", "09-01", self.root / "edit.json")
        self.assertEqual(edited["before_start"]["layout"][0], "改让亮边穿过光影")
        self.assertNotIn("_DSC", encoded(edited))
        state = self.run_cmd("--brief", "start", "09")
        self.assertNotIn("before_start", state)
        self.assertNotIn("compose", self.run_cmd("--brief", "status"))
        for entry in state["dispatch"]:
            attempt = entry["attempt"]
            self.assertNotIn(fig["reading"], encoded(read_json(self.work / ".ecom/packets" / entry["packet"])))
            with Run(self.root, "output") as run:
                self.result(run, attempt, ("red", "green", "blue")[int(entry["job"][-1])-1])
        for entry in state["dispatch"]:
            write(self.root / "check.json", decision(entry["attempt"]))
            state = self.run_cmd("--brief", "review", self.root / "check.json")
        self.assertEqual(state["compose"]["prev"], fig["reading"])
        self.assertNotIn("改让亮边穿过光影", encoded(state))
        self.assertNotIn("prev_layout", state["compose"])
        frozen = self.run_cmd("--brief", "freeze", "15", self.root / "f.json")
        prior = frozen["before_start"]["previous"]
        self.assertIn("改让亮边穿过光影", prior)
        self.assertEqual(len(prior), 3)
        self.assertNotIn("改让亮边穿过光影", encoded(self.run_cmd("show", "15-01", "--part", "prompt")))
        self.assertEqual(frozen, self.run_cmd("--brief", "status"))
        for name in ("NEXT.json", "HANDOFF.json"):
            self.assertNotIn("compose", read_json(self.work / ".ecom" / name))

    def test_previous_compositions_are_bounded_unordered_and_private(self):
        self.setup_plan(count=3, figures=("09", "10", "11"))
        with Run(self.root, "output") as r:
            self.assertEqual(ecom.nearby_layouts(r, "09"), [])
            self.assertEqual(ecom.nearby_layouts(r, "10"), [])
            for v, name in zip(self.spec["variants"], ("中间", "平放", "中间")):
                v["layout"] = name + "相同的比例" * 100
            r.freeze("09", self.spec)
            before = ecom.nearby_layouts(r, "10")
            self.spec["variants"].reverse()
            r.freeze("10", self.spec)
            self.assertEqual(ecom.nearby_layouts(r, "11"), before)
            self.assertEqual(len(before), 2)
            self.assertTrue(all(len(x) <= 27 for x in before))

    def test_matching_design_can_use_different_registered_inputs(self):
        other = fake_image(self.photos / "second.JPG", "JPEG", "blue")
        write(self.photos / MANIFEST, {"files": [
            {"target_path": p.name, "target_sha256": digest(p)} for p in (self.photo, other)]})
        write(self.photos / CACHE, {"files": [
            self.cache, dict(self.cache, target_path=other.name, sha256=digest(other))]})
        self.setup_plan(count=2)
        same = self.spec["variants"][0]
        photo = dict(self.spec["shared"]["inputs"][0], photo=other.name)
        self.spec["variants"] = [same, dict(same, inputs=[photo])]
        with Run(self.root, "output") as r:
            r.freeze("09", self.spec)
            a, b = (r.draft(k) for k in ("09-01", "09-02"))
            self.assertEqual(a["prompt"], b["prompt"])
            self.assertNotEqual(a["inputs"][0]["sha256"], b["inputs"][0]["sha256"])
            self.assertEqual(len(r.issue("09")), 2)

    def test_bounded_cards_allow_legacy_and_fixed_layouts(self):
        fig = self.plan["figures"][0]
        fig.pop("reading", None)
        fig.update(proof="证" * 600, goal="目" * 600, copy=[])
        self.assertIn("先说出", ecom.composition(fig)["reading"])
        self.assertLess(len(encoded(ecom.composition(fig, fig, fig))), 350)
        v = dict(layout="长" * 1400, style="风" * 500, inputs=[])
        card = ecom.treatment(fig, [v] * 3)
        self.assertIsInstance(card["layout"], str)
        self.assertLess(len(encoded(card)), 180)
        self.assertNotIn("font", card)
        self.assertEqual(ecom.lead("标题 #123456 长文", 9), "标题…")
        self.assertEqual(ecom.lead("说明" * 40 + "不要增强反光", 8), "说明说明说明说…")

    def test_visual_brief_remains_private_and_local_style_wins(self):
        plan_note = "跨图识别依据只给策划。短折线呼应产品转折。"
        self.plan["visual"] = plan_note
        self.plan["shared"] = {"style": "之前的室外场景"}
        self.spec["shared"]["style"] = "公共模板的浅色背景"
        fig = self.plan["figures"][0]
        fig["refs"][0]["form"] = "参考私有记录，仅标明接触方向"
        v = self.spec["variants"][1]
        v.update(style="暗柜侧逆光，轮廓边缘清楚。", copy_layout="左侧暗区反白。")
        preview = ecom.preview(self.plan, "09", self.spec)
        self.assertEqual(preview["visual"], plan_note)
        self.assertEqual(preview["variants"][1]["style"], v["style"])
        self.setup_plan(count=3)
        self.assertEqual(self.run_cmd("--brief", "status")["compose"]["visual"], plan_note)
        with Run(self.root, "output") as run:
            run.freeze("09", self.spec)
            ids = run.issue("09")
            packet = packet_for(run, run.call(ids[1]["attempt"]))
            self.assertIn(v["style"], packet["prompt"])
            self.assertIn(v["copy_layout"], packet["prompt"])
            for hidden in (plan_note, "之前的室外场景", "公共模板", "参考私有记录"):
                self.assertNotIn(hidden, encoded(packet))

    def test_unresolved_local_style_is_caught_before_freeze_or_dispatch(self):
        self.setup_plan(count=3)
        self.spec["shared"]["style"] = self.spec["variants"][1].pop("style")
        with Run(self.root, "output") as run:
            with self.assertRaisesRegex(ValueError, "09-02.*style"):
                run.freeze("09", self.spec)
            self.assertTrue(all(j["status"] == "PLANNED" for j in run.jobs()))
            self.assertEqual(run.sql("SELECT count(*) FROM drafts").fetchone()[0], 0)
            self.assertEqual(run.sql("SELECT count(*) FROM calls").fetchone()[0], 0)
            for item in self.spec["variants"]:
                item["style"] = "同一档案室和中性散射光，层板按相同机位对比。"
            run.freeze("09", self.spec)
        status = self.run_cmd("--brief", "status")
        self.assertIn("固定要求", status["check"])
        self.assertEqual(status["next"], "start")
        self.assertIsInstance(status["before_start"]["style"], str)

    def test_legacy_shared_style_and_mixed_overrides_can_resume(self):
        self.plan.pop("visual")
        self.spec["shared"]["style"] = "均匀顶光，白色背景。"
        self.spec["variants"][0].pop("style")
        with self.started(count=3) as (run, ids):
            self.assertIn("均匀顶光", run.draft("09-01")["prompt"])
            self.assertNotIn("均匀顶光", run.draft("09-02")["prompt"])
            self.assertEqual(len(ids), 3)

    def test_guide_and_brief_stay_compact_for_large_sets(self):
        guide = ecom.guide()
        self.assertIn("不参考表内图片", guide["美术方向与整套节奏"])
        self.assertIn("勿按版本", guide["三版差异与单版完整"])
        self.assertLess(len(encoded(guide)), 2900)
        self.setup_plan(visual="统一标识" * 40)
        short = self.run_cmd("--brief", "status")["compose"]
        self.assertLessEqual(len(short["visual"]), 80)
        self.assertLess(len(encoded(short)), 550)

    def test_original_retains_audit_colour_without_recolouring(self):
        fig = self.plan["figures"][0]
        fig.update(color_mode="original", checks=["copy", "color"])
        with self.started() as (run, ids):
            draft = run.draft("09-01")
            self.assertIn("实拍本色", draft["prompt"])
            self.assertNotIn("#0E100B", draft["prompt"])
            self.result(run, ids[0])
            packet = read_json(run.file("reviews/" + ids[0] + ".json"))
            self.assertEqual(packet["colors"][0]["hex"], "#0E100B")

    def test_colour_defaults_and_design_differences_after_long_prefix(self):
        self.plan["dimensions"] += "。"
        prefix = "统一字形与粗细，" * 14
        each = ["#AA11FF 反白区", "#AA1122 左侧", "#AA3355 跨行"]
        for v, memo in zip(self.spec["variants"], each):
            v["font"] = prefix + memo
        self.setup_plan(count=3)
        with Run(self.root, "output") as run:
            run.freeze("09", self.spec)
            prompt = run.draft("09-01")["prompt"]
            self.assertIn("#0E100B", prompt)
            self.assertNotIn("。。", prompt)
        card = self.run_cmd("--brief", "status")["before_start"]
        self.assertEqual(card["font"]["each"], each)
        self.assertLess(len(card["font"]["shared"]), 30)
        self.assertLess(len(encoded(card)), 600)

    def test_original_rejects_ambiguous_or_conflicting_targets(self):
        fig = self.plan["figures"][0]
        for override in (dict(color_mode="typo"), dict(color_mode="original", colors=[]),
                         dict(color_mode="original", colors=self.plan["defaults"]["colors"] * 2),
                         dict(color_mode="original", frame="none", no_product_reason="示意")):
            with self.subTest(override=override), self.assertRaises(ValueError):
                validate_plan(dict(self.plan, figures=[dict(fig, **override)]))
        fig["color_mode"] = "original"
        self.spec["shared"]["color_detail"] = "切换产品色"
        self.setup_plan()
        with Run(self.root, "output") as run, self.assertRaisesRegex(ValueError, "color_detail"):
            run.freeze("09", self.spec)

    def test_preview_before_init_and_actual_frozen_layout(self):
        self.plan["shared"] = {"view": "整套的机位候选", "copy_layout": "未采用的位置"}
        self.spec["shared"].update(view="本图的机位", color_detail="按对象甲乙区分")
        reading = "仅规划可见的取舍"
        self.plan["figures"][0]["reading"] = reading
        self.spec["variants"][1]["view"] = "第二版专用机位"
        self.spec["shared"]["font"] = "本图标题反白"
        self.spec["variants"][1]["font"] = "第二版橙色标题"
        write(self.root / "p.json", self.plan)
        write(self.root / "f.json", self.spec)
        result = self.run_cmd("preview", self.root / "p.json", "09", self.root / "f.json")
        self.assertFalse(self.work.exists())
        self.assertEqual(result["common"]["color_detail"], "按对象甲乙区分")
        self.assertEqual(result["reading"], reading)
        self.assertEqual(result["goal"], self.plan["figures"][0]["goal"])
        self.assertEqual(len({v["copy_layout"] for v in result["variants"]}), 3)
        self.assertEqual([v["font"] for v in result["variants"]],
                         ["本图标题反白", "第二版橙色标题", "本图标题反白"])
        for hidden in ("未采用的位置", "整套的机位候选", "_DSC9901", "Sheet1", "source_path"):
            self.assertNotIn(hidden, encoded(result))
        with self.started(count=3) as (r, ids):
            for row, attempt in zip(result["variants"], ids):
                issued = packet_for(r, r.call(attempt))
                for k in ("view", "layout", "copy_layout", "font"):
                    self.assertIn(row[k], issued["prompt"])
                self.assertNotIn(reading, encoded(issued))
                self.result(r, attempt, color=("red", "green", "blue")[row["direct"] - 1])
                self.assertNotIn(reading, encoded(read_json(r.file(f"reviews/{attempt}.json"))))

    def test_preview_fixed_design_remains_permitted(self):
        # A matching layout may be necessary for a range of SKUs.
        self.spec["shared"]["copy_layout"] = "固定左列三项"
        for v in self.spec["variants"]:
            v.pop("copy_layout", None)
            v.pop("font", None)
        result = ecom.preview(self.plan, "09", self.spec)
        self.assertEqual(result["common"]["copy_layout"], "固定左列三项")
        self.assertEqual(result["common"]["font"], self.spec["shared"]["font"])
        with self.started(count=3) as (r, ids):
            self.assertTrue(all("固定左列三项" in r.draft(r.call(a)["job"])["prompt"] for a in ids))

    def test_preview_short_legacy_plan_and_no_copy(self):
        self.plan["figures"][0].pop("reading", None)
        self.plan["figures"][0]["copy"] = []
        self.plan["defaults"]["colors"] = []
        self.spec["variants"] = [{"layout": "无文字，全景"}]
        self.spec["shared"].update(copy_layout="过时位置", color_detail="过时色区", font="过时字体")
        result = ecom.preview(self.plan, "09", self.spec)
        self.assertEqual(result["common"], {})
        self.assertEqual(result["reading"], "")
        self.assertEqual(ecom.preview(self.plan)["rows"][0][2], self.plan["figures"][0]["goal"])
        self.assertNotIn("过时", encoded(result))
        self.assertEqual(result["copy_count"], 0)

    def test_preview_pages_and_long_fields_do_not_expand_context(self):
        plan = {"defaults": {"proof": "A" * 1200 + "末"}, "figures": [
            {"id": str(i), "goal": "B" * 800} for i in range(72)]}
        rows = [ecom.preview(plan, offset=i)["rows"] for i in range(0, 72, 8)]
        self.assertTrue(all(len(page) == 8 and len(encoded(page)) < 1700 for page in rows))
        self.assertEqual([row[0] for page in rows for row in page], [str(i) for i in range(72)])
        self.assertTrue(rows[0][0][1].endswith("末"))
        for idx, v in enumerate(self.spec["variants"]):
            for k in ("view", "layout", "style", "copy_layout", "color_detail", "font"):
                v[k] = "长" * 950 + str(idx)
        fig = self.plan["figures"][0]
        fig.update(reading="移" * 200, goal="看" * 220, proof="证" * 220,
                   colors=[{"zone": "区" * 300}])
        result = ecom.preview(self.plan, "09", self.spec)
        self.assertLess(len(encoded(result)), 2500)
        self.assertNotIn("layout", result["common"])
        for args in [("00", self.spec), ("09", None), (None, self.spec), ("09", {"variants": []})]:
            with self.assertRaises(ValueError):
                ecom.preview(self.plan, *args)

    def test_preview_never_shows_partial_hex(self):
        self.assertEqual(ecom.excerpt("标题 #123456 字 #ABCDE0 末", 13), "标题…末")
        self.assertEqual(ecom.excerpt("标题 #124FAC", 15), "标题 #124FAC")

    def test_rhythm_uses_plan_order_and_selected_revision(self):
        self.plan["figures"][0]["reading"] = "规划中的图文关系"
        self.setup_plan(count=3, figures=("20", "09", "03", "30", "07", "11"))
        self.spec["variants"][1]["font"] = "这一版的局部色彩"
        with Run(self.root, "output") as run:
            run.freeze("20", self.spec)
            run.revise("20-02", {"fix": "更换局部配色", "changes": {"font": "新标题色"}})
        result = self.run_cmd("show", "03-02", "--part", "rhythm")
        self.assertEqual([r["job"] for r in result["rows"]],
                         ["20-02", "09-02", "03-02", "30-02", "07-02"])
        self.assertEqual(result["rows"][0]["font"], "新标题色")
        self.assertEqual(result["rows"][0]["revision"], 2)
        self.assertEqual(result["rows"][1]["plan"], "规划中的图文关系")
        self.assertNotIn("这一版的局部色彩", encoded(result))
        self.assertNotIn("_DSC", encoded(result))
        self.assertLess(len(encoded(result)), 2000)
        self.assertEqual(len(self.run_cmd("show", "11-02", "--part", "rhythm")["rows"]), 3)

    def setup_plan(self, count=1, tool="imagegen", figures=("09",), mode="standard", **kw):
        self.plan.update(tool=tool, variants=count, mode=mode, **kw)
        fig = self.plan["figures"][0]
        self.plan["figures"] = [dict(fig, id=n) for n in figures]
        self.spec["variants"] = self.spec["variants"][:count]
        create(self.root, "output", self.plan)

    @contextmanager
    def started(self, **kwargs):
        self.setup_plan(**kwargs)
        with Run(self.root, "output") as r:
            f = r.schedule()[1][0]["fig"]
            r.freeze(f, self.spec)
            yield r, [a["attempt"] for a in r.issue(f)]

    def result(self, r, attempt, color="white"):
        path = fake_image(self.sources / (attempt + ".png"), color=color)
        save(r, attempt, path)
        return path

    def seed(self, r, attempt, state="completed", posts=1, downloads=1):
        p = packet_for(r, r.call(attempt))
        target = Path(p["output"])
        rec = {"output_path": str(target), "size": p["resolution"], "state": state,
               "attempt_count": posts, "retry_eligible": posts < 2, "inputs": p["inputs"],
               "download_attempt_count": downloads, "prompt_sha256": digest(p["prompt_file"])}
        if state == "completed":
            fake_image(target)
            rec["output_sha256"] = digest(target)
        path = target.parent / "_records" / (target.stem + ".call.json")
        write(path, rec)
        return target, path

    def test_cli_save_and_resume(self):
        # Read the same small recipes a user would load, not an artificial second schema.
        self.run_cmd("init", EXAMPLES / "example-plan.json")
        self.run_cmd("freeze", "09", EXAMPLES / "example-freeze.json")
        group = self.run_cmd("start", "09")
        self.assertEqual(len(group["dispatch"]), 3)
        self.assertEqual(self.run_cmd("status")["next"], "collect")
        with self.assertRaises(ValueError):
            self.run_cmd("start", "09")
        with self.assertRaises(ValueError):
            self.run_cmd("init", EXAMPLES / "example-plan.json")
        for d in reversed(group["dispatch"]):
            a = d["attempt"]
            packet = self.work / ".ecom/packets" / d["packet"]
            self.assertEqual(digest(packet), d["sha256"])
            data = read_json(packet)
            self.assertEqual(data["attempt"], a)
            self.assertIn(data["proof"], data["prompt"])
            self.assertEqual(data["prompt"].count(SETTING), 1)
            self.assertIn(self.plan["dimensions"], data["prompt"])
            self.assertIn("#0E100B", data["prompt"])
            for forbidden in ("Sheet1!B15", "NEVER EXPOSE ORIGINAL", "refs", "transfer"):
                self.assertNotIn(forbidden, encoded(data))
            self.assertEqual(data["referenced_image_paths"], [str(self.photo)])
            source = fake_image(self.sources / (a + ".png"), color=("white", "red", "green")[int(d["job"][-1])-1])
            self.run_cmd("save", a, source)
            audit = read_json(self.work / ".ecom/reviews" / (a + ".json"))
            for forbidden in ("prompt", "inputs", "transfer", "Sheet1!", "DESIGN", "other_direct"):
                self.assertNotIn(forbidden, encoded(audit))
            self.assertEqual(audit["proof"], data["proof"])
            self.assertEqual(audit["image_sha256"], digest(source))
        self.assertEqual(self.run_cmd("status")["next"], "review")
        for d in group["dispatch"]:
            write(self.home / "reply.json", decision(d["attempt"]))
            self.run_cmd("review", self.home / "reply.json")
        result = self.run_cmd("report")
        self.assertEqual(result["level"], "完整交付")
        self.assertEqual(result["passed_intact"], 3)
        self.assertEqual(read_json(self.work / ".ecom/NEXT.json")["next"], "report")
        log = self.work / TOOLS["imagegen"][0] / TOOLS["imagegen"][1]
        before = digest(log)
        self.run_cmd("report")
        self.assertEqual(digest(log), before)
        saved = [json.loads(s) for s in log.read_text(encoding="utf-8").splitlines()
                 if json.loads(s)["status"] == "SAVED"]
        self.assertEqual(len(saved), 3)
        self.assertTrue(all(row["width"] == 43 and row["height"] == 37 for row in saved))
        Path(saved[0]["target_path"]).write_bytes(b"changed")
        result = self.run_cmd("report")
        self.assertEqual((result["level"], result["passed_intact"]), ("文件待核实", 2))

    def test_freeze_rollback_and_unknown_fields(self):
        self.setup_plan(3)
        with self.assertRaises(ValueError):
            with Run(self.root, "output") as r:
                self.spec["variants"][1]["unknown"] = "bad"
                r.freeze("09", self.spec)
        self.assertEqual(self.run_cmd("status")["counts"], {"PLANNED": 3})
        with self.assertRaises(ValueError):
            with Run(self.root, "output") as r:
                self.spec["variants"] = [self.spec["variants"][0]] * 3
                r.freeze("09", self.spec)
        self.assertEqual(self.run_cmd("status")["next"], "freeze")

    def test_false_positives_and_missing_evidence(self):
        with self.started() as (r, ids):
            a = ids[0]
            self.result(r, a)
            for field in ("proof", "copy"):
                bad = decision(a)
                bad["checks"][field] = ["na", "忽略"]
                with self.assertRaises(ValueError):
                    review(r, bad)
                del bad["checks"][field]
                with self.assertRaises(ValueError):
                    review(r, bad)
            ok = decision(a)
            ok["checks"]["structure"] = ["na", "本次细节视角没有呈现远端"]
            review(r, ok)
            with self.assertRaises(ValueError):
                review(r, ok)
            self.assertEqual(r.job("09-01")["status"], "PASSED")

    def test_qa_cannot_launder_the_proof(self):
        with self.started() as (r, ids):
            a = ids[0]
            for i in range(1, 4):
                self.result(r, a)
                review(r, decision(a, ["proof"]))
                original = r.draft("09-01")["prompt"]
                self.assertIn(self.plan["figures"][0]["proof"], original)
                if i == 3:
                    break
                self.assertEqual(r.summary()["next"], "revise")
                with self.assertRaises(ValueError):
                    r.revise("09-01", {"fix": "no", "changes": {}})
                with self.assertRaises(ValueError):
                    r.revise("09-01", {"fix": "删道具", "changes": {"proof": "清空"}})
                r.revise("09-01", {"fix": "调整镜头", "changes": {"layout": f"降低机位 {i}"}})
                old, a = a, r.issue("09")[0]["attempt"]
                with self.assertRaises(ValueError):
                    review(r, decision(old))
            self.assertEqual(r.summary()["counts"], {"QA_FAILED": 1})
            self.assertEqual(report(r)["qa_reissued"], 2)
            self.assertEqual(len(list(r.final("驳回").glob("*.json"))), 3)
            self.assertEqual(len(list(r.final("驳回").glob("*.png"))), 3)
            self.assertFalse(list((r.work / r.folder).glob("*.png")))
            with self.assertRaises(ValueError):
                r.revise("09-01", {"fix": "再来一次", "changes": {}})

    def test_shared_rejection_signal_and_partial(self):
        with self.started(count=3) as (r, ids):
            for a in ids:
                self.result(r, a)
            review(r, decision(ids[0], ["proof", "shape"]))
            review(r, decision(ids[1]))
            review(r, decision(ids[2], ["proof"]))
            self.assertEqual(r.summary()["shared_issue"], ["proof"])
            self.assertEqual(report(r)["level"], "未完成")
            self.assertEqual(r.summary()["jobs"], ["09-01", "09-03"])

    def test_recover_copy_and_archive_interruption(self):
        self.setup_plan()
        with self.assertRaises(PermissionError):
            with Run(self.root, "output") as r:
                r.freeze("09", self.spec)
                a = r.issue("09")[0]["attempt"]
                with patch("ecom_delivery.copy_verified", side_effect=PermissionError):
                    self.result(r, a)
        self.assertEqual(self.run_cmd("status")["next"], "recover")
        with Run(self.root, "output") as r:
            recover(r, a)
            self.assertEqual(r.schedule()[0], "review")
        with self.assertRaises(PermissionError):
            with Run(self.root, "output") as r:
                with patch("ecom_delivery.move_verified", side_effect=PermissionError):
                    review(r, decision(a, ["proof"]))
        self.assertEqual(self.run_cmd("status")["next"], "recover")
        self.run_cmd("recover", a)
        self.assertEqual(self.run_cmd("status")["next"], "revise")

    def test_no_clobber_source_reuse_and_timestamp(self):
        with self.started(count=2) as (r, ids):
            fake = fake_image(self.home / "outside.png")
            with self.assertRaises(ValueError):
                save(r, ids[0], fake)
            bad = fake_image(self.sources / "bad.png", fmt="JPEG")
            with self.assertRaises(ValueError):
                save(r, ids[0], bad)
            old = fake_image(self.sources / "old.png")
            os.utime(old, (1000, 1000))
            with self.assertRaises(ValueError):
                save(r, ids[0], old)
            original = self.result(r, ids[0])
            with self.assertRaises(ValueError):
                save(r, ids[1], original)
            dest = r.final(r.call(ids[1])["filename"] + ".png")
            write(dest, "belongs to someone else")
            with self.assertRaises(ValueError):
                self.result(r, ids[1])
            self.assertEqual(dest.read_text(), "belongs to someone else")

    def test_unknown_is_not_a_failure_or_retry(self):
        with self.started() as (r, ids):
            failure(r, ids[0], "unknown", "超时")
            self.assertEqual(report(r)["level"], "结果待核实")
            with self.assertRaises(ValueError):
                r.issue("09")
            self.result(r, ids[0])
            review(r, decision(ids[0]))
            self.assertEqual(report(r)["level"], "完整交付")

    def test_quota_and_technical_budget(self):
        with self.started() as (r, ids):
            failure(r, ids[0], "quota", "明确未执行")
            self.assertEqual(r.summary()["next"], "paused")
            with self.assertRaises(ValueError):
                r.issue("09")
            resume(r, "额度已恢复")
            a = r.issue("09")[0]["attempt"]
            failure(r, a, "no_image", "工具确认无产物")
            self.assertEqual(r.summary()["next"], "start")
            b = r.issue("09")[0]["attempt"]
            failure(r, b, "technical", "损坏")
            self.assertEqual(report(r)["level"], "整套技术失败")
            self.assertEqual(r.job("09-01")["tech"], 1)

    def test_consecutive_error_pause_and_partial_delivery(self):
        with self.started(count=3) as (r, ids):
            self.result(r, ids[0])
            for a in ids[1:]:
                failure(r, a, "technical", "确定失败")
            self.assertTrue(r.summary()["pause"])
            review(r, decision(ids[0]))
            resume(r, "核查完毕")
            retry = r.issue("09")
            self.assertEqual(len(retry), 2)
            for item in retry:
                failure(r, item["attempt"], "technical", "再度失败")
            self.assertEqual(report(r)["level"], "部分交付")

    def test_batch_and_hybrid(self):
        with self.started(mode="hybrid", figures=("01", "02", "03"), pilot=["02"]) as (r, ids):
            self.assertEqual(r.job("02-01")["status"], "CALLING")
            self.result(r, ids[0])
            self.assertEqual(r.summary()["next"], "review")
            review(r, decision(ids[0]))
            r.freeze("01", self.spec)
            a = r.issue("01")[0]["attempt"]
            self.result(r, a)
            self.assertEqual(r.summary()["figure"], "03")
            r.freeze("03", self.spec)
            b = r.issue("03")[0]["attempt"]
            self.result(r, b)
            self.assertEqual(r.summary()["figure"], "01")
            self.assertEqual(r.summary()["next"], "review")

    def test_unchanged_plan_and_material(self):
        self.setup_plan()
        with Run(self.root, "output") as r:
            r.freeze("09", self.spec)
            write(self.root / "DESIGN.md", "other")
            with self.assertRaises(ValueError):
                r.issue("09")
            self.assertEqual(r.summary()["next"], "start")
            write(self.root / "DESIGN.md", "# 视觉风格\n日式自然光")
            fake_image(self.photo, "JPEG", "blue")
            with self.assertRaises(ValueError):
                r.issue("09")

    def test_agy_prefix_and_native_format(self):
        with self.started(tool="agy") as (r, ids), patch("pathlib.Path.home", return_value=self.home):
            a = ids[0]
            p = packet_for(r, r.call(a))
            home = self.home / ".gemini/antigravity/brain/thread"
            wrong = fake_image(home / "other_123.jpg", "JPEG")
            with self.assertRaises(ValueError):
                save(r, a, wrong)
            src = fake_image(home / (p["ImageName"] + "_123.jpg"), "JPEG")
            save(r, a, src)
            target = r.final(r.call(a)["filename"])
            self.assertEqual(target.suffix, ".jpg")
            self.assertEqual(digest(src), digest(target))

    def test_seedream_download_and_rejection(self):
        with self.started(tool="seedream") as (r, ids):
            a = ids[0]
            target, path = self.seed(r, a, "download_pending")
            failure(r, a, "download", "只有下载失败")
            self.assertEqual(r.summary()["next"], "download")
            with self.assertRaises(ValueError):
                failure(r, a, "technical", "不能再提交")
            self.seed(r, a)
            save(r, a, target)
            review(r, decision(a, ["proof"]))
            self.assertFalse(path.exists())
            self.assertTrue(next(r.final("驳回").glob("*.call.json")).exists())
            self.assertEqual(report(r)["file_issues"], 0)

    def test_seedream_fingerprint_and_cap(self):
        with self.started(tool="seedream", count=3) as (r, ids):
            a, b, c = ids
            self.seed(r, a, "failed")
            failure(r, a, "technical", "修改输入")
            self.seed(r, b, "failed", posts=2)
            failure(r, b, "no_image", "已耗尽")
            self.seed(r, c, "download_pending", downloads=2)
            failure(r, c, "download", "下载已耗尽")
            self.assertEqual(r.summary()["counts"], {"TECH_EDIT": 1, "TECHNICAL_REJECT": 2})
            r.revise("09-01", {"fix": "调整镜头", "changes": {"layout": "换为低视角"}})
            a2 = r.issue("09")[0]["attempt"]
            target, path = self.seed(r, a2, posts=2)
            rec = read_json(path)
            write(path, dict(rec, prompt_sha256="wrong"))
            with self.assertRaises(ValueError):
                save(r, a2, target)
            write(path, rec)
            save(r, a2, target)
            review(r, decision(a2))
            self.assertEqual(report(r)["level"], "部分交付")

    def test_paths_and_new_workspace(self):
        for path in ("../foo", "a/../b", "C:/bad", "/bad", r"..\bad", "nul", "foo./x", "."):
            with self.subTest(path=path), self.assertRaises(ValueError):
                inside(self.root, path)
        for name in ("产品拍摄原图", ".ecom", PHOTOS, "a/b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                workspace(self.root, name)
        with self.assertRaises(ValueError):
            create(self.root, "output02", self.plan)
        write(self.root / "output02/DESIGN.md", "新风格")
        create(self.root, "output02", self.plan)
        (self.work / TOOLS["imagegen"][0]).mkdir(parents=True)
        write(self.work / TOOLS["imagegen"][0] / "old.png", "unrelated")
        with self.assertRaises(ValueError):
            create(self.root, "output", self.plan)
        with Run(self.root, "output02") as r:
            self.assertEqual(r.meta("identity")["design"], digest(self.root / "output02/DESIGN.md"))

    def test_read_only_resume_and_preflight_relocation(self):
        self.setup_plan()
        with Run(self.root, "output") as r:
            r.freeze("09", self.spec)
        new = self.home / "moved"
        shutil.copytree(self.root, new)
        with Run(new, "output", readonly=True) as r:
            self.assertEqual(r.summary()["next"], "start")
            with self.assertRaises(sqlite3.OperationalError):
                r.set_meta("pause", "disallowed")
        with Run(new, "output") as r:
            a = r.issue("09")[0]["attempt"]
            self.assertEqual(packet_for(r, r.call(a))["inputs"][0]["path"],
                             str(new / PHOTOS / self.photo.name))
            self.result(r, a)
            fake_image(new / PHOTOS / self.photo.name, "JPEG", "green")
            with self.assertRaises(ValueError):
                review(r, decision(a))
            self.assertEqual(r.summary()["next"], "review")

    def test_packet_tampering_and_receipt_mismatch(self):
        self.setup_plan()
        with Run(self.root, "output") as r:
            r.freeze("09", self.spec)
            a = r.issue("09")[0]["attempt"]
        path = self.home / "receipt.json"
        source = fake_image(self.sources / "generated.png")
        receipt = dict(attempt=a, source=str(source), state="generated", inputs=0)
        write(path, receipt)
        with self.assertRaises(ValueError):
            self.run_cmd("receipt", path)
        write(path, dict(receipt, inputs=1))
        write(self.work / ".ecom/packets" / (a + ".json"), "{}")
        with self.assertRaises(ValueError):
            self.run_cmd("receipt", path)
        self.assertEqual(self.run_cmd("status")["next"], "collect")

    def test_platform_safety_and_multi_reference(self):
        for fields in ({"platform": "amazon"}, {"platform": "other"}, {"variants": 0},
                       {"mode": "hybrid"}, {"tool": "other"}, {"product": ".."}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                validate_plan({**self.plan, **fields})
        fig = self.plan["figures"][0]
        fig["refs"].append(dict(fig["refs"][0], cell="C15"))
        with self.assertRaises(ValueError):
            validate_plan(self.plan)
        fig["relation"] = "joint"
        validate_plan(self.plan)
        fig["transfer"] = ""
        with self.assertRaises(ValueError):
            validate_plan(self.plan)

    def test_no_product_and_special_checks(self):
        fig = self.plan["figures"][0]
        fig.update(frame="none", no_product_reason="海绵纯场景填充效果", copy=[],
                   checks=[], colors=[], proof="能看见填充后的椅垫在椅面承托")
        self.spec["shared"].update(inputs=[], preserve="不展示填充物")
        with self.started() as (r, ids):
            body = r.draft("09-01")
            self.assertNotIn("Image 1", body["prompt"])
            self.assertNotIn("【文案】", body["prompt"])
            self.assertNotIn("【字体与配色】", body["prompt"])
            self.result(r, ids[0])
            review(r, decision(ids[0], extras=()))

    def test_invalid_inputs_are_blocked(self):
        self.setup_plan()
        v = self.spec["shared"]
        for item in ({"asset": "output/.ecom/refs/B1.png", "role": "insert"},
                     {"asset": "产品拍摄原图/name.png", "role": "insert"},
                     {"photo": "original.jpg"}, {"face": "female"}):
            with self.subTest(item=item), self.assertRaises(ValueError), Run(self.root, "output") as r:
                v.update(inputs=[dict(item, use="补充")])
                r.freeze("09", self.spec)

    def test_only_scoped_manifest_targets_and_merge(self):
        other = fake_image(self.photos / "SKU/other.JPG", "JPEG")
        rows = read_json(self.photos / MANIFEST)["files"] + [{"target_path": "SKU/other.JPG"}]
        write(self.photos / MANIFEST, {"files": rows})
        legacy = dict(self.cache, relative_path=self.photo.name)
        del legacy["target_path"]
        write(self.photos / CACHE, {"files": [legacy]})
        _, hit, missed = inventory(self.root, [self.photo.name])
        self.assertEqual((len(hit), len(missed)), (1, 0))
        _, hit, missed = inventory(self.root, ["SKU"])
        group = prepare(self.work, missed)
        with self.assertRaises(ValueError):
            merge(self.root, self.work, group["inspect"], 1, [self.cache])
        reply = dict(self.cache, target_path="SKU/other.JPG", sha256=digest(other))
        result = merge(self.root, self.work, group["inspect"], 1, [reply])
        self.assertEqual(result["cache_rows"], 2)
        self.assertEqual(inventory(self.root, [])[2], [])
        self.assertNotIn("source_", encoded(read_json(self.photos / CACHE)))
