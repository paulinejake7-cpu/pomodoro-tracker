"""Тесты тем. Запуск: python -m unittest -v test_themes"""
import json
import tempfile
import unittest
from pathlib import Path

import pomodoro_themes as th

MIN = {"bg": "#272822", "card": "#3e3d32", "text": "#f8f8f2", "accent": "#f92672"}


class ThemeTests(unittest.TestCase):
    def test_parse_color(self):
        self.assertEqual(th.parse_color("#ABC"), "#aabbcc")
        self.assertEqual(th.parse_color(" #A1B2C3 "), "#a1b2c3")
        for bad in ("red", "#12", "#12345g", "", None, 5):
            with self.assertRaises(th.ThemeError):
                th.parse_color(bad)

    def test_blend_and_contrast(self):
        self.assertEqual(th.blend("#000000", "#ffffff", 0.5), "#808080")
        self.assertEqual(th.blend("#102030", "#ffffff", 0), "#102030")
        self.assertAlmostEqual(th.contrast("#000000", "#ffffff"), 21.0, places=1)
        self.assertAlmostEqual(th.contrast("#777777", "#777777"), 1.0)

    def test_resolve_minimal(self):
        c = th.resolve(MIN)
        self.assertEqual(set(c), set(th.ALL_KEYS))
        self.assertEqual(c["field"], c["card"])
        self.assertEqual(c["on_accent"], "#000000")  # на ярко-розовом читается чёрный
        self.assertTrue(all(v.startswith("#") and len(v) == 7 for v in c.values()))

    def test_resolve_keeps_explicit(self):
        c = th.resolve({**MIN, "muted": "#abcdef", "on_accent": "#fff"})
        self.assertEqual(c["muted"], "#abcdef")
        self.assertEqual(c["on_accent"], "#ffffff")

    def test_resolve_errors(self):
        with self.assertRaisesRegex(th.ThemeError, "обязательные"):
            th.resolve({"bg": "#000000"})
        with self.assertRaisesRegex(th.ThemeError, "неизвестные"):
            th.resolve({**MIN, "acent": "#ffffff"})
        with self.assertRaisesRegex(th.ThemeError, "text"):
            th.resolve({**MIN, "text": "white"})
        with self.assertRaises(th.ThemeError):
            th.resolve(None)

    def test_load_and_override(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            (Path(a) / "monokai.json").write_text(json.dumps({"name": "Monokai", "colors": MIN}), "utf-8")
            (Path(a) / "broken.json").write_text("{not json", "utf-8")
            (Path(a) / "empty.json").write_text("[]", "utf-8")
            (Path(a) / "bad.json").write_text(json.dumps({"colors": {**MIN, "bg": "x"}}), "utf-8")
            (Path(b) / "monokai.json").write_text(
                json.dumps({"name": "Monokai v2", "colors": MIN}), "utf-8-sig")  # с BOM
            themes, errors = th.load_themes([Path(a), Path(b), Path(a) / "нет-такой-папки"])
        self.assertEqual(themes["monokai"]["name"], "Monokai v2")  # вторая папка важнее
        self.assertEqual(sorted(e.split(":")[0] for e in errors), ["bad.json", "broken.json", "empty.json"])
        self.assertIn("light", themes)
        self.assertEqual(th.ordered(themes), [("light", "Светлая"), ("monokai", "Monokai v2")])

    def test_light_always_present(self):
        themes, errors = th.load_themes([])
        self.assertEqual((list(themes), errors), (["light"], []))
        self.assertEqual(set(th.LIGHT), set(th.ALL_KEYS))

    def test_shipped_themes_are_readable(self):
        themes, errors = th.load_themes([th.bundled_dir()])
        self.assertEqual(errors, [])
        self.assertIn("dark", themes)
        for t in themes.values():
            c = t["colors"]
            name = t["name"]
            self.assertGreaterEqual(th.contrast(c["text"], c["bg"]), 4.5, f"{name}: текст на фоне")
            self.assertGreaterEqual(th.contrast(c["text"], c["card"]), 4.5, f"{name}: текст на карточке")
            self.assertGreaterEqual(th.contrast(c["muted"], c["card"]), 3.0, f"{name}: второстепенный текст")
            self.assertGreaterEqual(th.contrast(c["on_accent"], c["accent"]), 3.0, f"{name}: текст на акценте")
            self.assertGreaterEqual(th.contrast(c["text"], c["sel_bg"]), 4.5, f"{name}: выделенная строка")


if __name__ == "__main__":
    unittest.main()
