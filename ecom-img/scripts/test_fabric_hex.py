import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageCms, ImageDraw


MODULE = Path(__file__).with_name("fabric_hex.py")


def load_module():
    spec = importlib.util.spec_from_file_location("fabric_hex", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fabric_hex = load_module()
WHOLE = (0.0, 0.0, 1.0, 1.0)


def rgb(hex_value):
    return tuple(int(hex_value[i:i + 2], 16) for i in (1, 3, 5))


def lab(hex_value):
    return fabric_hex.linear_to_lab(fabric_hex.parse_hex(hex_value))


def delta_e(hex1, hex2):
    return fabric_hex.delta_e2000(lab(hex1), lab(hex2))


def shade(hex_value, factor):
    """同一面料在较弱光照下的颜色：线性光整体按比例变暗。"""
    return tuple(fabric_hex._to_srgb8(v * factor) for v in fabric_hex.parse_hex(hex_value))


class AnalyzeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def save(self, image, name="fabric.png", **params):
        path = self.root / name
        image.save(path, **params)
        return path

    def test_uniform_color_is_exact(self):
        path = self.save(Image.new("RGB", (400, 300), rgb("#C6682C")))
        record = fabric_hex.analyze(path, [WHOLE])
        self.assertEqual(record["hex"], "#C6682C")
        self.assertEqual(record["descriptor"], "中等明度、高饱和的橙色")
        self.assertEqual(record["valid_ratio"], 1.0)
        self.assertEqual(record["lighting_sensitivity_de2000"], 0.0)
        self.assertFalse(record["strong_lighting"])
        self.assertEqual(record["source"]["icc"], "assumed_srgb")
        self.assertEqual(record["algorithm_version"], fabric_hex.ALGORITHM_VERSION)

    def test_droplets_and_highlights_are_excluded(self):
        image = Image.new("RGB", (800, 600), rgb("#3A5BA0"))
        draw = ImageDraw.Draw(image)
        for cx in range(60, 800, 120):
            for cy in range(60, 600, 120):
                draw.ellipse((cx - 10, cy - 10, cx + 10, cy + 10), fill=rgb("#1C2C55"))
                draw.ellipse((cx - 8, cy - 8, cx + 8, cy + 8), fill=rgb("#6F8FD0"))
                draw.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), fill=rgb("#FFFFFF"))
        record = fabric_hex.analyze(self.save(image), [WHOLE])
        self.assertLess(delta_e(record["hex"], "#3A5BA0"), 0.5)
        self.assertGreater(record["valid_ratio"], 0.8)

    def test_lit_side_of_folds_is_used(self):
        lit = "#C6682C"
        image = Image.new("RGB", (600, 400), rgb(lit))
        ImageDraw.Draw(image).rectangle((0, 0, 299, 399), fill=shade(lit, 0.3))
        record = fabric_hex.analyze(self.save(image), [WHOLE])
        self.assertEqual(record["hex"], lit)
        self.assertGreater(record["lighting_sensitivity_de2000"], fabric_hex.STRONG_LIGHTING_DE)
        self.assertTrue(record["strong_lighting"])

    def test_band_parameter_moves_the_sample(self):
        lit = "#C6682C"
        image = Image.new("RGB", (600, 400), rgb(lit))
        ImageDraw.Draw(image).rectangle((0, 0, 299, 399), fill=shade(lit, 0.3))
        record = fabric_hex.analyze(self.save(image), [WHOLE], band=(10.0, 30.0))
        self.assertEqual(record["hex"], "#%02X%02X%02X" % shade(lit, 0.3))
        self.assertEqual(record["parameters"]["band_percentiles"], [10.0, 30.0])

    def test_pixels_outside_regions_are_ignored(self):
        image = Image.new("RGB", (500, 400), rgb("#F4F4F2"))
        ImageDraw.Draw(image).rectangle((0, 0, 299, 399), fill=rgb("#1F2A44"))
        path = self.save(image)
        record = fabric_hex.analyze(path, [(0.0, 0.0, 0.55, 1.0)])
        self.assertEqual(record["hex"], "#1F2A44")
        self.assertEqual(record["descriptor"], "很深、低饱和的蓝色")
        self.assertGreater(delta_e(fabric_hex.analyze(path, [WHOLE])["hex"], "#1F2A44"), 20)

    def test_several_regions_are_combined(self):
        image = Image.new("RGB", (600, 400), rgb("#F4F4F2"))
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 199, 399), fill=rgb("#722F37"))
        draw.rectangle((400, 0, 599, 399), fill=rgb("#722F37"))
        record = fabric_hex.analyze(self.save(image), [(0.0, 0.0, 0.3, 1.0), (0.7, 0.0, 1.0, 1.0)])
        self.assertEqual(record["hex"], "#722F37")
        self.assertEqual(record["regions"], [[0.0, 0.0, 0.3, 1.0], [0.7, 0.0, 1.0, 1.0]])

    def test_large_image_is_downscaled(self):
        record = fabric_hex.analyze(self.save(Image.new("RGB", (2400, 1600), rgb("#9CAF88"))), [WHOLE])
        self.assertEqual(record["hex"], "#9CAF88")
        self.assertEqual(record["source"]["size"], [2400, 1600])
        self.assertEqual(max(record["source"]["analysis_size"]), fabric_hex.MAX_EDGE)

    def test_embedded_icc_profile_is_converted(self):
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        path = self.save(Image.new("RGB", (400, 300), rgb("#8B4513")), icc_profile=icc)
        record = fabric_hex.analyze(path, [WHOLE])
        self.assertEqual(record["source"]["icc"], "converted_to_srgb")
        self.assertLess(delta_e(record["hex"], "#8B4513"), 1)

    def test_too_few_valid_pixels_is_an_error(self):
        path = self.save(Image.new("RGB", (400, 300), rgb("#808080")))
        with self.assertRaisesRegex(fabric_hex.ValidationError, "too few valid fabric pixels"):
            fabric_hex.analyze(path, [(0.0, 0.0, 0.05, 0.05)])

    def test_invalid_inputs_are_rejected(self):
        path = self.save(Image.new("RGB", (400, 300), rgb("#808080")))
        with self.assertRaises(fabric_hex.ValidationError):
            fabric_hex.analyze(path, [])
        with self.assertRaises(fabric_hex.ValidationError):
            fabric_hex.analyze(path, [(0.5, 0.0, 0.2, 1.0)])
        with self.assertRaises(fabric_hex.ValidationError):
            fabric_hex.analyze(self.root / "missing.png", [WHOLE])


class ColorTests(unittest.TestCase):
    def test_delta_e2000_matches_reference_pairs(self):
        # Sharma, Wu & Dalal (2005) 公布的 CIEDE2000 测试数据
        pairs = [
            ((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485), 2.0425),
            ((50.0, 0.0, 0.0), (50.0, -1.0, 2.0), 2.3669),
            ((50.0, 2.5, 0.0), (73.0, 25.0, -18.0), 27.1492),
            ((60.2574, -34.0099, 36.2677), (60.4626, -34.1751, 39.4387), 1.2644),
        ]
        for lab1, lab2, expected in pairs:
            self.assertAlmostEqual(fabric_hex.delta_e2000(lab1, lab2), expected, places=4)

    def test_descriptors(self):
        expected = {
            "#2E2E30": "近黑色",
            "#F2EDE4": "近白色，略偏暖",
            "#B8AFA4": "浅灰色，偏暖",
            "#DCD3C2": "浅、低饱和的米色",
            "#8B4513": "深、高饱和的棕色",
            "#D2B48C": "浅、中等饱和的棕色",
            "#722F37": "深、中等饱和的红色",
            "#FFC0CB": "浅、中等饱和的粉色",
            "#E1AD01": "中等明度、高饱和的黄色",
            "#808000": "中等明度、高饱和的橄榄绿色",
            "#9CAF88": "浅、中等饱和的绿色",
            "#008080": "中等明度、中等饱和的蓝绿色",
            "#8FA3B5": "浅、低饱和的蓝色",
            "#800080": "深、高饱和的紫色",
        }
        for hex_value, descriptor in expected.items():
            with self.subTest(hex_value=hex_value):
                self.assertEqual(fabric_hex.describe_hex(hex_value)["descriptor"], descriptor)


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(MODULE), *args], capture_output=True, text=True, encoding="utf-8")

    def test_record_is_written_and_repeatable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = Image.new("RGB", (500, 400), rgb("#F4F4F2"))
            ImageDraw.Draw(image).rectangle((0, 0, 299, 399), fill=rgb("#C6682C"))
            image.save(root / "fabric.jpg", quality=95)
            records = []
            for name in ("a.json", "b.json"):
                result = self.run_cli("--image", str(root / "fabric.jpg"), "--region", "0,0,0.55,1",
                                      "--out", str(root / "out" / name))
                self.assertEqual(result.returncode, 0, result.stderr)
                record = json.loads((root / "out" / name).read_text(encoding="utf-8"))
                self.assertEqual(json.loads(result.stdout), record)
                records.append(record)
            self.assertEqual(records[0], records[1])
            self.assertLess(delta_e(records[0]["hex"], "#C6682C"), 1.5)
            self.assertEqual(records[0]["regions"], [[0.0, 0.0, 0.55, 1.0]])

    def test_hex_mode(self):
        result = self.run_cli("--hex", "c6682c")
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads(result.stdout)
        self.assertEqual(record["hex"], "#C6682C")
        self.assertEqual(record["descriptor"], "中等明度、高饱和的橙色")

    def test_bad_arguments_exit_with_usage_error(self):
        for args in (("--hex", "#12345"), ("--image", "x.png", "--region", "0,0,2,1"),
                     ("--image", "x.png"), ("--hex", "#123456", "--region", "0,0,1,1")):
            with self.subTest(args=args):
                self.assertEqual(self.run_cli(*args).returncode, 2)


if __name__ == "__main__":
    unittest.main()
