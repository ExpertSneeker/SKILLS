#!/usr/bin/env python3
"""计算单色面料／色块图受光面的代表色（sRGB HEX）与固定颜色描述。

主 Agent 只按宽高比例框出面料区域；脚本排除水珠、高光及其暗边，
在剩余面料像素中取 L* 第 60–85 百分位的受光面主体，在线性 RGB 中求均值。
"""

import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
import tempfile

from PIL import Image, ImageChops, ImageFilter, ImageOps

ALGORITHM_VERSION = "fabric-hex-1"
MAX_EDGE = 1024
DEFAULT_BAND = (60.0, 85.0)
DARK_BAND = (15.0, 35.0)
HIGHLIGHT_PERCENTILE = 98.0
CONTRAST_FACTOR = 2.5
MIN_CONTRAST = 12
MEDIAN_SIZE = 5
MIN_VALID_PIXELS = 1500
MIN_VALID_RATIO = 0.2
STRONG_LIGHTING_DE = 8.0
RELATIVE_COLORIMETRIC = 1
BOX = getattr(Image, "Resampling", Image).BOX

WHITE = (0.95047, 1.0, 1.08883)
SRGB_TO_XYZ = (
    (0.4124564, 0.3575761, 0.1804375),
    (0.2126729, 0.7151522, 0.0721750),
    (0.0193339, 0.1191920, 0.9503041),
)
HUE_NAMES = ((15, "玫红"), (45, "红"), (75, "橙"), (115, "黄"), (160, "绿"),
             (230, "蓝绿"), (310, "蓝"), (345, "紫"), (360, "玫红"))
TINT_NAMES = ((45, "红"), (100, "暖"), (160, "绿"), (230, "蓝绿"), (310, "蓝"), (345, "紫"), (360, "红"))


class ValidationError(Exception):
    pass


def _to_linear(value):
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


LINEAR = [_to_linear(i / 255) for i in range(256)]
WEIGHT_R = [SRGB_TO_XYZ[1][0] * v for v in LINEAR]
WEIGHT_G = [SRGB_TO_XYZ[1][1] * v for v in LINEAR]
WEIGHT_B = [SRGB_TO_XYZ[1][2] * v for v in LINEAR]


def _to_srgb8(value):
    value = min(max(value, 0.0), 1.0)
    encoded = 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055
    return int(round(encoded * 255))


def _lab_f(t):
    return t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116


def lightness(y):
    return 116 * _lab_f(y) - 16


def linear_to_lab(rgb):
    x, y, z = (sum(row[i] * rgb[i] for i in range(3)) for row in SRGB_TO_XYZ)
    fx, fy, fz = _lab_f(x / WHITE[0]), _lab_f(y / WHITE[1]), _lab_f(z / WHITE[2])
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def lch(lab):
    return (lab[0], math.hypot(lab[1], lab[2]), math.degrees(math.atan2(lab[2], lab[1])) % 360)


def hex_of(rgb):
    return "#%02X%02X%02X" % tuple(_to_srgb8(v) for v in rgb)


def parse_hex(value):
    text = value.strip().lstrip("#")
    if len(text) != 6 or any(c not in "0123456789abcdefABCDEF" for c in text):
        raise ValidationError("hex must look like #RRGGBB")
    return tuple(LINEAR[int(text[i:i + 2], 16)] for i in (0, 2, 4))


def delta_e2000(lab1, lab2):
    l1, a1, b1 = lab1
    l2, a2, b2 = lab2
    c_mean = (math.hypot(a1, b1) + math.hypot(a2, b2)) / 2
    g = 0.5 * (1 - math.sqrt(c_mean ** 7 / (c_mean ** 7 + 25 ** 7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360
    h2p = math.degrees(math.atan2(b2, a2p)) % 360
    dl, dc = l2 - l1, c2p - c1p
    dh = 0.0
    if c1p * c2p:
        dh = h2p - h1p
        if dh > 180:
            dh -= 360
        elif dh < -180:
            dh += 360
    dhp = 2 * math.sqrt(c1p * c2p) * math.sin(math.radians(dh / 2))
    l_mean, cp_mean = (l1 + l2) / 2, (c1p + c2p) / 2
    if not c1p * c2p:
        h_mean = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        h_mean = (h1p + h2p) / 2
    else:
        h_mean = (h1p + h2p + 360) / 2 if h1p + h2p < 360 else (h1p + h2p - 360) / 2
    t = (1 - 0.17 * math.cos(math.radians(h_mean - 30)) + 0.24 * math.cos(math.radians(2 * h_mean))
         + 0.32 * math.cos(math.radians(3 * h_mean + 6)) - 0.20 * math.cos(math.radians(4 * h_mean - 63)))
    d_theta = 30 * math.exp(-((h_mean - 275) / 25) ** 2)
    rc = 2 * math.sqrt(cp_mean ** 7 / (cp_mean ** 7 + 25 ** 7))
    sl = 1 + 0.015 * (l_mean - 50) ** 2 / math.sqrt(20 + (l_mean - 50) ** 2)
    sc = 1 + 0.045 * cp_mean
    sh = 1 + 0.015 * cp_mean * t
    rt = -math.sin(math.radians(2 * d_theta)) * rc
    return math.sqrt((dl / sl) ** 2 + (dc / sc) ** 2 + (dhp / sh) ** 2 + rt * (dc / sc) * (dhp / sh))


def _name_for(hue, table):
    for upper, name in table:
        if hue < upper:
            return name
    return table[-1][1]


def _gray_name(l_star):
    for upper, name in ((30, "近黑色"), (45, "深灰色"), (65, "中灰色"), (85, "浅灰色")):
        if l_star < upper:
            return name
    return "近白色"


def describe(lab):
    """由 L*、C*、h 换算固定的中文颜色描述。"""
    l_star, chroma, hue = lch(lab)
    if chroma < 6:
        name = _gray_name(l_star)
        if chroma >= 2.5 and 20 <= hue < 110:
            name += "，略偏暖"
        elif chroma >= 2.5 and 180 <= hue < 300:
            name += "，略偏冷"
        return name
    if 40 <= hue < 115 and l_star >= 80 and chroma < 18:
        name = "米色"
    elif chroma < 12:
        tint = _name_for(hue, TINT_NAMES)
        if tint == "红" and l_star >= 65:
            tint = "粉"
        return f"{_gray_name(l_star)}，偏{tint}"
    elif 40 <= hue < 95 and l_star < 80 and (l_star < 48 or chroma < 0.5 * l_star):
        name = "棕色"
    elif 95 <= hue < 125 and l_star < 65:
        name = "橄榄绿色"
    elif (hue < 45 or hue >= 330) and l_star >= 65:
        name = "粉色"
    else:
        name = _name_for(hue, HUE_NAMES) + "色"
    shift = 15 if name == "黄色" else 0  # 黄色本身明度高，明度词整体上移
    if l_star < 25 + shift:
        light = "很深"
    elif l_star < 45 + shift:
        light = "深"
    elif l_star < 65 + shift:
        light = "中等明度"
    elif l_star < 85 + shift or chroma >= 40:
        light = "浅"
    else:
        light = "很浅"
    saturation = "低饱和" if chroma < 20 else "中等饱和" if chroma < 40 else "高饱和"
    return f"{light}、{saturation}的{name}"


def _round(values, digits=2):
    return [round(v, digits) for v in values]


def describe_hex(value):
    lab = linear_to_lab(parse_hex(value))
    return {
        "algorithm_version": ALGORITHM_VERSION,
        "hex": "#" + value.strip().lstrip("#").upper(),
        "lab": _round(lab),
        "lch": _round(lch(lab)),
        "descriptor": describe(lab),
    }


def percentile(sorted_values, q):
    position = (len(sorted_values) - 1) * q / 100
    low = math.floor(position)
    high = min(low + 1, len(sorted_values) - 1)
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (position - low)


def _odd(value):
    value = max(5, int(round(value)))
    return value if value % 2 else value + 1


def _check_region(region):
    if len(region) != 4:
        raise ValidationError("region must be x0,y0,x1,y1")
    x0, y0, x1, y1 = region
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        raise ValidationError("region must satisfy 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1")


def load_srgb(data):
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    icc = image.info.get("icc_profile")
    if not icc:
        return image.convert("RGB"), "assumed_srgb"
    try:
        from PIL import ImageCms

        if image.mode not in ("RGB", "CMYK", "L"):
            image = image.convert("L" if image.mode == "LA" else "RGB")
        source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        converted = ImageCms.profileToProfile(image, source, ImageCms.createProfile("sRGB"),
                                              renderingIntent=RELATIVE_COLORIMETRIC, outputMode="RGB")
    except Exception as exc:
        raise ValidationError(f"ICC conversion to sRGB failed: {exc}") from exc
    return converted, "converted_to_srgb"


def _sample(image, regions):
    """返回像素、L*、区域内像素数、有效像素（按宏观亮度排序）、排除掩膜和计算尺寸。"""
    w, h = image.size
    pixels = list(getattr(image, "get_flattened_data", image.getdata)())
    l_values = [lightness(WEIGHT_R[r] + WEIGHT_G[g] + WEIGHT_B[b]) for r, g, b in pixels]
    inside = bytearray(w * h)
    for x0, y0, x1, y1 in regions:
        sx0, sy0 = min(w - 1, int(x0 * w)), min(h - 1, int(y0 * h))
        sx1, sy1 = max(sx0 + 1, min(w, math.ceil(x1 * w))), max(sy0 + 1, min(h, math.ceil(y1 * h)))
        row = b"\x01" * (sx1 - sx0)
        for y in range(sy0, sy1):
            inside[y * w + sx0:y * w + sx1] = row
    region_index = [i for i, flag in enumerate(inside) if flag]

    # 水珠、高光及其暗边：先压掉织纹，再找局部对比度异常或过亮的像素；成片的向外扩一圈，零星噪点只排除自身。
    window, grow, smooth = _odd(max(w, h) / 110), _odd(max(w, h) / 90), max(w, h) / 150
    l8 = Image.frombytes("L", (w, h), bytes(min(255, int(v * 2.55 + 0.5)) for v in l_values))
    base = l8.filter(ImageFilter.MedianFilter(MEDIAN_SIZE))
    contrast = ImageChops.subtract(base.filter(ImageFilter.MaxFilter(window)),
                                   base.filter(ImageFilter.MinFilter(window))).tobytes()
    threshold = max(MIN_CONTRAST, CONTRAST_FACTOR * percentile(sorted(contrast[i] for i in region_index), 50))
    highlight = percentile(sorted(l_values[i] for i in region_index), HIGHLIGHT_PERCENTILE)
    seed = bytearray(w * h)
    for i in region_index:
        if contrast[i] > threshold or l_values[i] > highlight:
            seed[i] = 255
    seed = Image.frombytes("L", (w, h), bytes(seed))
    grown = seed.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(grow))
    excluded = ImageChops.lighter(seed, grown).tobytes()
    valid = [i for i in region_index if not excluded[i]]
    ratio = len(valid) / len(region_index)
    if len(valid) < MIN_VALID_PIXELS or ratio < MIN_VALID_RATIO:
        raise ValidationError(
            f"too few valid fabric pixels ({len(valid)}, {ratio:.0%} of the region); reframe or use another image"
        )

    # 按去掉织纹后的宏观亮度排序：选出的是受光区域，区域内深浅纱线一起求均值。
    keep = bytearray(w * h)
    for i in valid:
        keep[i] = 255
    keep = Image.frombytes("L", (w, h), bytes(keep))
    total = ImageChops.multiply(l8, keep).filter(ImageFilter.GaussianBlur(smooth)).tobytes()
    weight = keep.filter(ImageFilter.GaussianBlur(smooth)).tobytes()
    l8 = l8.tobytes()
    macro = [0.0] * (w * h)
    for i in valid:
        macro[i] = total[i] / weight[i] if weight[i] else l8[i] / 255
    order = sorted(valid, key=macro.__getitem__)
    sizes = {"contrast_window": window, "grow_size": grow, "smooth_radius": round(smooth, 2)}
    return pixels, l_values, len(region_index), order, excluded, sizes


def analyze(image_path, regions, band=DEFAULT_BAND):
    path = Path(image_path)
    if not path.is_file():
        raise ValidationError("image does not exist")
    if not regions:
        raise ValidationError("at least one --region is required")
    for region in regions:
        _check_region(region)
    if not 0 <= band[0] < band[1] <= 100:
        raise ValidationError("band must satisfy 0 <= low < high <= 100")
    data = path.read_bytes()
    image, icc_state = load_srgb(data)
    width, height = image.size
    scale = min(1.0, MAX_EDGE / max(width, height))
    if scale < 1.0:
        image = image.resize((max(1, round(width * scale)), max(1, round(height * scale))), BOX)
    pixels, l_values, region_size, order, _, sizes = _sample(image, regions)
    valid_l = sorted(l_values[i] for i in order)

    def band_mean(low_q, high_q):
        start = int(len(order) * low_q / 100)
        chosen = order[start:max(start + 1, int(len(order) * high_q / 100))]
        return tuple(sum(LINEAR[pixels[i][c]] for i in chosen) / len(chosen) for c in range(3))

    lit = band_mean(*band)
    lit_lab = linear_to_lab(lit)
    sensitivity = delta_e2000(linear_to_lab(band_mean(*DARK_BAND)), lit_lab)
    return {
        "algorithm_version": ALGORITHM_VERSION,
        "parameters": {
            "band_percentiles": list(band),
            "dark_band_percentiles": list(DARK_BAND),
            "max_edge": MAX_EDGE,
            "highlight_percentile": HIGHLIGHT_PERCENTILE,
            "contrast_factor": CONTRAST_FACTOR,
            "min_contrast": MIN_CONTRAST,
            "median_size": MEDIAN_SIZE,
            **sizes,
        },
        "source": {
            "path": str(path.resolve()),
            "sha256": hashlib.sha256(data).hexdigest(),
            "icc": icc_state,
            "size": [width, height],
            "analysis_size": list(image.size),
        },
        "regions": [list(region) for region in regions],
        "valid_pixels": len(order),
        "valid_ratio": round(len(order) / region_size, 3),
        "lightness_percentiles": {
            "p10": round(percentile(valid_l, 10), 2),
            "p50": round(percentile(valid_l, 50), 2),
            "p90": round(percentile(valid_l, 90), 2),
        },
        "hex": hex_of(lit),
        "lab": _round(lit_lab),
        "lch": _round(lch(lit_lab)),
        "descriptor": describe(lit_lab),
        "lighting_sensitivity_de2000": round(sensitivity, 2),
        "strong_lighting": sensitivity > STRONG_LIGHTING_DE,
    }


def parse_region(value):
    try:
        region = tuple(float(part) for part in value.split(","))
        _check_region(region)
    except (ValueError, ValidationError) as exc:
        raise argparse.ArgumentTypeError(
            "region must be x0,y0,x1,y1 as fractions of width and height, 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1"
        ) from exc
    return region


def parse_band(value):
    try:
        low, high = (float(part) for part in value.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("band must be low,high percentiles") from exc
    if not 0 <= low < high <= 100:
        raise argparse.ArgumentTypeError("band must satisfy 0 <= low < high <= 100")
    return (low, high)


def write_record(path, record):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8"))
        os.replace(temp, path)
    except BaseException:
        if os.path.exists(temp):
            os.unlink(temp)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description="计算面料／色块图受光面的代表色 HEX 与颜色描述")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--image", type=Path, help="面料或色块图路径")
    source.add_argument("--hex", help="只为已给定的 #RRGGBB 生成颜色描述")
    parser.add_argument("--region", action="append", type=parse_region, default=[],
                        help="面料区域 x0,y0,x1,y1，按图片宽、高的比例（0–1），可重复")
    parser.add_argument("--band", type=parse_band, default=DEFAULT_BAND, help="受光面 L* 百分位区间，默认 60,85")
    parser.add_argument("--out", type=Path, help="把记录写入该 JSON 文件")
    args = parser.parse_args(argv)
    if args.hex and args.region:
        parser.error("--region only applies to --image")
    try:
        record = describe_hex(args.hex) if args.hex else analyze(args.image, args.region, args.band)
    except ValidationError as exc:
        parser.error(str(exc))
    if args.out:
        write_record(args.out, record)
    sys.stdout.buffer.write(json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8") + b"\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    main()
