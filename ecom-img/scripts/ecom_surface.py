"""Keep product surface appearance in the photos. Do not rewrite locked artwork copy."""
from pathlib import Path
import re
import unicodedata

from ecom_paths import require


# Catch frequent leaks from catalogue notes in ANY rendered field, including negative
# instructions. This is a backstop for the author, not a classifier of every material.
_SURFACE = re.compile(
    r"纹理|肌理|织纹|布纹|木纹|石纹|皮纹|毛纹|竹纹|皮革纹|编织纹|拉丝纹|颗粒感|绒感|绒向|毛向|毛流|"
    r"纹路(?:更|更加|十分)?(?:清晰|细密|细腻|均匀|明显|粗大|深浅)|(?:粗细|深浅|疏密)不一的纹路|"
    r"绒[毛条脊峰槽纹尖光面]|[长短细密条竖]绒|细织|纱线|经纬(?:线|纱|交织)|织法|针织纹|毛绒层次|"
    r"(?:雪尼尔|灯芯绒|粗麻|长毛绒|羊羔绒|法兰绒|斜纹布)|"
    r"(?:木材|陶瓷|木板|金属|皮革|外壳|外套|面料|织物|表面|布料|布面|皮面|漆面)(?:呈现?|具有|带有|的|是|为)?"
    r"(?:拉丝|磨砂|镜面|凹凸|细密|细腻|粗糙|颗粒|哑光|亮面|光泽|反光|纹路)|"
    r"(?:细密|粗糙|磨砂|光滑|编织|粗织|网格状|有颗粒感的)(?:的)?(?:表面|面料|布面|皮面|外壳|皮革|织物)|"
    r"(?:粗大|粗糙|粗犷|细小|细腻|细密|清晰|密集|均匀|明显|规则|平行)(?:的)?(?:网格状)?(?:织物|纤维|绒|纹路|布面|孔隙|毛孔|网眼)|"
    r"(?:外皮|外布|材质)(?:的|呈|有|为|呈现|具有|带有|保持|保留)?(?:哑光|亮面|粗糙|细密|细腻|颗粒|磨砂|光泽|反光|纹路)|"
    r"生地の質感|木目|織り?目|毛並み?|起毛感|シボ感|テクスチャ|"
    r"\b(?:textures?|textured|weaves?|[a-z-]+[ -]grained|(?:wood|leather|fabric)[ -]?grain|"
    r"(?:dense|fine|coarse|ribbed|plush|short|long)[ -](?:knit|ribs?|pile|fib(?:er|re)s?|nap|woven)|"
    r"(?:brushed|hammered)[ -](?:metal|steel|aluminium|aluminum)|(?:grainy|rough|pebbled|ribbed|woven)[ -](?:fabric|surface|leather)|"
    r"chenille|corduroy)\b", re.I)
_SKIN = re.compile(r"(?:皮肤|肌肤)(?:有|呈现|保留)?(?:真实|自然)?(?:的)?纹理|(?:real(?:istic)? |natural )?skin texture\b", re.I)
_SAMPLE = re.compile(
    r"独立(?:布(?:料|片|块|面|样)|面料|材质|织物)|面料样|布样|样布|色样卡|仅(?:见|有|为)?(?:面料|布料|织物|布面)|"
    r"(?:面料|织物|布料|布面|平布)(?:极近|局部)?(?:微距|特写)|(?:fabric|material|textile)[ _-]?(?:swatch|sample)|"
    r"swatches?|生地見本", re.I)
_PART = re.compile(r"包边|滚边|提手|缝脚|拉链|接缝|拉点|门板|扶手|车线|缝线|finished product|\bseam\b", re.I)


def sample_only(rel, record=None):
    """Use inspected identity first. Old caches can only provide hints."""
    if record and "sample_only" in record:
        return record["sample_only"]
    info = " ".join(record.get(k, "") for k in ("facts", "completeness")) if record else ""
    if _PART.search(info) and not re.search(r"独立(?:样|布|面料)|样布|布样|面料样片", info):
        return False
    return bool(_SAMPLE.search(info) or _SAMPLE.search(rel) or
                any(p.casefold() in {"面料", "布料", "面料&色块图", "面料图", "材质小样", "fabric samples"}
                    for p in Path(rel).parts[:-1]))


def check_surface(fields):
    hits = []
    for name, value in fields.items():
        if not isinstance(value, str):
            continue  # Shape/type errors belong to the normal field validation.
        s = unicodedata.normalize("NFKC", value)
        if _SURFACE.search(_SKIN.sub("", s)):
            hits.append(name)
    require(not hits, "商品表面只按实拍还原。请改写 " + " / ".join(hits[:6]) +
            " 中的材质外观描述，只写区域、机位或动作。保留指定上图原文。")


def check_shared(plan, fig):
    fields = {"goal": fig["goal"], "proof": fig["proof"]}
    if fig["frame"] != "none":
        fields["dimensions"] = fig.get("dimensions", plan["dimensions"])
    if fig.get("color_mode") != "original":
        fields.update({f"colors[{i}].zone": c["zone"] for i, c in enumerate(fig.get("colors", []))})
    check_surface({fig["id"] + "." + k: v for k, v in fields.items()})


def check_prompt(prompt, copy):
    """Exempt exactly the compiler's literal typesetting block, never its layout instructions."""
    if copy:
        block = artwork(copy)
        require(prompt.count(block) == 1, "上图原文区块丢失或重复，重新核对版式与文案")
        prompt = prompt.replace(block, "", 1)
    check_surface({"生图正文": prompt})


def artwork(copy):
    return "\n只出现下列文字，按顺序逐条准确呈现：\n" + "\n".join(f"“{line}”" for line in copy)
