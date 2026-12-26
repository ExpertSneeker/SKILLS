"""Compile small, isolated creator and reviewer packets from a frozen plan."""
from pathlib import Path
import re

from ecom_paths import IMAGE_EXTS, PHOTOS, component, digest, inside, require, text
from ecom_surface import artwork, check_prompt, check_shared, check_surface, sample_only
from fabric_hex import describe_hex
from materials import registry, photo, selected, cache

TOOLS = {
    "imagegen": ("gpt-images-2-direct", "_imagegen_manifest.jsonl", 5),
    "agy": ("agy-imagegen-direct", "_agy_imagegen_manifest.jsonl", 3),
    "seedream": ("seedream5-pro-direct", "_seedream_manifest.jsonl", 10),
}
KINDS = {"temu": ("主图", "副图", "详情页"), "amazon": ("主图", "副图", "Basic A+", "Premium A+"),
         "rakuten": ("主图", "副图")}
# Delivery type, not the subject of the photo or its aspect ratio, determines stacking.
STACKED_COPY = {"temu": ("详情页",), "amazon": ("Basic A+", "Premium A+")}
EDGE_NOTE = ("上下连续浏览。文字贴近上沿或下沿时，从最外笔画向画内收。大标题留约半个自身字高，"
             "正文、标签和数字留约一个正文字高作参考，随画幅、字重和疏密微调。已有空隙不叠加。"
             "保持易读字号，背景可满幅，不加白边或宽空带。")
MISSION = "帮助买家凭真实画面看懂产品解决什么问题、如何使用、是否适合自己的生活，不夸大效果。"
CHECKS = ("perspective", "shape", "scale", "structure", "proof")
EXTRA = ("dimensions", "copy", "color", "fit")
FRAMES = ("whole", "scene", "detail", "compare", "diagram", "none")
PROFILE = ("inputs", "view", "scene", "preserve", "layout", "style", "copy_layout",
           "font", "person", "scale", "allow", "color_detail")
SETTING = ("丰富的生活化布景，物品为日本家庭常见的生活用品。背景陈设不遮挡商品关键部位，"
           "不与商品同类或相似，不抢主体，也不暗示为售卖内容。")


def stacked_copy(platform, fig):
    return bool(fig["copy"]) and fig["kind"] in STACKED_COPY.get(platform, ())


def validate_references(fig):
    """Private planning annotations. Do not copy these source notes into either worker packet."""
    refs = fig.get("refs", [])
    require(isinstance(refs, list), "refs 应为数组")
    for ref in refs:
        for field in ("cell", "intent", "form"):
            text(ref.get(field), field, 300)
    if refs:
        text(fig.get("transfer"), "transfer", 500)
        require(len({r["cell"] for r in refs}) == len(refs), "参考图定位重复，请注明工作表或序号")
    if len(refs) > 1:
        require(fig.get("relation") in ("joint", "steps", "alternative", "conflict"),
                "多参考请区分互补、步骤、备选和冲突并注明取舍")


def coverage(plan):
    """Compare the requested items and figure map, independent of the generation gates."""
    requested = plan.get("requested", [])
    require(isinstance(requested, list), "requested 应为交付项数组")
    targets = [text(v, "requested", 120) for v in requested]
    require(len(targets) == len(set(targets)), "交付项重复，同一行的多张需求用 /1、/2 区分")
    covered = set()
    unbound = []
    for fig in plan["figures"]:
        parts = fig.get("covers", [])
        require(isinstance(parts, list), "covers 应为交付项数组")
        covered.update(text(v, "covers", 120) for v in parts)
        if not parts:
            unbound.append(text(fig["id"], "id", 12))
    missing = sorted(set(targets) - covered)
    extra = sorted(covered - set(targets))
    return dict(requested=len(targets), figures=len(plan["figures"]),
                ok=bool(targets) and not (missing or extra or unbound),
                missing=missing[:6], extra=extra[:6], unbound=unbound[:8])


def validate_plan(plan):
    platform = plan["platform"]
    require(platform in KINDS and plan["tool"] in TOOLS, "平台或工具无效")
    component(plan["product"])
    for field in ("dimensions", "facts", "language", "unit"):
        text(plan.get(field), field, 1200)
    require(plan.get("mode", "standard") in ("standard", "batch", "hybrid"), "调度方式无效")
    require(type(plan.get("variants", 3)) is int and plan.get("variants", 3) in (1, 2, 3),
            "版本数为 1、2 或 3")
    require(plan.get("resolution", "1K") in ("1K", "2K"), "Seedream 分辨率无效")
    require(isinstance(plan.get("scope", []), list), "scope 必须是目录/文件列表")
    require(isinstance(plan["figures"], list) and plan["figures"], "缺少图号")
    if "motivation" in plan:
        text(plan["motivation"], "motivation", 240)
    if "visual" in plan:
        # Private cross-figure direction. Only each version's resolved style is rendered.
        text(plan["visual"], "visual", 160)
    if "requested" in plan or any("covers" in f for f in plan["figures"]):
        checks = coverage(plan)
        require(checks["ok"], "需求行未覆盖、范围外或图号无对应，请用 coverage 核查 " + str(checks))
    figures = {}
    for spec in plan["figures"]:
        fig = {**plan.get("defaults", {}), **spec}
        ident = fig["id"]
        require(isinstance(ident, str) and re.fullmatch(r"[0-9]{2,4}", ident)
                and ident == f"{int(ident):02}" and int(ident) and ident not in figures,
                "图号重复或无效，使用 01、02…100…")
        component(fig["name"])
        component(f"{ident}_{plan['product']}_{fig['name']}_direct03-驳回-r3.call.json")
        validate_references(fig)
        for field in ("question", "proof", "goal"):
            text(fig.get(field), field, 280)
        require(fig["kind"] in KINDS[platform] and fig["frame"] in FRAMES, "交付类型或取景无效")
        require(fig["kind"] != "主图" or fig["frame"] in ("whole", "scene"), "主图需完整展示")
        require(re.fullmatch(r"[1-9]\d*:[1-9]\d*", fig["ratio"]), "构图比例无效")
        require(platform != "rakuten" or fig["ratio"] == "1:1", "乐天比例必须为 1:1")
        require(isinstance(fig["copy"], list) and all(text(v, "copy") for v in fig["copy"]),
                "copy 应为文案数组，无文字传 []")
        require(not (platform == "amazon" and fig["kind"] == "主图" and fig["copy"]),
                "Amazon 主图不可含文案")
        checks = fig.get("checks", [])
        require(isinstance(checks, list) and set(checks) <= set(EXTRA) and len(set(checks)) == len(checks),
                "专项检查无效")
        require("color" not in checks or fig.get("colors"), "验色需有明确目标色")
        if platform == "amazon":
            require(not any(re.search(r"[\u3400-\u9fff]|\b(?:perfect|guaranteed|forever)\b|#1\b|100%",
                                      line, re.I) for line in fig["copy"]), "Amazon 文案语言或违禁词待复核")
        if platform == "temu":
            require(not any(re.search(r"[\u3400-\u9fff]", line) for line in fig["copy"]),
                    "TEMU 文案不可含中文")
        if fig["frame"] == "none":
            text(fig.get("no_product_reason"), "no_product_reason")
        elif fig.get("line_art"):
            require(not fig.get("colors"), "纯线稿不设产品填色")
        else:
            require(fig.get("colors"), "缺少最终配色")
        for item in fig.get("colors", []):
            require(re.fullmatch(r"#[a-fA-F0-9]{6}", item["hex"]), "需要 #RRGGBB")
            text(item["zone"], "zone")
            text(item["source"], "颜色来源")
        mode = fig.get("color_mode", "target")
        require(mode in ("target", "original"), "color_mode 仅支持 target / original")
        if mode == "original":
            require(fig["frame"] != "none" and not fig.get("line_art") and
                    len(fig.get("colors", [])) == 1, "原色直用只适用于已核实的单一实拍配色")
        for key in ("facts", "dimensions"):
            if key in fig:
                text(fig[key], key, 1200)
        figures[ident] = fig
    if platform == "rakuten":
        require(sum(f["kind"] == "主图" for f in figures.values()) <= 1, "乐天只能有一张主图")
        require(not any(f["kind"] == "主图" for f in list(figures.values())[1:]), "乐天主图须在首位")
    if plan.get("mode") == "hybrid":
        require(plan.get("pilot") and set(plan["pilot"]) <= figures.keys(), "请指定代表图号 pilot")
    return figures


def design_paths(root, work, plan):
    rel = plan["brief"]
    require(not rel.casefold().startswith(("output", PHOTOS)) and not any(
            t in rel for t in ("原图", "禁止读取", ".ecom/"))
            and Path(rel).suffix.lower() in (".xlsx", ".xls", ".csv", ".md", ".txt", ".pdf"),
            "需要项目内需求表")
    brief = inside(root, rel)
    design = inside(root if work.name == "output" else work, "DESIGN.md")
    require(brief.is_file() and brief.stat().st_size and design.is_file() and
            design.read_text(encoding="utf-8-sig").strip(), "缺有效需求表或 DESIGN")
    return {"brief": digest(brief), "design": digest(design)}


class Inputs:
    def __init__(self, root, work, plan):
        self.root, self.work = root, work
        files = registry(root)
        self.files = {k: files[k] for k in selected(files, plan.get("scope"))}
        self.entries = cache(root, self.files)
        self.tool, self.platform = plan["tool"], plan["platform"]

    def resolve(self, item, index, product):
        use = text(item["use"], "use")
        require(set(item) <= {"use", "photo", "face", "asset", "role"}, "输入项字段无效")
        require(sum(k in item for k in ("photo", "asset", "face")) == 1, "输入角色不唯一")
        if "photo" in item:
            require(product, "无产品图不应传实拍")
            rel = item["photo"]
            path, sha = photo(self.root, self.files, rel)
            record = self.entries.get(rel, {})
            require(record.get("sha256") == sha, "当前实拍尚无有效检查记录")
            display = item.get("role") == "swatch"
            require(not (index == 1 and display), "色样不能作为整件商品底图")
            require(display or not sample_only(rel, record),
                    f"Image {index} 疑为独立样片。默认移除并重排编号。仅明确上图的色样用 swatch，误判请核实登记分类")
            role = "swatch" if display else ("edit target" if index == 1 else "detail/structure")
        else:
            require(not (index == 1 and product), "Image 1 必须是登记实拍")
            if "face" in item:
                require(self.platform == "rakuten" and item["face"] in ("male", "female"),
                        "无效固定头像")
                path = inside(Path(__file__).resolve().parents[1],
                              "assets/rakuten-person/" + item["face"] + "-face.jpg")
                role = "person identity reference"
            else:
                rel = item["asset"]
                role = item["role"]
                require(role in ("swatch", "insert", "structure", "supporting"), "辅助素材角色无效")
                require(role == "swatch" or not sample_only(rel),
                        f"Image {index} 独立样片仅用于明确展示的色样，不作商品外观依据")
                require(not any(s in rel.casefold() for s in ("原图", "禁止读取", "驳回", ".ecom/",
                            "_direct0", "-direct/", "2560px拍摄图")), "不允许此辅助输入")
                if rel.startswith(self.work.name + "/assets/"):
                    path = inside(self.work, rel[len(self.work.name)+1:])
                else:
                    require(not rel.lower().startswith("output") and not rel.startswith(self.work.name + "/"),
                            "不得引用旧工作区或其他成图")
                    path = inside(self.root, rel)
                require(path.suffix.lower() in IMAGE_EXTS, "辅助素材须为 JPEG/PNG")
            sha = digest(path)
        return {"role": role, "path": str(path), "sha256": sha, "use": use}

    def bind(self, variant, fig):
        items = variant["inputs"]
        product = fig["frame"] != "none"
        require(isinstance(items, list) and (not product or items) and
                len(items) <= TOOLS[self.tool][2], "工具输入数量错误")
        result = [self.resolve(a, i, product) for i, a in enumerate(items, 1)]
        require(len(result) == len({Path(a["path"]) for a in result}), "输入路径重复")
        return result


def merged_variants(plan, packet):
    """Use the same shallow overrides for planning and production, including lists."""
    base = {**plan.get("shared", {}), **packet.get("shared", {})}
    return [{**base, **item} for item in packet["variants"]]


def compile_variant(plan, fig, variant, inputs):
    """Only visible instructions reach the image tool. Exact copy and proof are shared."""
    require(set(variant) <= set(PROFILE), "存在未知变体字段")
    for k in ("layout", "style", "view", "scale"):
        text(variant.get(k), k, 2200)
    require(isinstance(variant.get("scene"), bool), "scene 必须为 true/false")
    require(fig["frame"] != "scene" or variant["scene"], "场景取景应启用场景前缀")
    check_shared(plan, fig)
    bound = inputs.bind(variant, fig)
    visible = {k: v for k, v in variant.items()
               if k not in ("allow", "inputs", "scene") and
               (fig["copy"] or k not in ("font", "copy_layout")) and
               (fig.get("colors") or k != "color_detail")}
    visible.update({f"inputs[{i}].use": src["use"] for i, src in enumerate(bound)})
    check_surface(visible)
    rakuten = plan["platform"] == "rakuten"
    prefix = "Amazon E-commerce Product Imagery"
    if rakuten:
        prefix = "Rakuten Ichiba E-commerce Image"
        if variant["scene"]:
            prefix += ", shot on iPhone in a lived-in Japanese home, natural light"
    fields = {"图片比例": fig["ratio"], "画面目标": fig["goal"]}
    if bound:
        fields["产品输入"] = "\n".join(f"Image {i} = {r['role']}，{r['use']}"
                                     for i, r in enumerate(bound, 1))
    if fig["frame"] != "none":
        dims = fig.get("dimensions", plan["dimensions"]).rstrip().rstrip("。")
        fields["修改与保持"] = (
            text(variant.get("preserve"), "preserve", 3500)
            + "\n以 Image 1 为唯一产品主体，保留实拍身份、比例、结构及原有表面表现。"
            + f"产品真实尺寸为{dims}。先据此校验人物、载体、道具与商品的相对尺度，再调整机位和取景。"
            + "除文案清单明确指定的标注外，不把尺寸或校验信息画成文字或尺寸线。")
    elif variant.get("preserve"):
        fields["修改与保持"] = text(variant["preserve"], "preserve", 3500)
    layout = (fig["proof"] + "\n" + variant["layout"] + "\n" + variant["view"]
              + "\n" + variant["scale"])
    if rakuten and variant["scene"] and not fig.get("setting_override"):
        layout += "\n" + SETTING
    if not fig["copy"]:
        layout += "\n画面中不允许出现文字。"
    if fig["kind"] == "主图":
        layout += "\n商品完整入镜，不裁切。"
        if rakuten:
            layout += "白底或照片背景，无边框。文字、徽章、图标等非商品元素合计不超过画面面积 20%。"
    fields["画面构成"] = layout
    if fig.get("color_mode") == "original":
        # Retain the confirmed swatch for the plan and reviewer, not as a recolouring instruction.
        require(not variant.get("color_detail"), "原色直用不叠加 color_detail，换色请用 target")
        fields["颜色/面料"] = "直接保留 Image 1 商品实拍本色，不重新上色或均匀铺色。"
    elif fig.get("colors"):
        colors = [f"{c['zone']} {c['hex'].upper()}，{describe_hex(c['hex'])['descriptor']}"
                  for c in fig["colors"]]
        fields["颜色/面料"] = ("；".join(colors) + "。以上为中性白光下受光面颜色，光影只改变明暗，"
                            "不把 HEX 画成文字。" + variant.get("color_detail", ""))
    if fig["copy"]:
        language_rule = ("画面文字仅限清单中的日语，不得出现中文或英文。"
                         if rakuten and not fig.get("brand_exception") else "")
        placement = text(variant.get("copy_layout"), "copy_layout", 1200)
        if stacked_copy(plan["platform"], fig):
            placement += "\n" + EDGE_NOTE
        fields["文案"] = language_rule + placement + artwork(fig["copy"])
    fields["风格"] = variant["style"]
    if fig["copy"]:
        fields["字体与配色"] = text(variant.get("font"), "font", 1200)
    if variant.get("person"):
        fields["人物"] = text(variant["person"], "person", 1600)
    prompt = prefix + "\n\n" + "\n\n".join(f"【{k}】\n{v}" for k, v in fields.items())
    check_prompt(prompt, fig["copy"])
    require(not re.search(r"(?:[A-Za-z]:[\\/]|file://|_manifest\.json|反推专用|参考图[片 ]*\d|source_path|"
                          r"num_last_images_to_include|referenced_image_paths)", prompt, re.I),
            "提示词混有路径、内部记录或未传入引用")
    numbers = {int(v) for v in re.findall(r"(?<![a-zA-Z])Image\s*(\d+)", prompt, re.I)}
    require(numbers == set(range(1, len(bound)+1)), "Image N 引用越界")
    return {"prompt": prompt, "inputs": bound, "view": variant["view"], "scale": variant["scale"],
            "allow": text(variant["allow"], "allow") if variant.get("allow") else "按本图取景及用途判定"}


def buyer(fig):
    return {k: fig[k] for k in ("question", "proof", "frame", "kind")}


def review_packet(plan, fig, draft, image_path, attempt):
    return {"attempt": attempt, "mission": MISSION, **buyer(fig), "image": str(image_path),
            "photos": [a["path"] for a in draft["inputs"] if a["role"] in ("edit target", "detail/structure")],
            "facts": fig.get("facts", plan["facts"]),
            "dimensions": fig.get("dimensions", plan["dimensions"]),
            **{k: draft[k] for k in ("view", "scale", "allow")},
            "checks": list(CHECKS) + fig.get("checks", []),
            "expected_copy": fig["copy"] if "copy" in fig.get("checks", []) else [],
            "colors": [dict(zone=c["zone"], hex=c["hex"]) for c in fig.get("colors", [])]
                      if "color" in fig.get("checks", []) else []}
