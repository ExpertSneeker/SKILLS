"""Bounded OOXML, path containment, archived manifests and request coverage."""
import base64
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

from ecom import main as coordinator
from ecom_packets import coverage, validate_plan
from ecom_paths import CACHE, MANIFEST, PHOTOS, digest, encoded, inside, read_json, write
import materials
from requirements import main, page


def fixture_png():
    stream = io.BytesIO()
    Image.new("RGB", (6, 4)).save(stream, format="PNG")
    return stream.getvalue()


class InputTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "需求表.xlsx"
        self.raw = fixture_png()

    def build(self):
        with ZipFile(self.source, "w") as z:
            z.writestr("xl/workbook.xml",
                       '<w xmlns:r="http://test"><sheets><sheet name="需求" r:id="A"/></sheets></w>')
            z.writestr("xl/_rels/workbook.xml.rels",
                       '<R><R Id="A" Target="/xl/worksheets/sheet1.xml"/></R>')
            z.writestr("xl/sharedStrings.xml", '<sst><si><t>甲</t><t>乙</t></si></sst>')
            z.writestr("xl/worksheets/sheet1.xml", '''<sheet xmlns:r="http://test"><sheetData>
            <row r="4"><c r="D4" t="s"><v>0</v></c><c r="E4" t="inlineStr"><is>
            <t>44×19×4in，112×48×10cm</t></is></c></row>
            <row r="6"><c r="B6"><f>_xlfn.DISPIMG("aa",1)</f><v>#VALUE!</v></c>
            <c r="C6"><f>DISPIMG("gone",1)</f></c></row>
            <row r="7"><c r="E7"><v>如左图</v></c><c r="F7"><f>SUM(A1:A6)</f><v>7</v></c></row>
            </sheetData><mergeCells><mergeCell ref="B6:B11"/></mergeCells>
            <drawing r:id="dr"/><legacyDrawing r:id="vml"/></sheet>''')
            z.writestr("xl/cellimages.xml",
                       '<images xmlns:r="urn:r"><img><cNvPr name="aa"/><blip r:embed="p"/></img></images>')
            z.writestr("xl/_rels/cellimages.xml.rels",
                       '<R><R Id="p" Target="media/a.png"/></R>')
            z.writestr("xl/worksheets/_rels/sheet1.xml.rels",
                       '<R><R Id="dr" Target="../drawings/img.xml"/></R>')
            z.writestr("xl/drawings/img.xml", '''<d xmlns:r="urn:r"><twoCellAnchor>
                <from><col>1</col><row>5</row></from><pic><blip r:embed="normal"/></pic>
                <pic/><pic><blip r:embed="external"/></pic></twoCellAnchor></d>''')
            z.writestr("xl/drawings/_rels/img.xml.rels", '''<R>
                <R Id="normal" Target="../media/b.png"/>
                <R Id="external" TargetMode="External" Target="https://invalid.invalid/p.jpg"/></R>''')
            for name in ("a", "b"):
                z.writestr("xl/media/" + name + ".png", self.raw)

    def cli(self, *args):
        with patch.object(sys, "argv", ["requirements", "--root", str(self.root), self.source.name, *args]):
            return main()

    def test_wps_floating_overlap_and_header(self):
        self.build()
        data = self.cli("--rows", "7:7")
        self.assertEqual(data["image_count"], 2)
        self.assertIn(("B6", -1, "xl/media/a.png"), data["entries"])
        self.assertIn(("B6#2", -1, "xl/media/b.png"), data["entries"])
        self.assertIn(("B6:B11", -2, "merge"), data["entries"])
        self.assertIn(["D4", "甲乙"], data["header"])
        self.assertIn(["E4", "44×19×4in，112×48×10cm"], data["header"])
        self.assertNotIn("header", self.cli("--rows", "7:7", "--no-header"))
        self.assertEqual(data["warning_count"], 4)
        self.assertNotIn("https", encoded(data))
        self.assertFalse((self.root / "output").exists())
        self.assertIn("=SUM", encoded(data))

    def test_extract_preserves_bytes_and_scope(self):
        self.build()
        self.assertEqual(self.cli("--sheets")["names"], ["需求"])
        decoded = base64.b64decode(self.cli("--image", "B6")["data"])
        self.assertEqual(decoded, self.raw)
        self.assertFalse((self.root / "output").exists())
        paths = self.cli("--work", "output02", "--extract", "B6", "B6#2")
        for val in paths.values():
            self.assertTrue(Path(val).is_relative_to(self.root / "output02/.ecom/refs"))
            self.assertEqual(Path(val).read_bytes(), self.raw)
        self.assertEqual(self.cli("--work", "output02", "--extract", "B6", "B6#2"), paths)
        out = Path(paths["B6"])
        out.write_bytes(b"other content")
        with self.assertRaises(ValueError):
            self.cli("--work", "output02", "--extract", "B6")
        self.assertEqual(out.read_bytes(), b"other content")

    def test_paging_long_cells(self):
        source = "多图证据" * 2200
        parts, idx = [], 0
        while idx is not None:
            r = page({"D21": source}, {}, [], [], "21:21", idx)
            self.assertLess(len(encoded(r)), 3000)
            parts.extend(x[2] for x in r["entries"])
            idx = r["next"]
        self.assertEqual("".join(parts), source)

    def test_picture_and_rightmost_note_stay_together(self):
        cells = {f"A{i}": "text" for i in range(1, 20)}
        cells["Z20"] = "extra brief"
        first = page(cells, {"B20": "photo"}, [], [], "1:20", 0)
        self.assertIsNone(first["next"])
        self.assertEqual([it[0] for it in first["entries"][-2:]], ["B20", "Z20"])
        cells["Z20"] = "x" * 2000
        first = page(cells, {"B20": "photo"}, [], [], "1:20", 0)
        self.assertEqual(first["next"], 19)
        self.assertIn("--offset 19", first["continue"])
        self.assertEqual(len(first["entries"]), 19)
        second = page(cells, {"B20": "photo"}, [], [], "1:20", first["next"])
        self.assertEqual(second["entries"][0], ("B20", -1, "photo"))
        self.assertEqual("".join(i[2] for i in second["entries"][1:]), cells["Z20"])
        self.assertIsNone(second["next"])

    def test_non_adjacent_rows(self):
        out = page({"D9": "场景", "D10": "两张", "D13": "其他", "E21": "尺寸"},
                   {"B6": "image"}, ["B6:B10"], [], "9:10,21", 0)
        refs = {item[0] for item in out["entries"]}
        self.assertEqual(refs, {"D9", "D10", "E21", "B6", "B6:B10"})

    def test_reject_unsafe_xml_and_missing_images(self):
        self.build()
        with self.assertRaises(KeyError):
            self.cli("--image", "C6")
        with ZipFile(self.source, "w") as z:
            z.writestr("xl/workbook.xml", '<!DOCTYPE x [<!ENTITY e "test">]><w/>')
        with self.assertRaises(ValueError):
            self.cli("--sheets")

    def test_moved_targets_only_when_hash_bound(self):
        rel = "原图/" + "A" * 170 + ".png"
        path = self.root / PHOTOS / rel
        write(path, self.raw)
        sha = digest(path)
        old = "D:\\old\\product\\" + PHOTOS + "\\" + rel.replace("/", "\\")
        def install(name, hash_value):
            write(self.root / PHOTOS / MANIFEST,
                  {"files": [{"target_path": name, "target_sha256": hash_value}]})
        install(old, sha)
        files, _, missed = materials.inventory(self.root, [])
        self.assertEqual(files, {rel: sha})
        self.assertEqual(missed[0]["path"], str(path))
        install(old, "0" * 64)
        self.assertEqual(len(materials.scan(self.root, [])[3]), 1)
        with self.assertRaises(ValueError):
            materials.inventory(self.root, [])
        for bad, h in ((old, None), ("C:/foo/image.png", sha), ("../foo.jpg", sha),
                       (r"D:\old\2560px拍摄图\..\other.jpg", sha), ("C:/old/原图/a.png", sha)):
            install(bad, h)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                materials.registry(self.root)

    def test_links_and_duplicate_cache_entries(self):
        photo = self.root / PHOTOS / "01.png"
        write(photo, self.raw)
        files = {"01.png": digest(photo)}
        row = dict(sha256=digest(photo), target_path=photo.name, **{f:"ok" for f in materials.FIELDS})
        write(photo.parent / CACHE, {"files":[row, row]})
        self.assertFalse(materials.cache(self.root, files))
        link = photo.parent / "linked.png"
        try:
            link.symlink_to(photo)
        except OSError:
            # Windows sessions without symlink privilege still exercise the resolver.
            with patch.object(Path, "is_symlink", return_value=True), self.assertRaises(ValueError):
                inside(self.root, PHOTOS + "/linked.png")
        else:
            with self.assertRaises(ValueError):
                inside(self.root, PHOTOS + "/linked.png")

    def test_find_tolerates_optional_photo_flags(self):
        rows = []
        for n, flag in enumerate((False, True, None)):
            path = self.root / PHOTOS / f"Part{n}.png"
            write(path, self.raw)
            row = dict(target_path=path.name, sha256=digest(path),
                       **{k: "handle" for k in materials.FIELDS})
            if flag is not None:
                row["sample_only"] = flag
            rows.append(row)
        write(path.parent / MANIFEST, {"files": [
            dict(target_path=r["target_path"], target_sha256=r["sha256"]) for r in rows]})
        write(path.parent / CACHE, {"files": rows})
        self.assertEqual(materials.find(self.root, None, "HANDLE", 0)["results"], rows)
        self.assertEqual(materials.find(self.root, None, "part1", 0)["results"], rows[1:2])
        self.assertEqual(materials.find(self.root, None, "true", 0)["candidates"], 0)

    def test_group_size_order_and_isolation(self):
        rows = []
        for n in range(19):
            rel = f"型号{n % 2}/{n:03}.png"
            dest = self.root / PHOTOS / rel
            write(dest, self.raw)
            rows.append(dict(target_path=rel, target_sha256=digest(dest)))
        write(self.root / PHOTOS / MANIFEST, {"files": rows})
        _, _, missed = materials.inventory(self.root, None)
        work = self.root / "output"
        group = materials.prepare(work, missed)
        self.assertEqual(group["groups"], 4)
        d = Path(group["directory"])
        self.assertEqual([len(read_json(p)) for p in sorted(d.glob("*.json"))], [6, 6, 6, 1])
        first = read_json(d / "0001.json")
        records = [dict(r, **{f:"可见" for f in materials.FIELDS}) for r in first]
        with self.assertRaises(ValueError):
            materials.merge(self.root, work, group["inspect"], 1, records[::-1])
        self.assertFalse((self.root / PHOTOS / CACHE).exists())
        with self.assertRaises(ValueError):
            materials.merge(self.root, work, group["inspect"], 1, records[:2])
        materials.merge(self.root, work, group["inspect"], 1, records)
        self.assertEqual(len(materials.inventory(self.root, None)[1]), 6)
        self.assertNotIn(str(self.root), encoded(read_json(self.root / PHOTOS / CACHE)))

    def test_request_coverage_is_read_only(self):
        p = {"requested": ["D10/1", "D10/2", "D21"],
             "figures":[{"id":"01","covers":["D10/1"]}, {"id":"02","covers":["D10/2"]}]}
        path = self.root / "coverage.json"
        write(path, p)
        report = coordinator(["--root", str(self.root), "coverage", str(path)])
        self.assertEqual(report["missing"], ["D21"])
        self.assertFalse((self.root / "output").exists())
        p["figures"].append({"id":"03", "covers":["D21"]})
        self.assertTrue(coverage(p)["ok"])
        from_file = read_json(Path(__file__).resolve().parents[1] / "references/example-plan.json")
        from_file["requested"].append("D21")
        with self.assertRaises(ValueError):
            validate_plan(from_file)

    def test_staged_results_are_atomic_rechecked_and_private(self):
        work = self.root / "output"
        rows = []
        for n in range(19):
            path = self.root / PHOTOS / f"{n:03}.png"
            write(path, self.raw)
            rows.append(dict(target_path=path.name, target_sha256=digest(path)))
        write(self.root / PHOTOS / MANIFEST, {"files": rows})
        _, _, missed = materials.inventory(self.root, None)
        group = materials.prepare(work, missed)
        batch = group["inspect"]
        for i in (3, 2, 1):
            request = read_json(materials.group_file(work, batch, i))
            written = materials.stage(self.root, work, batch, i, [
                dict(r, **{f: "可见" for f in materials.FIELDS}) for r in request])
            self.assertEqual(written, {"batch":batch, "group":i, "staged":6})
            self.assertNotIn(str(self.root), encoded(read_json(
                materials.group_file(work, batch, i, answer=True))))
        self.assertFalse((self.root / PHOTOS / CACHE).exists())
        with self.assertRaises(ValueError):
            materials.merge(self.root, work, batch, 1, last=4)
        write(self.root / PHOTOS / "017.png", b"modified")
        with self.assertRaises(ValueError):
            materials.merge(self.root, work, batch, 1, last=3)
        self.assertFalse((self.root / PHOTOS / CACHE).exists())
        write(self.root / PHOTOS / "017.png", self.raw)
        result = materials.merge(self.root, work, batch, 1, last=3)
        self.assertEqual(result, {"merged":18, "cache_rows":18})
        with patch.object(materials, "digest", wraps=digest) as hasher:
            data = materials.find(self.root, ["."], "可见", 0)
            self.assertEqual((len(data["results"]), hasher.call_count), (4, 4))
        write(self.root / PHOTOS / "000.png", b"modified")
        self.assertEqual(materials.find(self.root, [], "可见", 0)["invalid"], ["000.png"])
