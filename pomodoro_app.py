"""
pomodoro_app.py — трекер помодоро для Windows (tkinter, только стандартная библиотека).

Запуск:  python pomodoro_app.py
Вся логика (база, статистика, бюджеты, игра) живёт в pomodoro_core.py.
"""
from __future__ import annotations

import math
import os
import sys
import time
import traceback
from datetime import date, datetime
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import colorchooser, filedialog, messagebox, ttk
except ImportError:
    sys.exit("Не найден модуль tkinter. Переустановите Python с python.org и оставьте "
             "включённой опцию «tcl/tk and IDLE» (или установите python3-tk в Linux).")

import pomodoro_core as core
import pomodoro_themes as themes

try:  # есть только в Windows
    import winsound
except ImportError:  # pragma: no cover
    winsound = None

IS_WIN = sys.platform.startswith("win")
FONT = "Segoe UI" if IS_WIN else "Helvetica"
SCALE = 1.0  # масштаб экрана, выставляется при старте


def px(n: float) -> int:
    return int(round(n * SCALE))


# Текущие цвета. Словарь меняется «на месте» при смене темы (см. App.switch_theme),
# поэтому цвета нужно читать в момент создания виджета, а не хранить в константах.
C: dict = dict(themes.LIGHT)
PHASES = {  # название этапа и КЛЮЧ цвета в C
    "focus": ("Фокус", "accent"),
    "short": ("Короткий перерыв", "green"),
    "long": ("Длинный перерыв", "blue"),
}
PRIORITY_LABELS = {1: "Высокий", 2: "Средний", 3: "Низкий"}
PRIORITY_CHOICES = [PRIORITY_LABELS[i] for i in (1, 2, 3)]
PALETTE = ["#e5533d", "#3b82c4", "#3aa675", "#e0a030", "#8e5bd0", "#d9588f", "#2fa4a9", "#7a8a99"]


def prio_from_label(label: str) -> int:
    for key, value in PRIORITY_LABELS.items():
        if value == label:
            return key
    return 2


def enable_hidpi():
    if not IS_WIN:
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()  # type: ignore[attr-defined]
        except Exception:
            pass


def setup_style(root: tk.Tk):
    s = ttk.Style(root)
    try:
        s.theme_use("clam")
    except tk.TclError:
        pass
    root.configure(bg=C["bg"])
    s.configure(".", background=C["bg"], foreground=C["text"], font=(FONT, 10))
    s.configure("TFrame", background=C["bg"])
    s.configure("TLabel", background=C["bg"], foreground=C["text"])
    s.configure("TNotebook", background=C["bg"], borderwidth=0)
    s.configure("TNotebook.Tab", padding=(px(18), px(8)), font=(FONT, 10, "bold"),
                background=C["bg2"], foreground=C["muted"], borderwidth=0)
    s.map("TNotebook.Tab", background=[("selected", C["card"])],
          foreground=[("selected", C["accent"])])
    s.configure("TButton", padding=(px(12), px(6)), background=C["card"], foreground=C["text"],
                bordercolor=C["border"], lightcolor=C["card"], darkcolor=C["card"], relief="flat")
    s.map("TButton", background=[("active", C["bg2"]), ("disabled", C["bg"])],
          foreground=[("disabled", C["disabled_fg"])])
    s.configure("Primary.TButton", background=C["accent"], foreground=C["on_accent"],
                font=(FONT, 10, "bold"), padding=(px(14), px(6)), borderwidth=0)
    s.map("Primary.TButton", background=[("active", C["accent_dark"])],
          foreground=[("disabled", C["disabled_fg"])])
    s.configure("Accent.TButton", background=C["accent"], foreground=C["on_accent"],
                font=(FONT, 13, "bold"), padding=(px(20), px(10)), borderwidth=0)
    s.map("Accent.TButton", background=[("active", C["accent_dark"]), ("disabled", C["disabled_bg"])],
          foreground=[("disabled", C["disabled_fg"])])
    s.configure("Toolbutton", padding=(px(14), px(6)), font=(FONT, 10, "bold"),
                background=C["card"], foreground=C["muted"])
    s.map("Toolbutton", background=[("selected", C["accent"]), ("active", C["bg2"])],
          foreground=[("selected", C["on_accent"])])
    s.configure("TCheckbutton", background=C["bg"], foreground=C["text"],
                indicatorbackground=C["field"], indicatorforeground=C["text"])
    s.map("TCheckbutton", background=[("active", C["bg"])])
    for entry in ("TEntry", "TSpinbox", "TCombobox"):
        s.configure(entry, padding=4, fieldbackground=C["field"], foreground=C["text"],
                    insertcolor=C["text"], bordercolor=C["border"], lightcolor=C["border"],
                    darkcolor=C["border"], arrowcolor=C["text"], background=C["bg2"])
    s.map("TCombobox", fieldbackground=[("readonly", C["field"]), ("disabled", C["bg"])],
          selectbackground=[("readonly", C["field"])], selectforeground=[("readonly", C["text"])],
          foreground=[("disabled", C["disabled_fg"])], background=[("active", C["bg2"])])
    s.map("TSpinbox", background=[("active", C["bg2"])])
    s.configure("TScrollbar", background=C["bg2"], troughcolor=C["bg"], bordercolor=C["bg"],
                lightcolor=C["bg2"], darkcolor=C["bg2"], arrowcolor=C["text"])
    s.configure("Treeview", rowheight=px(26), background=C["field"], fieldbackground=C["field"],
                foreground=C["text"], bordercolor=C["border"], lightcolor=C["border"],
                darkcolor=C["border"])
    s.configure("Treeview.Heading", font=(FONT, 10, "bold"), background=C["bg2"],
                foreground=C["text"], relief="flat")
    s.map("Treeview", background=[("selected", C["sel_bg"])], foreground=[("selected", C["text"])])
    for name, color in (("Tomato", C["accent"]), ("Green", C["green"])):
        s.configure(f"{name}.Horizontal.TProgressbar", troughcolor=C["track"], background=color,
                    bordercolor=C["track"], lightcolor=color, darkcolor=color, thickness=px(14))
    # Обычные (не ttk) виджеты tkinter и выпадающие списки читают цвета из базы настроек Tk.
    for pattern, value in (("*Label.foreground", C["text"]),
                           ("*Checkbutton.foreground", C["text"]),
                           ("*Checkbutton.activeForeground", C["text"]),
                           ("*Checkbutton.selectColor", C["field"]),
                           ("*TCombobox*Listbox.background", C["field"]),
                           ("*TCombobox*Listbox.foreground", C["text"]),
                           ("*TCombobox*Listbox.selectBackground", C["sel_bg"]),
                           ("*TCombobox*Listbox.selectForeground", C["text"])):
        root.option_add(pattern, value)


# --------------------------------------------------------------------------
# Мелкие виджеты
# --------------------------------------------------------------------------

class Toast(tk.Toplevel):
    """Небольшое всплывающее уведомление в правом нижнем углу."""

    def __init__(self, master, title: str, text: str, color: str, ms: int = 8000):
        super().__init__(master)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        frame = tk.Frame(self, bg=C["card"], highlightbackground=color, highlightthickness=2,
                         padx=16, pady=12)
        frame.pack()
        tk.Label(frame, text=title, font=(FONT, 12, "bold"), bg=C["card"], fg=color,
                 anchor="w").pack(fill="x")
        tk.Label(frame, text=text, font=(FONT, 10), bg=C["card"], fg=C["text"], justify="left",
                 wraplength=px(320), anchor="w").pack(fill="x", pady=(4, 0))
        for w in (self, frame, *frame.winfo_children()):
            w.bind("<Button-1>", lambda e: self.close())
        self.update_idletasks()
        x = self.winfo_screenwidth() - self.winfo_reqwidth() - px(24)
        y = self.winfo_screenheight() - self.winfo_reqheight() - px(80)
        self.geometry(f"+{x}+{y}")
        self._after_id = self.after(ms, self.close)

    def close(self):
        try:
            self.after_cancel(self._after_id)
            self.destroy()
        except tk.TclError:
            pass


class StatCard(tk.Frame):
    def __init__(self, master, caption: str):
        super().__init__(master, bg=C["card"], highlightbackground=C["border"],
                         highlightthickness=1, padx=14, pady=10)
        self.value = tk.Label(self, text="—", font=(FONT, 17, "bold"), bg=C["card"],
                              fg=C["text"], anchor="w")
        self.value.pack(fill="x")
        self.caption = tk.Label(self, text=caption, font=(FONT, 9), bg=C["card"],
                                fg=C["muted"], anchor="w")
        self.caption.pack(fill="x")
        self.sub = tk.Label(self, text="", font=(FONT, 9), bg=C["card"], fg=C["muted"], anchor="w")
        self.sub.pack(fill="x")

    def set(self, value: str, sub: str = "", color: str | None = None, caption: str | None = None):
        self.value.configure(text=value, fg=color or C["text"])
        self.sub.configure(text=sub)
        if caption is not None:
            self.caption.configure(text=caption)


def card_frame(master) -> tk.Frame:
    return tk.Frame(master, bg=C["card"], highlightbackground=C["border"], highlightthickness=1)


def card_title(master, text: str) -> tk.Label:
    return tk.Label(master, text=text, font=(FONT, 11, "bold"), bg=C["card"], fg=C["text"], anchor="w")


def nice_max(v: float) -> int:
    steps = [20, 40, 60, 80, 120, 160, 240, 320, 480, 600, 800, 1200, 1600, 2400, 3200, 4800,
             6000, 9600, 12000, 24000, 48000, 96000]
    for s in steps:
        if v <= s:
            return s
    return int(math.ceil(v / 4000) * 4000)


def axis_label(v: float, vmax: int) -> str:
    return f"{v / 60:g} ч" if vmax >= 120 else f"{int(v)} м"


def short_min(v: int) -> str:
    if v >= 60:
        s = f"{v / 60:.1f}"
        return (s[:-2] if s.endswith(".0") else s) + " ч"
    return f"{v} м"


class BarChart(tk.Canvas):
    """Столбчатая диаграмма времени фокуса."""

    def __init__(self, master, info_var: tk.StringVar | None = None, **kw):
        super().__init__(master, bg=C["card"], highlightthickness=0, height=px(200), **kw)
        self.info_var = info_var
        self.labels: list[str] = []
        self.titles: list[str] = []
        self.values: list[int] = []
        self.color = C["accent"]
        self.margins = (px(46), px(12), px(14), px(26))  # left, right, top, bottom
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Motion>", self._hover)
        self.bind("<Leave>", lambda e: self.info_var.set("") if self.info_var else None)

    def set_data(self, labels, titles, values, color):
        self.labels, self.titles, self.values, self.color = labels, titles, values, color
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        left, right, top, bottom = self.margins
        if w < 120 or h < 90 or not self.values:
            return
        pw, ph = w - left - right, h - top - bottom
        vmax = nice_max(max(self.values))
        for i in range(5):
            y = top + ph - ph * i / 4
            self.create_line(left, y, w - right, y, fill=C["grid"])
            self.create_text(left - 6, y, text=axis_label(vmax * i / 4, vmax), anchor="e",
                             fill=C["muted"], font=(FONT, 8))
        n = len(self.values)
        slot = pw / n
        bw = min(slot * 0.66, px(46))
        step = 1 if n <= 12 else 2 if n <= 16 else 3 if n <= 24 else 5
        for i, v in enumerate(self.values):
            cx = left + slot * (i + 0.5)
            if v > 0:
                bh = max(2, ph * v / vmax)
                self.create_rectangle(cx - bw / 2, top + ph - bh, cx + bw / 2, top + ph,
                                      fill=self.color, outline="")
                if n <= 12:
                    self.create_text(cx, top + ph - bh - 8, text=short_min(v), fill=C["muted"],
                                     font=(FONT, 8))
            if i % step == 0:
                self.create_text(cx, top + ph + 13, text=self.labels[i], fill=C["muted"],
                                 font=(FONT, 8))
        if not any(self.values):
            self.create_text(w / 2, h / 2, text="Нет данных за этот период", fill=C["muted"],
                             font=(FONT, 11))

    def _hover(self, e):
        if not self.values or not self.info_var:
            return
        left, right = self.margins[0], self.margins[1]
        slot = (self.winfo_width() - left - right) / len(self.values)
        i = int((e.x - left) // slot) if slot > 0 else -1
        if 0 <= i < len(self.values):
            self.info_var.set(f"{self.titles[i]}: {core.fmt_minutes(self.values[i])}")
        else:
            self.info_var.set("")


class HBars(tk.Canvas):
    """Горизонтальные полосы. mode='share' — доли от максимума, 'budget' — факт к бюджету."""
    MAX_ROWS = 14

    def __init__(self, master, mode: str = "share", **kw):
        super().__init__(master, bg=C["card"], highlightthickness=0, height=px(50), **kw)
        self.mode = mode
        self.rows: list[dict] = []
        self.empty_text = "Нет данных"
        self._cw = 0
        self.bind("<Configure>", self._on_configure)

    @property
    def row_h(self) -> int:
        return px(34)

    def set_rows(self, rows: list[dict], empty_text: str = "Нет данных"):
        self.rows = rows[: self.MAX_ROWS]
        self.empty_text = empty_text
        self.configure(height=max(px(50), len(self.rows) * self.row_h + px(8)))
        self.redraw()

    def _on_configure(self, e):
        if e.width != self._cw:
            self._cw = e.width
            self.redraw()

    def redraw(self):
        self.delete("all")
        w = self._cw or self.winfo_width()
        if w < 140:
            return
        if not self.rows:
            self.create_text(w / 2, px(24), text=self.empty_text, fill=C["muted"], font=(FONT, 10))
            return
        name_w, right_w = min(px(160), w * 0.30), min(px(190), w * 0.38)
        x0, x1 = name_w + px(8), w - right_w - px(8)
        bw = max(x1 - x0, 40)
        vmax = max((r["value"] for r in self.rows), default=0) or 1
        max_chars = max(6, int((name_w - px(20)) / px(7)))
        for i, r in enumerate(self.rows):
            y = i * self.row_h + self.row_h / 2
            self.create_oval(px(2), y - px(5), px(12), y + px(5), fill=r["color"], outline="")
            name = r["name"] if len(r["name"]) <= max_chars else r["name"][: max_chars - 1] + "…"
            self.create_text(px(18), y, text=name, anchor="w", fill=C["text"], font=(FONT, 10))
            self.create_rectangle(x0, y - px(6), x1, y + px(6), fill=C["track"], outline="")
            color, frac = r["color"], 0.0
            if self.mode == "budget":
                budget = r.get("budget") or 0
                if budget > 0:
                    frac = r["value"] / budget
                    if frac > 1:
                        color = C["over"]
            else:
                frac = r["value"] / vmax
            if frac > 0:
                self.create_rectangle(x0, y - px(6), x0 + bw * min(frac, 1.0), y + px(6),
                                      fill=color, outline="")
            self.create_text(w - px(4), y, text=r["text"], anchor="e",
                             fill=C["over"] if color == C["over"] else C["muted"], font=(FONT, 9))


# --------------------------------------------------------------------------
# Диалог-форма
# --------------------------------------------------------------------------

class FormDialog(tk.Toplevel):
    def __init__(self, parent, title: str, fields: list[dict], ok_text: str = "Сохранить"):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=C["bg"])
        self.transient(parent)
        self.resizable(False, False)
        self.result: dict | None = None
        self.fields = fields
        self.vars: dict[str, tk.StringVar] = {}
        body = ttk.Frame(self, padding=18)
        body.pack(fill="both", expand=True)
        first = None
        for i, f in enumerate(fields):
            ttk.Label(body, text=f["label"]).grid(row=i, column=0, sticky="w", pady=5, padx=(0, 14))
            kind = f.get("kind", "text")
            var = tk.StringVar(value=str(f.get("default", "")))
            self.vars[f["key"]] = var
            if kind == "choice":
                w = ttk.Combobox(body, textvariable=var, values=f["choices"], state="readonly", width=26)
            elif kind == "color":
                w = tk.Button(body, text="Выбрать цвет…", width=24, relief="flat", bd=0,
                              cursor="hand2")
                self._paint(w, var.get())
                w.configure(command=lambda w=w, v=var: self._pick_color(w, v))
            else:
                w = ttk.Entry(body, textvariable=var, width=28)
                if first is None:
                    first = w
            w.grid(row=i, column=1, sticky="ew", pady=5)
        btns = ttk.Frame(body)
        btns.grid(row=len(fields), column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(btns, text="Отмена", command=self.destroy).pack(side="right")
        ttk.Button(btns, text=ok_text, style="Primary.TButton", command=self._ok).pack(
            side="right", padx=(0, 8))
        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        try:
            self.wait_visibility()
            self.grab_set()
        except tk.TclError:
            pass
        if first is not None:
            first.focus_set()

    @staticmethod
    def _paint(button: tk.Button, color: str):
        try:
            r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
            fg = "#000000" if (r * 299 + g * 587 + b * 114) / 1000 > 140 else "#ffffff"
            button.configure(bg=color, activebackground=color, fg=fg, activeforeground=fg)
        except (ValueError, tk.TclError):
            pass

    def _pick_color(self, button: tk.Button, var: tk.StringVar):
        _, hexv = colorchooser.askcolor(color=var.get(), parent=self)
        if hexv:
            var.set(hexv)
            self._paint(button, hexv)

    def _ok(self):
        out: dict = {}
        for f in self.fields:
            raw = self.vars[f["key"]].get().strip()
            kind = f.get("kind", "text")
            if kind == "int":
                try:
                    val = int(raw or 0)
                except ValueError:
                    messagebox.showwarning("Проверьте данные", f"«{f['label']}»: нужно целое число",
                                           parent=self)
                    return
                if val < f.get("min", 0):
                    messagebox.showwarning("Проверьте данные",
                                           f"«{f['label']}»: минимум {f.get('min', 0)}", parent=self)
                    return
            else:
                if f.get("required") and not raw:
                    messagebox.showwarning("Проверьте данные",
                                           f"«{f['label']}» не может быть пустым", parent=self)
                    return
                val = raw
            out[f["key"]] = val
        self.result = out
        self.destroy()


def ask_form(parent, title, fields, ok_text="Сохранить") -> dict | None:
    dlg = FormDialog(parent, title, fields, ok_text)
    parent.wait_window(dlg)
    return dlg.result


# --------------------------------------------------------------------------
# Вкладка «Таймер»
# --------------------------------------------------------------------------

class TimerTab(ttk.Frame):
    def __init__(self, parent, app: "App"):
        super().__init__(parent, padding=16)
        self.app = app
        self.t = app.tracker
        self.cfg = self.t.get_settings()
        self.phase = "focus"
        self.running = False
        self.paused = False
        self.total = 0
        self.remaining = 0.0
        self.end_at = 0.0
        self.started_dt = datetime.now()
        self.sess_project: int | None = None
        self.sess_task: int | None = None
        self.cycle = 0  # завершено помидоров в текущем цикле
        self.project_ids: list[int | None] = [None]
        self.task_ids: list[int | None] = [None]
        self._last_title = ""
        self._build()
        self.reload_settings()
        self.refresh()
        self._tick()

    # ---- интерфейс
    def _build(self):
        self.columnconfigure(0, weight=3)
        self.columnconfigure(1, weight=2)
        self.rowconfigure(0, weight=1)
        left = card_frame(self)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        right = card_frame(self)
        right.grid(row=0, column=1, sticky="nsew")

        sel = tk.Frame(left, bg=C["card"])
        sel.pack(fill="x", padx=24, pady=(20, 0))
        sel.columnconfigure(1, weight=1)
        sel.columnconfigure(3, weight=1)
        tk.Label(sel, text="Проект", bg=C["card"], fg=C["muted"]).grid(row=0, column=0, padx=(0, 8))
        self.project_combo = ttk.Combobox(sel, state="readonly", width=18)
        self.project_combo.grid(row=0, column=1, sticky="ew")
        self.project_combo.bind("<<ComboboxSelected>>", self._on_project)
        tk.Label(sel, text="Задача", bg=C["card"], fg=C["muted"]).grid(row=0, column=2, padx=(16, 8))
        self.task_combo = ttk.Combobox(sel, state="readonly", width=18)
        self.task_combo.grid(row=0, column=3, sticky="ew")

        size = px(330)
        self.ring = tk.Canvas(left, width=size, height=size, bg=C["card"], highlightthickness=0)
        self.ring.pack(pady=(16, 0))
        pad, wd = px(22), px(16)
        self.ring.create_oval(pad, pad, size - pad, size - pad, outline=C["track"], width=wd)
        self.arc = self.ring.create_arc(pad, pad, size - pad, size - pad, start=90, extent=0,
                                        style="arc", outline=C["accent"], width=wd)
        mid = size / 2
        self.phase_text = self.ring.create_text(mid, mid - px(58), text="ФОКУС",
                                                font=(FONT, 12, "bold"), fill=C["accent"])
        self.time_text = self.ring.create_text(mid, mid, text="25:00", font=(FONT, 52, "bold"),
                                               fill=C["text"])
        self.sub_text = self.ring.create_text(mid, mid + px(58), text="", font=(FONT, 10),
                                              fill=C["muted"])
        self.dots = tk.Canvas(left, width=size, height=px(24), bg=C["card"], highlightthickness=0)
        self.dots.pack()

        btns = tk.Frame(left, bg=C["card"])
        btns.pack(pady=(10, 22))
        self.main_btn = ttk.Button(btns, text="Старт", style="Accent.TButton", width=11,
                                   command=self.toggle)
        self.main_btn.pack(side="left", padx=6)
        self.stop_btn = ttk.Button(btns, text="Стоп", command=self.stop)
        self.stop_btn.pack(side="left", padx=6)
        self.skip_btn = ttk.Button(btns, text="Пропустить перерыв", command=self.skip)
        self.skip_btn.pack(side="left", padx=6)

        inner = tk.Frame(right, bg=C["card"])
        inner.pack(fill="both", expand=True, padx=20, pady=18)
        card_title(inner, "Сегодня").pack(fill="x")
        self.today_big = tk.Label(inner, text="", font=(FONT, 20, "bold"), bg=C["card"],
                                  fg=C["text"], anchor="w")
        self.today_big.pack(fill="x", pady=(6, 0))
        self.today_bar = ttk.Progressbar(inner, style="Tomato.Horizontal.TProgressbar", maximum=100)
        self.today_bar.pack(fill="x", pady=(6, 4))
        self.today_sub = tk.Label(inner, text="", bg=C["card"], fg=C["muted"], anchor="w")
        self.today_sub.pack(fill="x")
        tk.Label(inner, text="Проекты сегодня", font=(FONT, 10, "bold"), bg=C["card"],
                 fg=C["text"], anchor="w").pack(fill="x", pady=(18, 4))
        self.today_bars = HBars(inner, mode="share")
        self.today_bars.pack(fill="x")
        tk.Label(inner, text="Неделя", font=(FONT, 10, "bold"), bg=C["card"], fg=C["text"],
                 anchor="w").pack(fill="x", pady=(18, 0))
        self.week_big = tk.Label(inner, text="", font=(FONT, 13, "bold"), bg=C["card"],
                                 fg=C["text"], anchor="w")
        self.week_big.pack(fill="x", pady=(4, 0))
        self.week_bar = ttk.Progressbar(inner, style="Green.Horizontal.TProgressbar", maximum=100)
        self.week_bar.pack(fill="x", pady=(6, 4))
        self.week_sub = tk.Label(inner, text="", bg=C["card"], fg=C["muted"], anchor="w",
                                 justify="left", wraplength=px(300))
        self.week_sub.pack(fill="x")

    # ---- выбор проекта и задачи
    def selected_project_id(self) -> int | None:
        i = self.project_combo.current()
        return self.project_ids[i] if 0 <= i < len(self.project_ids) else None

    def selected_task_id(self) -> int | None:
        i = self.task_combo.current()
        return self.task_ids[i] if 0 <= i < len(self.task_ids) else None

    def refresh_projects(self):
        idx = self.project_combo.current()
        if idx >= 0:
            has_prev = True
            prev_id = self.project_ids[idx] if idx < len(self.project_ids) else None
        else:
            last = self.t.get_kv("last_project_id")
            has_prev = last is not None
            prev_id = int(last) if last and last.isdigit() else None
        projects = self.t.list_projects()
        self.project_ids = [None, *[p["id"] for p in projects]]
        self.project_combo["values"] = ["Без проекта"] + [p["name"] for p in projects]
        if has_prev and prev_id in self.project_ids:
            self.project_combo.current(self.project_ids.index(prev_id))
        else:
            self.project_combo.current(1 if len(self.project_ids) > 1 else 0)
        self._load_tasks()

    def _load_tasks(self):
        pid = self.selected_project_id()
        tasks = self.t.list_tasks(pid, include_done=False) if pid is not None else []
        self.task_ids = [None, *[x["id"] for x in tasks]]
        self.task_combo["values"] = ["Без задачи"] + [
            ("! " if x["priority"] == 1 else "") + x["title"] for x in tasks]
        self.task_combo.current(0)

    def _on_project(self, _e=None):
        pid = self.selected_project_id()
        self.t.set_kv("last_project_id", "" if pid is None else pid)
        self._load_tasks()

    # ---- управление таймером
    def session_active(self) -> bool:
        return self.phase == "focus" and (self.running or self.paused)

    def _dur(self, phase: str) -> int:
        key = {"focus": "focus_min", "short": "short_break_min", "long": "long_break_min"}[phase]
        return int(self.cfg[key]) * 60

    def reload_settings(self):
        self.cfg = self.t.get_settings()
        if not (self.running or self.paused):
            self.total = self._dur(self.phase)
            self.remaining = float(self.total)
        self._draw_dots()
        self._update_controls()
        self._draw()

    def _set_phase(self, phase: str):
        self.phase = phase
        self.total = self._dur(phase)
        self.remaining = float(self.total)
        self.running = False
        self.paused = False
        self._update_controls()
        self._draw_dots()
        self._draw()

    def toggle(self):
        if self.running:
            self.pause()
        else:
            self.start()

    def start(self):
        if self.running:
            return
        if self.phase == "focus" and not self.paused:
            self.started_dt = datetime.now()
            self.sess_project = self.selected_project_id()
            self.sess_task = self.selected_task_id()
        self.end_at = time.monotonic() + self.remaining
        self.running = True
        self.paused = False
        self._update_controls()

    def pause(self):
        if not self.running:
            return
        self.remaining = max(0.0, self.end_at - time.monotonic())
        self.running = False
        self.paused = True
        self._update_controls()

    def stop(self):
        if not (self.running or self.paused):
            return
        if self.phase != "focus":
            if self.phase == "long":
                self.cycle = 0
            self._set_phase("focus")
            return
        was_running = self.running
        if was_running:
            self.pause()
        elapsed = int(self.total - self.remaining)
        if elapsed >= 60:
            ans = messagebox.askyesnocancel(
                "Остановить помидор",
                f"Прошло {core.fmt_minutes(round(elapsed / 60))}.\n\n"
                "Засчитать это время в статистику (как неполный помидор)?\n\n"
                "Да — засчитать · Нет — отбросить · Отмена — продолжить",
                parent=self.app)
            if ans is None:
                if was_running:
                    self.start()
                return
            if ans:
                self.t.record_session(self.sess_project, self.sess_task, self.started_dt,
                                      elapsed, completed=False)
                self.app.refresh_all()
        self._set_phase("focus")

    def skip(self):
        if self.phase == "focus":
            return
        if self.phase == "long":
            self.cycle = 0
        self._set_phase("focus")

    def confirm_close(self) -> bool:
        """Вызывается при закрытии окна. False — пользователь передумал."""
        if not self.session_active():
            return True
        if self.running:
            self.pause()
        elapsed = int(self.total - self.remaining)
        if elapsed < 60:
            return True
        ans = messagebox.askyesnocancel(
            "Таймер запущен",
            f"Идёт помидор (прошло {core.fmt_minutes(round(elapsed / 60))}).\n"
            "Сохранить это время перед выходом?", parent=self.app)
        if ans is None:
            self.start()
            return False
        if ans:
            self.t.record_session(self.sess_project, self.sess_task, self.started_dt, elapsed,
                                  completed=False)
        return True

    def halt(self):
        """Останавливает цикл обновления перед уничтожением вкладки (при смене темы)."""
        job = getattr(self, "_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
            self._job = None

    def adopt(self, old: "TimerTab"):
        """Переносит состояние таймера из старой вкладки в новую (окно пересобрано)."""
        for attr in ("phase", "running", "paused", "total", "remaining", "end_at", "started_dt",
                     "sess_project", "sess_task", "cycle"):
            setattr(self, attr, getattr(old, attr))
        if self.session_active():  # выбор проекта и задачи на время сессии заморожен
            if self.sess_project in self.project_ids:
                self.project_combo.current(self.project_ids.index(self.sess_project))
                self._load_tasks()
                if self.sess_task in self.task_ids:
                    self.task_combo.current(self.task_ids.index(self.sess_task))
        self._update_controls()
        self._draw_dots()
        self._draw()
        self.refresh()

    def _tick(self):
        if self.running:
            rem = self.end_at - time.monotonic()
            if rem <= 0:
                self.remaining = 0.0
                self._finish()
            else:
                self.remaining = rem
        self._draw()
        self._job = self.after(200, self._tick)

    def _finish(self):
        self.running = False
        self.paused = False
        if self.phase == "focus":
            res = self.t.record_session(self.sess_project, self.sess_task, self.started_dt,
                                        self.total, completed=True)
            self.cycle += 1
            nxt = "long" if self.cycle >= self.cfg["long_every"] else "short"
            lines = [f"+{res['xp_gained']} XP"]
            if res["goal_reached"]:
                lines.append("Цель дня выполнена!")
            if res["level_after"] > res["level_before"]:
                info = core.level_info(self.t.total_xp())
                lines.append(f"Новый уровень: {info['level']} — {info['title']}")
            for name in res["new_achievements"]:
                lines.append(f"Достижение: {name}")
            lines.append(f"Дальше: {PHASES[nxt][0].lower()}, {self._dur(nxt) // 60} мин")
            self.app.notify("Помидор завершён", "\n".join(lines), C["accent"])
            self._set_phase(nxt)
            self.app.refresh_all()
        else:
            if self.phase == "long":
                self.cycle = 0
            self._set_phase("focus")
            self.app.notify("Перерыв окончен", "Пора возвращаться к делу.", C["green"])
        if self.cfg["auto_start"]:
            self.start()

    # ---- отрисовка
    def _update_controls(self):
        state = "disabled" if self.session_active() else "readonly"
        self.project_combo.configure(state=state)
        self.task_combo.configure(state=state)
        self.main_btn.configure(text="Пауза" if self.running else
                                "Продолжить" if self.paused else "Старт")
        self.stop_btn.state(["!disabled"] if (self.running or self.paused) else ["disabled"])
        self.skip_btn.state(["!disabled"] if self.phase != "focus" else ["disabled"])

    def _draw(self):
        name, color_key = PHASES[self.phase]
        color = C[color_key]
        secs = max(0, int(math.ceil(self.remaining - 1e-6)))
        text = f"{secs // 60:02d}:{secs % 60:02d}"
        frac = 1 - self.remaining / self.total if self.total > 0 else 0
        self.ring.itemconfigure(self.arc, extent=-min(359.99, 360 * frac), outline=color)
        self.ring.itemconfigure(self.phase_text, text=name.upper(), fill=color)
        self.ring.itemconfigure(self.time_text, text=text)
        if self.phase == "focus":
            n = min(self.cycle + 1, self.cfg["long_every"])
            sub = f"Помидор {n} из {self.cfg['long_every']}"
        else:
            sub = "Отдохните и разомнитесь"
        self.ring.itemconfigure(self.sub_text, text=sub)
        title = f"{text} — {name} · Помидоро" if (self.running or self.paused) else "Помидоро"
        if title != self._last_title:
            self._last_title = title
            self.app.title(title)

    def _draw_dots(self):
        self.dots.delete("all")
        n = int(self.cfg["long_every"])
        size = int(self.dots.cget("width"))
        gap = min(px(26), (size - px(40)) / max(n, 1))
        x0 = size / 2 - gap * (n - 1) / 2
        r = px(6)
        for i in range(n):
            x, y = x0 + i * gap, px(12)
            filled = i < self.cycle
            self.dots.create_oval(x - r, y - r, x + r, y + r,
                                  fill=C["accent"] if filled else C["card"],
                                  outline=C["accent"], width=2)

    # ---- данные
    def refresh(self):
        if not self.session_active():
            self.refresh_projects()
        p = self.t.today_progress()
        goal = p["goal"]
        self.today_big.configure(text=core.fmt_minutes(p["minutes"]) +
                                 (f" из {core.fmt_minutes(goal)}" if goal > 0 else ""))
        self.today_bar["value"] = min(100.0, p["pct"] * 100)
        self.today_sub.configure(
            text=f"Помидоров: {p['pomodoros']} · Серия: {self.t.current_streak()} дн.")
        start, end = core.period_range("day", date.today())
        rows = [{"name": r["name"], "color": r["color"], "value": r["minutes"],
                 "text": core.fmt_minutes(r["minutes"])} for r in self.t.by_project(start, end)]
        self.today_bars.set_rows(rows, "Пока нет сессий")
        wc = self.t.weekly_challenge()
        if wc["goal"] > 0:
            self.week_big.configure(text=f"{core.fmt_minutes(wc['fact'])} из {core.fmt_minutes(wc['goal'])}")
            self.week_bar["value"] = min(100.0, wc["pct"] * 100)
            if wc["done"]:
                self.week_sub.configure(text="Недельная цель выполнена!")
            else:
                self.week_sub.configure(
                    text=f"Осталось дней: {wc['days_left']}. Нужно примерно "
                         f"{core.fmt_minutes(wc['per_day_needed'])} в день.")
        else:
            self.week_big.configure(text=core.fmt_minutes(wc["fact"]))
            self.week_bar["value"] = 0
            self.week_sub.configure(text="Цель на неделю не задана (вкладка «Настройки»).")


# --------------------------------------------------------------------------
# Вкладка «Проекты»
# --------------------------------------------------------------------------

class ProjectsTab(ttk.Frame):
    def __init__(self, parent, app: "App"):
        super().__init__(parent, padding=16)
        self.app = app
        self.t = app.tracker
        self.show_archived = tk.BooleanVar(value=False)
        self._build()

    def _build(self):
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        left = ttk.Frame(self)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)
        ttk.Label(left, text="Проекты — приоритетные выше", font=(FONT, 11, "bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 6))
        self.ptree = ttk.Treeview(left, columns=("prio", "name", "day", "week"), show="headings",
                                  selectmode="browse")
        for col, text, width in (("prio", "Приоритет", 90), ("name", "Проект", 170),
                                 ("day", "В день", 80), ("week", "В неделю", 90)):
            self.ptree.heading(col, text=text)
            self.ptree.column(col, width=px(width), anchor="w" if col == "name" else "center")
        self.ptree.grid(row=1, column=0, sticky="nsew")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.ptree.yview)
        self.ptree.configure(yscrollcommand=sb.set)
        sb.grid(row=1, column=1, sticky="ns")
        self.ptree.bind("<<TreeviewSelect>>", lambda e: self.refresh_tasks())
        row = ttk.Frame(left)
        row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(row, text="Добавить", style="Primary.TButton", command=self.add_project).pack(side="left")
        ttk.Button(row, text="Изменить", command=self.edit_project).pack(side="left", padx=6)
        ttk.Button(row, text="В архив / вернуть", command=self.toggle_archive).pack(side="left")
        ttk.Checkbutton(left, text="Показывать архивные", variable=self.show_archived,
                        command=self.refresh).grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))

        right = ttk.Frame(self)
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)
        ttk.Label(right, text="Задачи выбранного проекта", font=(FONT, 11, "bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 6))
        self.ttree = ttk.Treeview(right, columns=("done", "title", "prio", "est", "fact"),
                                  show="headings", selectmode="browse")
        for col, text, width, anchor in (("done", "", 34, "center"), ("title", "Задача", 190, "w"),
                                         ("prio", "Приоритет", 85, "center"),
                                         ("est", "План", 55, "center"), ("fact", "Сделано", 70, "center")):
            self.ttree.heading(col, text=text)
            self.ttree.column(col, width=px(width), anchor=anchor)  # type: ignore[arg-type]
        self.ttree.grid(row=1, column=0, sticky="nsew")
        sb2 = ttk.Scrollbar(right, orient="vertical", command=self.ttree.yview)
        self.ttree.configure(yscrollcommand=sb2.set)
        sb2.grid(row=1, column=1, sticky="ns")
        self.ttree.tag_configure("done", foreground=C["muted"])
        row2 = ttk.Frame(right)
        row2.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(row2, text="Добавить задачу", style="Primary.TButton", command=self.add_task).pack(side="left")
        ttk.Button(row2, text="Изменить", command=self.edit_task).pack(side="left", padx=6)
        ttk.Button(row2, text="Готово / вернуть", command=self.toggle_task).pack(side="left")
        ttk.Button(row2, text="Удалить", command=self.delete_task).pack(side="left", padx=6)
        ttk.Label(right, text="«План» — сколько помидоров вы закладываете на задачу.",
                  foreground=C["muted"]).grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))

        bottom = ttk.Frame(self)
        bottom.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        ttk.Button(bottom, text="Добавить время вручную…", command=self.manual_time).pack(side="left")
        ttk.Button(bottom, text="Авто-бюджет по приоритетам", command=self.app.auto_allocate).pack(
            side="left", padx=8)

    # ---- данные
    def selected_project_id(self) -> int | None:
        sel = self.ptree.selection()
        return int(sel[0]) if sel else None

    def selected_task_id(self) -> int | None:
        sel = self.ttree.selection()
        return int(sel[0]) if sel else None

    def refresh(self):
        keep = self.selected_project_id()
        self.ptree.delete(*self.ptree.get_children())
        for p in self.t.list_projects(include_archived=self.show_archived.get()):
            tag = f"c{p['id']}"
            color = C["muted"] if p["archived"] else p["color"]
            self.ptree.tag_configure(tag, foreground=color)
            name = p["name"] + (" (архив)" if p["archived"] else "")
            self.ptree.insert("", "end", iid=str(p["id"]), tags=(tag,), values=(
                PRIORITY_LABELS.get(p["priority"], "Средний"), name,
                core.fmt_minutes(p["daily_budget_min"]) if p["daily_budget_min"] else "—",
                core.fmt_minutes(p["weekly_budget_min"]) if p["weekly_budget_min"] else "—"))
        if keep is not None and self.ptree.exists(str(keep)):
            self.ptree.selection_set(str(keep))
        self.refresh_tasks()

    def refresh_tasks(self):
        keep = self.selected_task_id()
        self.ttree.delete(*self.ttree.get_children())
        pid = self.selected_project_id()
        if pid is None:
            return
        for x in self.t.list_tasks(pid):
            self.ttree.insert("", "end", iid=str(x["id"]), tags=("done",) if x["done"] else (),
                              values=("✔" if x["done"] else "", x["title"],
                                      PRIORITY_LABELS.get(x["priority"], "Средний"),
                                      x["estimate_pomodoros"] or "—", x["done_pomodoros"]))
        if keep is not None and self.ttree.exists(str(keep)):
            self.ttree.selection_set(str(keep))

    def _warn(self, text: str):
        messagebox.showwarning("Не удалось сохранить", text, parent=self.app)

    # ---- проекты
    def _project_fields(self, p: dict | None = None) -> list[dict]:
        p = p or {}
        color = p.get("color") or PALETTE[len(self.t.list_projects(include_archived=True)) % len(PALETTE)]
        return [
            {"key": "name", "label": "Название", "kind": "text", "required": True,
             "default": p.get("name", "")},
            {"key": "color", "label": "Цвет", "kind": "color", "default": color},
            {"key": "priority", "label": "Приоритет", "kind": "choice", "choices": PRIORITY_CHOICES,
             "default": PRIORITY_LABELS[p.get("priority", 2)]},
            {"key": "day", "label": "Бюджет в день, мин", "kind": "int",
             "default": p.get("daily_budget_min", 0)},
            {"key": "week", "label": "Бюджет в неделю, мин", "kind": "int",
             "default": p.get("weekly_budget_min", 0)},
        ]

    def add_project(self):
        data = ask_form(self.app, "Новый проект", self._project_fields())
        if not data:
            return
        try:
            self.t.add_project(data["name"], data["color"], prio_from_label(data["priority"]),
                               data["day"], data["week"])
        except ValueError as e:
            self._warn(str(e))
            return
        self.app.refresh_all()

    def edit_project(self):
        pid = self.selected_project_id()
        p = self.t.get_project(pid) if pid is not None else None
        if not p:
            messagebox.showinfo("Проект", "Сначала выберите проект в списке.", parent=self.app)
            return
        data = ask_form(self.app, "Изменить проект", self._project_fields(p))
        if not data:
            return
        try:
            self.t.update_project(p["id"], name=data["name"], color=data["color"],
                                  priority=prio_from_label(data["priority"]),
                                  daily_budget_min=data["day"], weekly_budget_min=data["week"])
        except ValueError as e:
            self._warn(str(e))
            return
        self.app.refresh_all()

    def toggle_archive(self):
        pid = self.selected_project_id()
        p = self.t.get_project(pid) if pid is not None else None
        if not p:
            messagebox.showinfo("Проект", "Сначала выберите проект в списке.", parent=self.app)
            return
        self.t.update_project(p["id"], archived=0 if p["archived"] else 1)
        self.app.refresh_all()

    # ---- задачи
    def _task_fields(self, x: dict | None = None) -> list[dict]:
        x = x or {}
        return [
            {"key": "title", "label": "Задача", "kind": "text", "required": True,
             "default": x.get("title", "")},
            {"key": "priority", "label": "Приоритет", "kind": "choice", "choices": PRIORITY_CHOICES,
             "default": PRIORITY_LABELS[x.get("priority", 2)]},
            {"key": "est", "label": "План, помидоров", "kind": "int",
             "default": x.get("estimate_pomodoros", 0)},
        ]

    def add_task(self):
        pid = self.selected_project_id()
        if pid is None:
            messagebox.showinfo("Задача", "Сначала выберите проект слева.", parent=self.app)
            return
        data = ask_form(self.app, "Новая задача", self._task_fields())
        if not data:
            return
        try:
            self.t.add_task(pid, data["title"], prio_from_label(data["priority"]), data["est"])
        except ValueError as e:
            self._warn(str(e))
            return
        self.app.refresh_all()

    def edit_task(self):
        tid = self.selected_task_id()
        x = next((t for t in self.t.list_tasks(self.selected_project_id()) if t["id"] == tid), None)
        if not x:
            messagebox.showinfo("Задача", "Сначала выберите задачу в списке.", parent=self.app)
            return
        data = ask_form(self.app, "Изменить задачу", self._task_fields(x))
        if not data:
            return
        try:
            self.t.update_task(x["id"], title=data["title"], priority=prio_from_label(data["priority"]),
                               estimate_pomodoros=data["est"])
        except ValueError as e:
            self._warn(str(e))
            return
        self.app.refresh_all()

    def toggle_task(self):
        tid = self.selected_task_id()
        x = next((t for t in self.t.list_tasks(self.selected_project_id()) if t["id"] == tid), None)
        if not x:
            return
        self.t.update_task(x["id"], done=0 if x["done"] else 1)
        self.app.refresh_all()

    def delete_task(self):
        tid = self.selected_task_id()
        if tid is None:
            return
        if messagebox.askyesno("Удалить задачу", "Удалить выбранную задачу?\n"
                               "Время, уже записанное на неё, останется в статистике проекта.",
                               parent=self.app):
            self.t.delete_task(tid)
            self.app.refresh_all()

    # ---- ручной ввод времени
    def manual_time(self):
        projects = self.t.list_projects()
        names = ["Без проекта"] + [p["name"] for p in projects]
        current = self.selected_project_id()
        default = next((p["name"] for p in projects if p["id"] == current), names[-1])
        data = ask_form(self.app, "Добавить время вручную", [
            {"key": "project", "label": "Проект", "kind": "choice", "choices": names, "default": default},
            {"key": "minutes", "label": "Минут", "kind": "int", "min": 1, "default": 25},
            {"key": "day", "label": "Дата (ГГГГ-ММ-ДД)", "kind": "text", "required": True,
             "default": date.today().isoformat()},
        ], ok_text="Добавить")
        if not data:
            return
        try:
            day = date.fromisoformat(data["day"])
        except ValueError:
            self._warn("Дата должна быть в формате ГГГГ-ММ-ДД, например 2026-11-28.")
            return
        if day > date.today():
            self._warn("Нельзя добавить время в будущем.")
            return
        idx = names.index(data["project"])
        pid = None if idx == 0 else projects[idx - 1]["id"]
        self.t.add_manual(pid, None, data["minutes"], day)
        self.app.refresh_all()
        self.app.toast("Время добавлено", f"{data['minutes']} мин · {data['day']}", C["green"])


# --------------------------------------------------------------------------
# Вкладка «Статистика»
# --------------------------------------------------------------------------

class StatsTab(ttk.Frame):
    KINDS = [("День", "day"), ("Неделя", "week"), ("Месяц", "month"), ("Год", "year")]
    VS = {"day": "Против вчера", "week": "Против прошлой недели",
          "month": "Против прошлого месяца", "year": "Против прошлого года"}

    def __init__(self, parent, app: "App"):
        super().__init__(parent, padding=16)
        self.app = app
        self.t = app.tracker
        self.pivot = date.today()
        self.kind = tk.StringVar(value="week")
        self.filter_ids: list = [core.ALL, None]
        self._build()

    def _build(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=3)
        self.rowconfigure(3, weight=2)
        top = ttk.Frame(self)
        top.grid(row=0, column=0, sticky="ew")
        for text, kind in self.KINDS:
            ttk.Radiobutton(top, text=text, value=kind, variable=self.kind, style="Toolbutton",
                            command=self.refresh).pack(side="left", padx=(0, 4))
        ttk.Button(top, text="◀", width=3, command=lambda: self.shift(-1)).pack(side="left", padx=(18, 2))
        self.period_label = ttk.Label(top, text="", font=(FONT, 11, "bold"), width=24, anchor="center")
        self.period_label.pack(side="left")
        ttk.Button(top, text="▶", width=3, command=lambda: self.shift(1)).pack(side="left", padx=(2, 8))
        ttk.Button(top, text="Сегодня", command=self.go_today).pack(side="left")
        self.filter_combo = ttk.Combobox(top, state="readonly", width=22)
        self.filter_combo.pack(side="right")
        self.filter_combo.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Label(top, text="Проект:").pack(side="right", padx=(0, 6))

        cards = ttk.Frame(self)
        cards.grid(row=1, column=0, sticky="ew", pady=12)
        self.cards: list[StatCard] = []
        for i in range(5):
            cards.columnconfigure(i, weight=1, uniform="cards")
            c = StatCard(cards, "")
            c.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            self.cards.append(c)

        chart_box = card_frame(self)
        chart_box.grid(row=2, column=0, sticky="nsew")
        card_title(chart_box, "Динамика фокуса").pack(anchor="w", padx=16, pady=(12, 0))
        self.info_var = tk.StringVar()
        self.chart = BarChart(chart_box, info_var=self.info_var)
        self.chart.pack(fill="both", expand=True, padx=8, pady=(4, 0))
        tk.Label(chart_box, textvariable=self.info_var, bg=C["card"], fg=C["muted"],
                 anchor="w").pack(fill="x", padx=16, pady=(0, 8))

        proj_box = card_frame(self)
        proj_box.grid(row=3, column=0, sticky="nsew", pady=(12, 0))
        card_title(proj_box, "По проектам").pack(anchor="w", padx=16, pady=(12, 0))
        self.bars = HBars(proj_box, mode="share")
        self.bars.pack(fill="x", padx=16, pady=(4, 12))

    def shift(self, step: int):
        self.pivot = core.shift_period(self.kind.get(), self.pivot, step)
        self.refresh()

    def go_today(self):
        self.pivot = date.today()
        self.refresh()

    def _reload_filter(self):
        idx = self.filter_combo.current()
        prev = self.filter_ids[idx] if 0 <= idx < len(self.filter_ids) else core.ALL
        projects = self.t.list_projects(include_archived=True)
        self.filter_ids = [core.ALL, None] + [p["id"] for p in projects]
        self.filter_combo["values"] = ["Все проекты", "Без проекта"] + [
            p["name"] + (" (архив)" if p["archived"] else "") for p in projects]
        self.filter_combo.current(self.filter_ids.index(prev) if prev in self.filter_ids else 0)

    def refresh(self):
        self._reload_filter()
        kind = self.kind.get()
        start, end = core.period_range(kind, self.pivot)
        pid = self.filter_ids[self.filter_combo.current()]
        self.period_label.configure(text=core.period_label(kind, self.pivot))
        tot = self.t.totals(start, end, pid)
        prev_start, prev_end = core.period_range(kind, core.shift_period(kind, self.pivot, -1))
        prev = self.t.totals(prev_start, prev_end, pid)
        c = self.cards

        c[0].set(core.fmt_minutes(tot["minutes"]), caption="Время фокуса")
        c[1].set(str(tot["pomodoros"]), caption="Помидоров")
        if kind == "day":
            sub = (f"в среднем {core.fmt_minutes(tot['minutes'] / tot['sessions'])}"
                   if tot["sessions"] else "")
            c[2].set(str(tot["sessions"]), sub, caption="Сессий")
        else:
            today = date.today()
            days = (end - start).days
            elapsed = days if today >= end else 0 if today < start else (today - start).days + 1
            avg = tot["minutes"] / elapsed if elapsed else 0
            c[2].set(core.fmt_minutes(avg) if elapsed else "—", f"активных дней: {tot['active_days']}",
                     caption="В среднем в день")
        delta = tot["minutes"] - prev["minutes"]
        color = C["green"] if delta > 0 else C["over"] if delta < 0 else None
        c[3].set(("+" if delta > 0 else "") + core.fmt_minutes(delta),
                 f"раньше: {core.fmt_minutes(prev['minutes'])}", color, caption=self.VS[kind])
        settings = self.t.get_settings()
        if pid is not core.ALL:
            overall = self.t.totals(start, end)["minutes"]
            share = round(100 * tot["minutes"] / overall) if overall else 0
            c[4].set(f"{share}%", f"всего: {core.fmt_minutes(overall)}", caption="Доля от всего времени")
        elif kind in ("day", "week"):
            goal = settings["daily_goal_min"] if kind == "day" else settings["weekly_goal_min"]
            caption = "Цель дня" if kind == "day" else "Цель недели"
            if goal > 0:
                pct = round(100 * tot["minutes"] / goal)
                c[4].set(f"{pct}%", f"{core.fmt_minutes(tot['minutes'])} из {core.fmt_minutes(goal)}",
                         C["green"] if pct >= 100 else None, caption=caption)
            else:
                c[4].set("—", "цель не задана", caption=caption)
        else:
            c[4].set(str(self.t.goal_days(start, end)), "", caption="Дней с выполненной целью")

        labels, titles, values = self.t.buckets(kind, self.pivot, pid)
        color = C["accent"]
        if isinstance(pid, int):
            p = self.t.get_project(pid)
            if p:
                color = p["color"]
        self.info_var.set("")
        self.chart.set_data(labels, titles, values, color)

        rows_src = self.t.by_project(start, end)
        total = sum(r["minutes"] for r in rows_src) or 1
        self.bars.set_rows([
            {"name": r["name"], "color": r["color"], "value": r["minutes"],
             "text": f"{core.fmt_minutes(r['minutes'])} · {round(100 * r['minutes'] / total)}%"}
            for r in rows_src], "За этот период сессий нет")


# --------------------------------------------------------------------------
# Вкладка «Бюджет»
# --------------------------------------------------------------------------

class BudgetTab(ttk.Frame):
    def __init__(self, parent, app: "App"):
        super().__init__(parent, padding=16)
        self.app = app
        self.t = app.tracker
        self.pivot = date.today()
        self.kind = tk.StringVar(value="day")
        self._build()

    def _build(self):
        self.columnconfigure(0, weight=1)
        top = ttk.Frame(self)
        top.grid(row=0, column=0, sticky="ew")
        for text, kind in (("День", "day"), ("Неделя", "week")):
            ttk.Radiobutton(top, text=text, value=kind, variable=self.kind, style="Toolbutton",
                            command=self.refresh).pack(side="left", padx=(0, 4))
        ttk.Button(top, text="◀", width=3, command=lambda: self.shift(-1)).pack(side="left", padx=(18, 2))
        self.period_label = ttk.Label(top, text="", font=(FONT, 11, "bold"), width=24, anchor="center")
        self.period_label.pack(side="left")
        ttk.Button(top, text="▶", width=3, command=lambda: self.shift(1)).pack(side="left", padx=(2, 8))
        ttk.Button(top, text="Сегодня", command=self.go_today).pack(side="left")
        ttk.Button(top, text="Настроить бюджеты", command=lambda: app_goto(self.app, self.app.projects)).pack(side="right")
        ttk.Button(top, text="Авто-распределение", command=self.app.auto_allocate).pack(side="right", padx=8)

        summary = card_frame(self)
        summary.grid(row=1, column=0, sticky="ew", pady=12)
        inner = tk.Frame(summary, bg=C["card"])
        inner.pack(fill="x", padx=18, pady=14)
        self.sum_big = tk.Label(inner, text="", font=(FONT, 18, "bold"), bg=C["card"], fg=C["text"], anchor="w")
        self.sum_big.pack(fill="x")
        self.sum_bar = ttk.Progressbar(inner, style="Tomato.Horizontal.TProgressbar", maximum=100)
        self.sum_bar.pack(fill="x", pady=(8, 8))
        self.sum_text = tk.Label(inner, text="", bg=C["card"], fg=C["muted"], anchor="w", justify="left")
        self.sum_text.pack(fill="x")

        box = card_frame(self)
        box.grid(row=2, column=0, sticky="nsew")
        self.rowconfigure(2, weight=1)
        card_title(box, "План и факт по проектам").pack(anchor="w", padx=16, pady=(12, 0))
        self.bars = HBars(box, mode="budget")
        self.bars.pack(fill="x", padx=16, pady=(4, 12))
        tk.Label(box, text="Красная полоса — бюджет превышен. Бюджеты задаются в разделе «Проекты».",
                 bg=C["card"], fg=C["muted"], anchor="w").pack(fill="x", padx=16, pady=(0, 12))

    def shift(self, step: int):
        self.pivot = core.shift_period(self.kind.get(), self.pivot, step)
        self.refresh()

    def go_today(self):
        self.pivot = date.today()
        self.refresh()

    def refresh(self):
        kind = self.kind.get()
        self.period_label.configure(text=core.period_label(kind, self.pivot))
        rep = self.t.budget_report(kind, self.pivot)
        goal, fact = rep["goal"], rep["total_fact"]
        what = "на день" if kind == "day" else "на неделю"
        if goal > 0:
            pct = round(100 * fact / goal)
            self.sum_big.configure(text=f"{core.fmt_minutes(fact)} из {core.fmt_minutes(goal)}  ({pct}%)")
            self.sum_bar["value"] = min(100.0, 100 * fact / goal)
        else:
            self.sum_big.configure(text=core.fmt_minutes(fact))
            self.sum_bar["value"] = 0
        lines = []
        if goal > 0:
            lines.append(f"Цель фокуса {what}: {core.fmt_minutes(goal)}")
            unalloc = rep["unallocated"]
            line = f"Распределено по проектам: {core.fmt_minutes(rep['total_budget'])}"
            if unalloc > 0:
                line += f" · не распределено {core.fmt_minutes(unalloc)}"
            elif unalloc < 0:
                line += f" · больше цели на {core.fmt_minutes(-unalloc)}"
            lines.append(line)
            today = date.today()
            start, end = core.period_range(kind, self.pivot)
            if start <= today < end:
                if fact >= goal:
                    lines.append("Цель выполнена — отличная работа!")
                elif kind == "day":
                    lines.append(f"Осталось до цели: {core.fmt_minutes(goal - fact)}")
                else:
                    wc = self.t.weekly_challenge(today)
                    lines.append(f"Осталось дней: {wc['days_left']}. Чтобы успеть, нужно примерно "
                                 f"{core.fmt_minutes(wc['per_day_needed'])} в день.")
        else:
            lines.append("Цель фокуса не задана — укажите её во вкладке «Настройки».")
        self.sum_text.configure(text="\n".join(lines))

        rows = []
        for r in rep["rows"]:
            if r["budget"] > 0:
                text = f"{core.fmt_minutes(r['fact'])} из {core.fmt_minutes(r['budget'])}"
                if r["fact"] > r["budget"]:
                    text += f" (+{core.fmt_minutes(r['fact'] - r['budget'])})"
            else:
                text = f"{core.fmt_minutes(r['fact'])} · без бюджета"
            rows.append({"name": r["name"], "color": r["color"], "value": r["fact"],
                         "budget": r["budget"], "text": text})
        self.bars.set_rows(rows, "Задайте бюджеты проектов или нажмите «Авто-распределение»")


def app_goto(app: "App", tab: ttk.Frame):
    app.nb.select(tab)


# --------------------------------------------------------------------------
# Вкладка «Прогресс» (игра и сообщество)
# --------------------------------------------------------------------------

class GameTab(ttk.Frame):
    def __init__(self, parent, app: "App"):
        super().__init__(parent, padding=16)
        self.app = app
        self.t = app.tracker
        self._build()

    def _build(self):
        self.columnconfigure(0, weight=2, uniform="g")
        self.columnconfigure(1, weight=3, uniform="g")
        self.rowconfigure(0, weight=3)
        self.rowconfigure(1, weight=2)

        left = tk.Frame(self, bg=C["bg"])
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.columnconfigure(0, weight=1)

        lvl = card_frame(left)
        lvl.grid(row=0, column=0, sticky="ew")
        li = tk.Frame(lvl, bg=C["card"])
        li.pack(fill="x", padx=18, pady=14)
        self.level_big = tk.Label(li, text="", font=(FONT, 20, "bold"), bg=C["card"], fg=C["accent"], anchor="w")
        self.level_big.pack(fill="x")
        self.level_bar = ttk.Progressbar(li, style="Tomato.Horizontal.TProgressbar", maximum=100)
        self.level_bar.pack(fill="x", pady=(8, 4))
        self.level_sub = tk.Label(li, text="", bg=C["card"], fg=C["muted"], anchor="w")
        self.level_sub.pack(fill="x")
        tk.Label(li, text="XP: 1 за минуту фокуса, +5 за помидор, +20 за выполненную цель дня.",
                 bg=C["card"], fg=C["muted"], anchor="w", justify="left", wraplength=px(300),
                 font=(FONT, 9)).pack(fill="x", pady=(6, 0))

        streak = card_frame(left)
        streak.grid(row=1, column=0, sticky="ew", pady=10)
        si = tk.Frame(streak, bg=C["card"])
        si.pack(fill="x", padx=18, pady=14)
        self.streak_big = tk.Label(si, text="", font=(FONT, 16, "bold"), bg=C["card"], fg=C["text"], anchor="w")
        self.streak_big.pack(fill="x")
        self.streak_sub = tk.Label(si, text="", bg=C["card"], fg=C["muted"], anchor="w")
        self.streak_sub.pack(fill="x")

        ch = card_frame(left)
        ch.grid(row=2, column=0, sticky="ew")
        ci = tk.Frame(ch, bg=C["card"])
        ci.pack(fill="x", padx=18, pady=14)
        tk.Label(ci, text="Челлендж недели", font=(FONT, 10, "bold"), bg=C["card"], fg=C["text"], anchor="w").pack(fill="x")
        self.ch_big = tk.Label(ci, text="", font=(FONT, 14, "bold"), bg=C["card"], fg=C["text"], anchor="w")
        self.ch_big.pack(fill="x", pady=(4, 0))
        self.ch_bar = ttk.Progressbar(ci, style="Green.Horizontal.TProgressbar", maximum=100)
        self.ch_bar.pack(fill="x", pady=(6, 4))
        self.ch_sub = tk.Label(ci, text="", bg=C["card"], fg=C["muted"], anchor="w", justify="left", wraplength=px(300))
        self.ch_sub.pack(fill="x")

        right = ttk.Frame(self)
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)
        ttk.Label(right, text="Достижения", font=(FONT, 11, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.ach = ttk.Treeview(right, columns=("state", "title", "desc", "progress"), show="headings",
                                selectmode="none")
        for col, text, width, anchor in (("state", "", 34, "center"), ("title", "Достижение", 160, "w"),
                                         ("desc", "Условие", 220, "w"), ("progress", "Прогресс", 80, "center")):
            self.ach.heading(col, text=text)
            self.ach.column(col, width=px(width), anchor=anchor)  # type: ignore[arg-type]
        self.ach.grid(row=1, column=0, sticky="nsew")
        self.ach.tag_configure("locked", foreground=C["muted"])
        self.ach.tag_configure("done", foreground=C["green"])

        board = ttk.Frame(self)
        board.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(14, 0))
        board.rowconfigure(1, weight=1)
        board.columnconfigure(0, weight=1)
        ttk.Label(board, text="Лига друзей (обмен карточками без интернета)",
                  font=(FONT, 11, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.lb = ttk.Treeview(board, columns=("place", "name", "min", "lvl", "xp", "streak", "week"),
                               show="headings", selectmode="browse")
        for col, text, width, anchor in (("place", "№", 40, "center"), ("name", "Игрок", 170, "w"),
                                         ("min", "Минут за неделю", 130, "center"),
                                         ("lvl", "Уровень", 70, "center"), ("xp", "XP", 80, "center"),
                                         ("streak", "Серия", 70, "center"), ("week", "Неделя", 110, "center")):
            self.lb.heading(col, text=text)
            self.lb.column(col, width=px(width), anchor=anchor)  # type: ignore[arg-type]
        self.lb.grid(row=1, column=0, sticky="nsew")
        self.lb.tag_configure("you", foreground=C["accent"])
        self.lb.tag_configure("stale", foreground=C["muted"])
        btns = ttk.Frame(board)
        btns.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        ttk.Button(btns, text="Скопировать мою карточку", style="Primary.TButton", command=self.copy_card).pack(side="left")
        ttk.Button(btns, text="Добавить друга…", command=self.add_friend).pack(side="left", padx=6)
        ttk.Button(btns, text="Удалить выбранного", command=self.remove_friend).pack(side="left")
        ttk.Label(btns, text="Раз в неделю обменивайтесь карточками в мессенджере — таблица обновится.",
                  foreground=C["muted"]).pack(side="left", padx=12)

    def refresh(self):
        info = core.level_info(self.t.total_xp())
        self.level_big.configure(text=f"Уровень {info['level']} · {info['title']}")
        self.level_bar["value"] = 100 * info["into"] / info["need"]
        self.level_sub.configure(text=f"{info['into']} / {info['need']} XP до следующего уровня · всего {info['xp']} XP")
        cur, best = self.t.current_streak(), self.t.longest_streak()
        self.streak_big.configure(text=f"Серия: {cur} дн.")
        self.streak_sub.configure(text=f"Рекорд: {best} дн. Занимайтесь хотя бы один помидор в день.")
        wc = self.t.weekly_challenge()
        if wc["goal"] > 0:
            self.ch_big.configure(text=f"{core.fmt_minutes(wc['fact'])} из {core.fmt_minutes(wc['goal'])}")
            self.ch_bar["value"] = min(100.0, wc["pct"] * 100)
        else:
            self.ch_big.configure(text=core.fmt_minutes(wc["fact"]))
            self.ch_bar["value"] = 0
        d = wc["delta"]
        versus = ("столько же, сколько на прошлой неделе" if d == 0 else
                  f"на {core.fmt_minutes(abs(d))} {'больше' if d > 0 else 'меньше'}, чем на прошлой неделе")
        self.ch_sub.configure(text=("Цель выполнена! " if wc["done"] else "") + versus.capitalize() + ".")

        self.ach.delete(*self.ach.get_children())
        for a in sorted(self.t.achievements(), key=lambda x: not x["unlocked"]):
            self.ach.insert("", "end", tags=("done" if a["unlocked"] else "locked",),
                            values=("✔" if a["unlocked"] else "○", a["title"], a["description"],
                                    f"{a['value']}/{a['target']}"))

        self.lb.delete(*self.lb.get_children())
        for i, e in enumerate(self.t.leaderboard(), 1):
            tags = ("you",) if e["is_you"] else (() if e["is_current"] else ("stale",))
            self.lb.insert("", "end", iid=f"f:{e['name']}", tags=tags, values=(
                i, e["name"] + (" (вы)" if e["is_you"] else ""), core.fmt_minutes(e["minutes"]),
                e["level"], e["xp"], f"{e['streak']} дн.",
                "эта неделя" if e["is_current"] else e["week"]))

    def copy_card(self):
        code = self.t.export_card()
        self.clipboard_clear()
        self.clipboard_append(code)
        self.app.toast("Карточка скопирована", "Отправьте код другу — он добавит вас через «Добавить друга».", C["blue"])

    def add_friend(self):
        data = ask_form(self.app, "Добавить друга", [
            {"key": "code", "label": "Код карточки (PT1:…)", "kind": "text", "required": True}], ok_text="Добавить")
        if not data:
            return
        try:
            name = self.t.import_card(data["code"])
        except ValueError as e:
            messagebox.showwarning("Не удалось добавить", str(e), parent=self.app)
            return
        self.refresh()
        self.app.toast("Друг добавлен", f"{name} теперь в вашей лиге.", C["green"])

    def remove_friend(self):
        sel = self.lb.selection()
        if not sel or not sel[0].startswith("f:"):
            return
        name = sel[0][2:]
        if name == self.t.get_settings()["player_name"]:
            messagebox.showinfo("Лига", "Себя удалить нельзя :)", parent=self.app)
            return
        if messagebox.askyesno("Удалить друга", f"Убрать «{name}» из таблицы?", parent=self.app):
            self.t.delete_friend(name)
            self.refresh()


# --------------------------------------------------------------------------
# Вкладка «Настройки»
# --------------------------------------------------------------------------

class SettingsTab(ttk.Frame):
    INT_FIELDS = [
        ("focus_min", "Фокус, минут", 1, 180),
        ("short_break_min", "Короткий перерыв, минут", 1, 60),
        ("long_break_min", "Длинный перерыв, минут", 1, 120),
        ("long_every", "Длинный перерыв после N помидоров", 2, 12),
        ("daily_goal_min", "Цель фокуса на день, минут (0 — без цели)", 0, 1440),
        ("weekly_goal_min", "Цель фокуса на неделю, минут (0 — без цели)", 0, 10080),
    ]

    def __init__(self, parent, app: "App"):
        super().__init__(parent, padding=16)
        self.app = app
        self.t = app.tracker
        self.vars: dict[str, tk.StringVar] = {}
        self.auto_var = tk.BooleanVar()
        self.sound_var = tk.BooleanVar()
        self.theme_ids: list[str] = []
        self._build()

    def _build(self):
        box = card_frame(self)
        box.pack(anchor="nw", fill="x")
        inner = tk.Frame(box, bg=C["card"])
        inner.pack(fill="x", padx=24, pady=20)
        inner.columnconfigure(1, weight=1)
        row = 0
        tk.Label(inner, text="Тема оформления", bg=C["card"], anchor="w").grid(
            row=row, column=0, sticky="w", pady=6, padx=(0, 24))
        trow = tk.Frame(inner, bg=C["card"])
        trow.grid(row=row, column=1, sticky="w")
        self.theme_combo = ttk.Combobox(trow, state="readonly", width=24)
        self.theme_combo.pack(side="left")
        self.theme_combo.bind("<<ComboboxSelected>>", self._on_theme)
        ttk.Button(trow, text="Обновить темы", command=self.app.reload_themes).pack(side="left", padx=8)
        ttk.Button(trow, text="Папка с темами", command=self.open_themes_dir).pack(side="left")
        row += 1
        self.theme_note = tk.Label(inner, text="", bg=C["card"], fg=C["muted"], anchor="w",
                                   justify="left", wraplength=px(620), font=(FONT, 9))
        self.theme_note.grid(row=row, column=0, columnspan=2, sticky="w", pady=(0, 8))
        row += 1
        for key, label, lo, hi in self.INT_FIELDS:
            tk.Label(inner, text=label, bg=C["card"], anchor="w").grid(row=row, column=0, sticky="w", pady=6, padx=(0, 24))
            var = tk.StringVar()
            self.vars[key] = var
            ttk.Spinbox(inner, from_=lo, to=hi, textvariable=var, width=8).grid(row=row, column=1, sticky="w")
            row += 1
        tk.Label(inner, text="Ваше имя в лиге друзей", bg=C["card"], anchor="w").grid(row=row, column=0, sticky="w", pady=6)
        self.vars["player_name"] = tk.StringVar()
        ttk.Entry(inner, textvariable=self.vars["player_name"], width=22).grid(row=row, column=1, sticky="w")
        row += 1
        tk.Checkbutton(inner, text="Автоматически запускать следующий этап", variable=self.auto_var, bg=C["card"],
                       activebackground=C["card"], anchor="w").grid(row=row, column=0, columnspan=2, sticky="w", pady=(10, 0))
        row += 1
        tk.Checkbutton(inner, text="Звуковой сигнал в конце этапа", variable=self.sound_var, bg=C["card"],
                       activebackground=C["card"], anchor="w").grid(row=row, column=0, columnspan=2, sticky="w")
        row += 1
        btns = tk.Frame(inner, bg=C["card"])
        btns.grid(row=row, column=0, columnspan=2, sticky="w", pady=(18, 0))
        ttk.Button(btns, text="Сохранить", style="Primary.TButton", command=self.save).pack(side="left")
        ttk.Button(btns, text="Экспорт в CSV…", command=self.export).pack(side="left", padx=8)
        ttk.Label(self, text=f"Данные хранятся в файле: {self.t.path}", foreground=C["muted"],
                  wraplength=px(800), justify="left").pack(anchor="w", pady=(12, 0))

    def refresh(self):
        s = self.t.get_settings()
        for key, var in self.vars.items():
            var.set(str(s[key]))
        self.auto_var.set(bool(s["auto_start"]))
        self.sound_var.set(bool(s["sound"]))
        options = themes.ordered(self.app.themes)
        self.theme_ids = [tid for tid, _ in options]
        self.theme_combo["values"] = [name for _, name in options]
        current = self.app.theme_id if self.app.theme_id in self.theme_ids else themes.LIGHT_ID
        self.theme_combo.current(self.theme_ids.index(current))
        note = f"Темы — файлы .json в папке: {self.app.user_themes_dir}"
        if self.app.theme_errors:
            note += "\nНе загружены: " + "; ".join(self.app.theme_errors)
        self.theme_note.configure(text=note, fg=C["over"] if self.app.theme_errors else C["muted"])

    def _on_theme(self, _e=None):
        i = self.theme_combo.current()
        if 0 <= i < len(self.theme_ids):
            # пересборка окна уничтожает эту вкладку, поэтому откладываем её на после обработчика
            self.app.after(10, lambda tid=self.theme_ids[i]: self.app.switch_theme(tid))

    def open_themes_dir(self):
        folder = self.app.user_themes_dir
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if IS_WIN:
                getattr(os, "startfile")(str(folder))
                return
        except OSError:
            pass
        messagebox.showinfo("Папка с темами", str(folder), parent=self.app)

    def save(self):
        values: dict = {}
        for key, label, lo, hi in self.INT_FIELDS:
            try:
                n = int(self.vars[key].get())
            except ValueError:
                messagebox.showwarning("Проверьте данные", f"«{label}»: нужно целое число.", parent=self.app)
                return
            if not lo <= n <= hi:
                messagebox.showwarning("Проверьте данные", f"«{label}»: от {lo} до {hi}.", parent=self.app)
                return
            values[key] = n
        values["player_name"] = self.vars["player_name"].get()
        values["auto_start"] = int(self.auto_var.get())
        values["sound"] = int(self.sound_var.get())
        self.t.set_settings(values)
        self.app.timer.reload_settings()
        self.app.refresh_all()
        self.app.toast("Настройки сохранены", "", C["green"], ms=2500)

    def export(self):
        path = filedialog.asksaveasfilename(parent=self.app, defaultextension=".csv",
                                            initialfile="pomodoro.csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            n = self.t.export_csv(path)
        except OSError as e:
            messagebox.showerror("Экспорт", f"Не удалось записать файл:\n{e}", parent=self.app)
            return
        messagebox.showinfo("Экспорт", f"Сохранено записей: {n}\n{path}", parent=self.app)


# --------------------------------------------------------------------------
# Главное окно
# --------------------------------------------------------------------------

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        global SCALE
        SCALE = max(1.0, self.winfo_fpixels("1i") / 96.0)
        self.title("Помидоро")
        self.geometry(f"{px(1060)}x{px(720)}")
        self.minsize(px(900), px(640))
        self.tracker = core.Tracker()
        self.tracker.ensure_defaults()
        self.user_themes_dir = Path(core.default_db_path()).parent / "themes"
        try:
            self.user_themes_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        self.themes, self.theme_errors = themes.load_themes(
            themes.theme_dirs(self.user_themes_dir.parent))
        self.theme_id = self._pick_theme(self.tracker.get_settings()["theme"])
        C.clear()
        C.update(self.themes[self.theme_id]["colors"])
        setup_style(self)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._build_ui()
        self.refresh_all()

    # ---- темы
    def _pick_theme(self, wanted: str) -> str:
        return wanted if wanted in self.themes else themes.LIGHT_ID

    def _build_ui(self):
        self.outer = ttk.Frame(self, padding=(14, 12, 14, 14))
        self.outer.pack(fill="both", expand=True)
        self.nb = ttk.Notebook(self.outer)
        self.nb.pack(fill="both", expand=True)
        self.timer = TimerTab(self.nb, self)
        self.projects = ProjectsTab(self.nb, self)
        self.stats = StatsTab(self.nb, self)
        self.budget = BudgetTab(self.nb, self)
        self.game = GameTab(self.nb, self)
        self.settings = SettingsTab(self.nb, self)
        self.tabs = [self.timer, self.projects, self.stats, self.budget, self.game, self.settings]
        for tab, name in zip(self.tabs, ["Таймер", "Проекты", "Статистика", "Бюджет", "Прогресс", "Настройки"]):
            self.nb.add(tab, text=name)
        self.nb.bind("<<NotebookTabChanged>>", self._on_tab)

    def switch_theme(self, theme_id: str):
        """Применяет тему на лету: пересобирает окно, сохраняя таймер и текущую вкладку."""
        theme_id = self._pick_theme(theme_id)
        self.tracker.set_settings({"theme": theme_id})
        self.theme_id = theme_id
        C.clear()
        C.update(self.themes[theme_id]["colors"])
        old_timer = self.timer
        try:
            tab_index = int(self.nb.index(self.nb.select()))
        except (tk.TclError, ValueError, TypeError):
            tab_index = 0
        old_timer.halt()
        self.outer.destroy()
        setup_style(self)
        self._build_ui()
        self.timer.adopt(old_timer)
        self.nb.select(tab_index)
        self.refresh_all()

    def reload_themes(self):
        """Перечитывает файлы тем и заново применяет текущую (удобно при правке темы)."""
        self.themes, self.theme_errors = themes.load_themes(
            themes.theme_dirs(self.user_themes_dir.parent))
        self.switch_theme(self.theme_id)

    def _on_tab(self, _e=None):
        widget = self.nametowidget(self.nb.select())
        if hasattr(widget, "refresh"):
            widget.refresh()

    def refresh_all(self):
        for tab in self.tabs:
            tab.refresh()  # type: ignore[attr-defined]

    def toast(self, title: str, text: str, color: str | None = None, ms: int = 6000):
        Toast(self, title, text, color or C["accent"], ms)

    def notify(self, title: str, text: str, color: str | None = None):
        if self.tracker.get_settings()["sound"]:
            self._beep()
        self.toast(title, text, color, ms=9000)

    def _beep(self):
        try:
            if winsound:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            else:
                self.bell()
        except Exception:
            pass

    def auto_allocate(self):
        goal = self.tracker.get_settings()["daily_goal_min"]
        if goal <= 0:
            messagebox.showinfo("Авто-бюджет", "Сначала задайте цель фокуса на день во вкладке «Настройки».", parent=self)
            return
        if not self.tracker.list_projects():
            messagebox.showinfo("Авто-бюджет", "Сначала создайте хотя бы один проект.", parent=self)
            return
        if not messagebox.askyesno(
                "Авто-бюджет",
                f"Цель дня ({core.fmt_minutes(goal)}) будет поделена между активными проектами "
                "пропорционально приоритету (высокий : средний : низкий = 3 : 2 : 1). "
                "Бюджет на неделю — дневной × 5.\n\nТекущие бюджеты будут перезаписаны. Продолжить?",
                parent=self):
            return
        self.tracker.auto_allocate_budgets()
        self.refresh_all()
        self.toast("Бюджеты распределены", "Поправить можно во вкладке «Проекты».", C["green"])

    def on_close(self):
        if self.timer.confirm_close():
            self.tracker.close()
            self.destroy()

    def report_callback_exception(self, exc, val, tb):
        text = "".join(traceback.format_exception(exc, val, tb))
        try:
            log = core.default_db_path().with_name("error.log")
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"{datetime.now().isoformat(timespec='seconds')}\n{text}\n")
        except OSError:
            pass
        messagebox.showerror("Ошибка", f"Что-то пошло не так:\n{val}\n\n"
                             "Подробности записаны в error.log рядом с файлом данных.", parent=self)


def _fatal(text: str):
    """Сообщает об ошибке запуска там, где пользователь её увидит."""
    print(text, file=sys.stderr)
    try:
        log = core.default_db_path().with_name("error.log")
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')}\n{text}\n")
    except Exception:
        pass
    try:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Помидоро не запустился", text[-1500:])
        root.destroy()
    except Exception:
        pass


def main():
    enable_hidpi()
    try:
        app = App()
    except Exception:
        _fatal(traceback.format_exc())
        sys.exit(1)
    app.mainloop()


if __name__ == "__main__":
    main()
