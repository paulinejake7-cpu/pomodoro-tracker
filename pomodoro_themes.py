"""
pomodoro_themes.py — темы оформления. Без зависимостей от tkinter.

Тема — это один JSON-файл в папке `themes` (рядом с программой или в папке данных
%APPDATA%\\PomodoroTracker\\themes). Имя файла без расширения — идентификатор темы.

    {
      "name": "Monokai",
      "colors": {
        "bg": "#272822", "card": "#3e3d32", "text": "#f8f8f2", "accent": "#f92672"
      }
    }

Обязательны только четыре цвета: bg (фон окна), card (фон карточек и полей),
text (основной текст) и accent (главный акцент). Остальные выводятся из них
автоматически, но любой можно задать вручную:

    bg2          вкладки, заголовки таблиц, наведение
    border       рамки
    muted        второстепенный текст
    accent_dark  акцент при наведении
    green, blue  перерывы, «хорошие» значения, прогресс недели
    over         превышение бюджета, ошибки
    track        незаполненная часть полос и колец
    grid         линии сетки диаграммы
    on_accent    цвет текста на кнопках с акцентом
    sel_bg       фон выделенной строки таблицы
    field        фон полей ввода и таблиц (по умолчанию = card)
    disabled_fg  текст недоступных кнопок
    disabled_bg  фон недоступной главной кнопки
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REQUIRED = ("bg", "card", "text", "accent")
OPTIONAL = ("bg2", "border", "muted", "accent_dark", "green", "blue", "over", "track", "grid",
            "on_accent", "sel_bg", "field", "disabled_fg", "disabled_bg")
ALL_KEYS = REQUIRED + OPTIONAL

# Встроенная светлая тема: работает, даже если папки themes нет совсем.
LIGHT = {
    "bg": "#f6f1ec", "bg2": "#e9e1d9", "card": "#ffffff", "border": "#e2d9d0",
    "text": "#2b2623", "muted": "#7b716a", "accent": "#e5533d", "accent_dark": "#c4402c",
    "green": "#3aa675", "blue": "#3b82c4", "track": "#eadfd6", "grid": "#eee6de",
    "over": "#c0392b", "on_accent": "#ffffff", "sel_bg": "#f6d5cd", "field": "#ffffff",
    "disabled_fg": "#b5aaa2", "disabled_bg": "#d9c9c4",
}
LIGHT_ID = "light"

_HEX = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


class ThemeError(ValueError):
    pass


# ------------------------------------------------------------------ цвета

def parse_color(value) -> str:
    """'#abc' или '#aabbcc' → '#aabbcc'."""
    if not isinstance(value, str) or not _HEX.match(value.strip()):
        raise ThemeError(f"{value!r} — не цвет (нужен формат #rrggbb)")
    v = value.strip().lower()
    if len(v) == 4:
        v = "#" + "".join(ch * 2 for ch in v[1:])
    return v


def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def blend(a: str, b: str, t: float) -> str:
    """Смесь двух цветов: t=0 → a, t=1 → b."""
    ra, rb = _rgb(a), _rgb(b)
    mixed = (round(x * (1 - t) + y * t) for x, y in zip(ra, rb))
    return "#%02x%02x%02x" % tuple(mixed)


def luminance(color: str) -> float:
    def lin(c: int) -> float:
        c1 = c / 255
        return c1 / 12.92 if c1 <= 0.03928 else ((c1 + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in _rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    """Контраст по WCAG: от 1 (нет) до 21 (чёрное на белом)."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# ------------------------------------------------------------------ темы

def resolve(colors) -> dict:
    """Проверяет цвета темы и достраивает недостающие. Возвращает полный набор."""
    if not isinstance(colors, dict):
        raise ThemeError('нет раздела "colors"')
    unknown = sorted(set(colors) - set(ALL_KEYS))
    if unknown:
        raise ThemeError("неизвестные ключи: " + ", ".join(unknown))
    c = {}
    for key, value in colors.items():
        try:
            c[key] = parse_color(value)
        except ThemeError as e:
            raise ThemeError(f"{key}: {e}")
    missing = [k for k in REQUIRED if k not in c]
    if missing:
        raise ThemeError("не заданы обязательные цвета: " + ", ".join(missing))
    bg, card, text, accent = c["bg"], c["card"], c["text"], c["accent"]
    c.setdefault("bg2", blend(bg, text, 0.07))
    c.setdefault("border", blend(bg, text, 0.15))
    c.setdefault("muted", blend(text, bg, 0.45))
    c.setdefault("accent_dark", blend(accent, "#000000", 0.2))
    c.setdefault("green", "#3aa675")
    c.setdefault("blue", "#3b82c4")
    c.setdefault("over", "#c0392b")
    c.setdefault("track", blend(card, text, 0.12))
    c.setdefault("grid", blend(card, text, 0.07))
    c.setdefault("field", card)
    c.setdefault("on_accent", "#ffffff" if contrast(accent, "#ffffff") >= contrast(accent, "#000000")
                 else "#000000")
    c.setdefault("sel_bg", blend(card, accent, 0.3))
    c.setdefault("disabled_fg", blend(c["muted"], card, 0.5))
    c.setdefault("disabled_bg", blend(bg, accent, 0.35))
    return c


def bundled_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)  # внутри .exe от PyInstaller
    return Path(base) / "themes" if base else Path(__file__).resolve().parent / "themes"


def theme_dirs(user_data_dir: Path) -> list[Path]:
    """Порядок важен: тема из следующей папки заменяет одноимённую из предыдущей."""
    return [bundled_dir(), Path(user_data_dir) / "themes"]


def load_themes(dirs) -> tuple[dict, list[str]]:
    """Возвращает ({id: {id, name, colors, source}}, список ошибок по файлам)."""
    themes = {LIGHT_ID: {"id": LIGHT_ID, "name": "Светлая", "colors": dict(LIGHT), "source": "встроенная"}}
    errors: list[str] = []
    for folder in dirs:
        folder = Path(folder)
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                if not isinstance(data, dict):
                    raise ThemeError("файл должен содержать JSON-объект")
                name = str(data.get("name") or path.stem).strip()[:40] or path.stem
                colors = resolve(data.get("colors"))
            except (OSError, ValueError) as e:  # ThemeError и ошибки JSON — тоже ValueError
                errors.append(f"{path.name}: {e}")
                continue
            themes[path.stem.lower()] = {"id": path.stem.lower(), "name": name,
                                         "colors": colors, "source": str(path)}
    return themes, errors


def ordered(themes: dict) -> list[tuple[str, str]]:
    """[(id, имя)] — светлая первой, остальные по алфавиту."""
    rest = sorted((t for t in themes.values() if t["id"] != LIGHT_ID), key=lambda t: t["name"].lower())
    first = [themes[LIGHT_ID]] if LIGHT_ID in themes else []
    return [(t["id"], t["name"]) for t in first + rest]
