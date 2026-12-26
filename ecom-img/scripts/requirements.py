"""Bounded XLSX reader: WPS DISPIMG and Excel floating pictures, no formula execution."""
import argparse
import base64
import hashlib
import posixpath
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from ecom_paths import cli, digest, inside, require, workspace, write

DISPIMG = re.compile(r'\bDISPIMG\s*\(\s*"([^"]+)"', re.I)
CHUNK = 120_000


def attr(node, key):
    if node is not None:
        return next((v for k, v in node.attrib.items() if k.rsplit("}", 1)[-1] == key), None)


def address(anchor):
    col = int(anchor.findtext("{*}col")) + 1
    row = int(anchor.findtext("{*}row")) + 1
    letters = ""
    while col:
        col, remainder = divmod(col - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters + str(row)


class Book:
    def __init__(self, archive):
        self.z = archive
        self.sheets = {}
        wb = "xl/workbook.xml"
        rels = self.rels(wb)
        for s in self.xml(wb).findall("./{*}sheets/{*}sheet"):
            if attr(s, "id") in rels:
                self.sheets[s.get("name")] = rels[attr(s, "id")]
        require(self.sheets, "无可读工作表")
        self.strings = ["".join(t.text or "" for t in item.iterfind(".//{*}t"))
                        for item in self.xml("xl/sharedStrings.xml", optional=True)]
        self.wps = {}
        wps = "xl/cellimages.xml"
        links = self.rels(wps)
        for row in self.xml(wps, optional=True):
            name = attr(row.find(".//{*}cNvPr"), "name")
            rid = attr(row.find(".//{*}blip"), "embed")
            if name and rid in links:
                self.wps[name] = links[rid]

    def xml(self, member, optional=False):
        if optional and member not in self.z.NameToInfo:
            return ET.Element("empty")
        require(self.z.getinfo(member).file_size <= 48 * 1024**2, "XML 过大，分表读取")
        raw = self.z.read(member)
        require(b"<!DOCTYPE" not in raw.upper(), "不支持带 DTD 的工作簿")
        return ET.fromstring(raw)

    def rels(self, member):
        folder, file = posixpath.split(member)
        out = {}
        for r in self.xml(posixpath.join(folder, "_rels", file + ".rels"), optional=True):
            if r.get("TargetMode") != "External":
                target = posixpath.normpath(posixpath.join(folder, r.get("Target"))).lstrip("/")
                if target.startswith("xl/"):
                    out[r.get("Id")] = target
        return out

    def sheet(self, name):
        require(name in self.sheets, "找不到指定工作表")
        member = self.sheets[name]
        root = self.xml(member)
        cells, pics, warnings, empty = {}, {}, [], 0

        def attach(ref, target):
            if not target or not target.startswith("xl/media/") or target not in self.z.NameToInfo:
                warnings.append(f"{ref} 嵌图无法定位，人工核对")
                return
            key = ref
            n = 1
            while key in pics:
                n += 1
                key = f"{ref}#{n}"
            pics[key] = target

        for cell in root.findall("./{*}sheetData/{*}row/{*}c"):
            ref = cell.get("r")
            kind = cell.get("t")
            val = cell.findtext("{*}v") or ""
            if kind == "s" and val:
                val = self.strings[int(val)]
            if kind == "inlineStr":
                val = "".join(t.text or "" for t in cell.findall(".//{*}t"))
            formula = cell.findtext("{*}f") or ""
            if (m := DISPIMG.search(formula or val)):
                attach(ref, self.wps.get(m.group(1)))
            elif val or formula:
                cells[ref] = val if not formula else f"={formula} [缓存: {val}]"
            if "vm" in cell.attrib and ref not in pics:
                warnings.append(f"{ref} 可能含新版 Excel 单元格图，请核查")
        sheet_links = self.rels(member)
        for drawing in root.findall("{*}drawing"):
            target = sheet_links.get(attr(drawing, "id"))
            if not target:
                warnings.append("绘图关系缺失")
                continue
            links = self.rels(target)
            for anchor in self.xml(target):
                start = anchor.find("{*}from")
                for pic in anchor.findall(".//{*}pic"):
                    if pic.find(".//{*}blip") is None:
                        empty += 1
                        continue
                    tag = address(start) if start is not None else "unanchored"
                    attach(tag, links.get(attr(pic.find(".//{*}blip"), "embed")))
        if empty:
            warnings.append(f"{empty} 个无图片数据的绘图占位，未作为参考图")
        if root.find("{*}legacyDrawing") is not None:
            warnings.append("含旧式 VML 对象，未映射，请检查是否涉及需求")
        merges = [m.get("ref") for m in root.findall("./{*}mergeCells/{*}mergeCell")]
        return cells, pics, merges, warnings

    def image(self, member):
        require(member.startswith("xl/media/") and self.z.getinfo(member).file_size <= 40 * 1024**2,
                "嵌图超限或路径异常")
        data = self.z.read(member)
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            return "png", data
        if data.startswith(b"\xff\xd8\xff"):
            return "jpeg", data
        if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            return "webp", data
        raise ValueError("嵌图格式需单独查看，未转码")


def page(cells, pics, merges, warnings, rows, offset, include_header=True):
    spans = []
    for span in rows.split(","):
        start, _, end = span.strip().partition(":")
        a, b = int(start), int(end or start)
        require(0 < a <= b and offset >= 0, "行范围如 6:15,21，offset 从 0 开始")
        spans.append((a, b))
    a = min(lo for lo, _ in spans)

    def intersects(first, last):
        return any(first <= hi and last >= lo for lo, hi in spans)

    def row(ref):
        m = re.search(r"\d+", ref.split("#")[0])
        return int(m[0]) if m else a

    # Content belongs to the top left cell. Queries for a lower row of a
    # merged block must still show its picture and heading with the real address.
    overlaps = [ref for ref in merges if intersects(row(ref), row(ref.split(":")[-1]))]
    owners = {ref.split(":")[0] for ref in overlaps}
    items = []
    for ref, val in cells.items():
        if intersects(row(ref), row(ref)) or ref in owners:
            items.extend((ref, i, val[i:i + 320]) for i in range(0, len(val), 320))
    for ref, member in pics.items():
        if intersects(row(ref), row(ref)) or ref.split("#")[0] in owners:
            items.append((ref, -1, member))
    for ref in overlaps:
        items.append((ref, -2, "merge"))
    items.sort(key=lambda item: (row(item[0]), item[0], item[1]))
    result, used = [], 0
    # Finish a short last row within the same text budget. A note to
    # the right of a picture should travel with that picture when possible.
    for item in items[offset:offset + 24]:
        if len(result) >= 20 and row(item[0]) != row(result[-1][0]):
            break
        used += len(item[2]) + 32
        if used > 2600 and result:
            break
        result.append(item)
    idx = offset + len(result)
    if result and idx < len(items) and row(result[-1][0]) == row(items[idx][0]):
        # Defer a partial row, except when it starts this page. Long
        # rows must always make progress, including within a single cell.
        cut_row = row(items[idx][0])
        if row(result[0][0]) != cut_row:
            while row(result[-1][0]) == cut_row:
                result.pop()
            idx = offset + len(result)
    out = {"entries": result, "next": idx if idx < len(items) else None,
           "image_count": len(pics), "warnings": warnings[:5], "warning_count": len(warnings)}
    if out["next"] is not None:
        out["continue"] = f"需求未读完，下一项 {items[idx][0]}，用 --offset {idx} 续读"
    if include_header and a > 1 and offset == 0:
        # Keep the sheet's product header visible when a brief is read out of order.
        hints = [(ref, val) for ref, val in cells.items()
                 if row(ref) <= min(5, a - 1) and ref not in owners and val.strip()
                 and not re.search(r"https?://", val, re.I)]
        if hints:
            out["header"] = [[k, v[:96]] for k, v in hints[:8]]
            out["header_truncated"] = len(hints) > 8 or any(len(v) > 96 for _, v in hints)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", type=Path)
    p.add_argument("--sheet", help="表名，缺省第一张表")
    p.add_argument("--rows", default="1:16", help="一行或多个范围，如 6:7,10,21")
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--no-header", action="store_true", help="只取指定行及相交的合并单元格")
    p.add_argument("--root", type=Path, default=Path.cwd())
    p.add_argument("--work", default="output")
    cmd = p.add_mutually_exclusive_group()
    cmd.add_argument("--sheets", action="store_true")
    cmd.add_argument("--image", help="只读，返回单张嵌图的一段 Base64，禁止输出到会话文本")
    cmd.add_argument("--extract", nargs="+", help="生成模式，提取指定单元格到当前工作区")
    a = p.parse_args()
    root = a.root.resolve()
    rel = a.file.relative_to(root) if a.file.is_absolute() else a.file
    require(a.offset >= 0, "offset 无效")
    require(rel.suffix.lower() == ".xlsx" and not rel.name.startswith("~$") and
            rel.parts[0] != "2560px拍摄图" and not any(
                t in s for t in ("原图", "禁止读取", ".ecom") for s in rel.parts),
            "请指定项目内的需求表 XLSX")
    path = inside(root, rel.as_posix())
    try:
        with ZipFile(path) as z:
            book = Book(z)
            if a.sheets:
                return {"count": len(book.sheets), "names": list(book.sheets)[a.offset:a.offset+20]}
            sheet = a.sheet or next(iter(book.sheets))
            data = book.sheet(sheet)
            pics = data[1]
            if a.image:
                fmt, raw = book.image(pics[a.image])
                require(0 <= a.offset * CHUNK < len(raw), "分段索引无效")
                chunk = raw[a.offset*CHUNK:(a.offset+1)*CHUNK]
                return {"media": fmt, "more": (a.offset + 1) * CHUNK < len(raw),
                        "data": base64.b64encode(chunk).decode("ascii")}
            if a.extract:
                require(len(a.extract) <= 8, "一次最多提取 8 张")
                work = workspace(root, a.work)
                prefix = digest(path)[:12] + "-" + hashlib.sha256(sheet.encode()).hexdigest()[:8]
                out = {}
                for ref in a.extract:
                    fmt, raw = book.image(pics[ref])
                    target = inside(work, f".ecom/refs/{prefix}/{ref}.{fmt}")
                    write(target, raw, replace=False)
                    out[ref] = str(target)
                return out
            return {"sheet": sheet, **page(*data, a.rows, a.offset, not a.no_header)}
    except (BadZipFile, ET.ParseError) as exc:
        raise ValueError("需求表损坏或不兼容") from exc


if __name__ == "__main__":
    cli(main)
