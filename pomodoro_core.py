"""
pomodoro_core.py — ядро трекера помодоро.

Здесь нет интерфейса: только база данных (SQLite), учёт сессий, статистика,
бюджеты времени и игровая механика. Благодаря этому тот же код можно
переиспользовать в Android-версии (Kivy / BeeWare) или в любом другом UI.

Все даты и время хранятся как локальные «наивные» значения (без часовых поясов).
"""
from __future__ import annotations

import base64
import calendar
import csv
import json
import math
import os
import re
import sqlite3
import sys
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path

APP_NAME = "PomodoroTracker"

# «Любой проект» в фильтрах. None означает «без проекта».
ALL = object()

MONTHS_NOM = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль",
              "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]
MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
              "августа", "сентября", "октября", "ноября", "декабря"]
MONTHS_SHORT = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен",
                "окт", "ноя", "дек"]
WEEKDAYS_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]

DEFAULT_SETTINGS = {
    "focus_min": 25,
    "short_break_min": 5,
    "long_break_min": 15,
    "long_every": 4,
    "daily_goal_min": 120,
    "weekly_goal_min": 600,
    "auto_start": 0,
    "sound": 1,
    "player_name": "Я",
    "theme": "light",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL DEFAULT '#e5533d',
    priority INTEGER NOT NULL DEFAULT 2,          -- 1 высокий, 2 средний, 3 низкий
    daily_budget_min INTEGER NOT NULL DEFAULT 0,  -- 0 = бюджет не задан
    weekly_budget_min INTEGER NOT NULL DEFAULT 0,
    archived INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tasks(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 2,
    estimate_pomodoros INTEGER NOT NULL DEFAULT 0,
    done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    started_at TEXT NOT NULL,                     -- 'YYYY-MM-DDTHH:MM:SS', локальное время
    duration_sec INTEGER NOT NULL,
    completed INTEGER NOT NULL DEFAULT 1,         -- 0 = остановлен досрочно
    manual INTEGER NOT NULL DEFAULT 0             -- 1 = добавлено вручную
);
CREATE INDEX IF NOT EXISTS idx_sessions_started ON sessions(started_at);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS goal_hits(day TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS friends(
    name TEXT PRIMARY KEY,
    week TEXT NOT NULL,
    minutes INTEGER NOT NULL,
    xp INTEGER NOT NULL,
    level INTEGER NOT NULL,
    streak INTEGER NOT NULL,
    imported_at TEXT NOT NULL
);
"""

# id, название, описание, метрика, порог
ACHIEVEMENTS = [
    ("first", "Первый помидор", "Завершите 1 помидор", "pomodoros", 1),
    ("p10", "Десяток", "Завершите 10 помидоров", "pomodoros", 10),
    ("p100", "Сотня", "Завершите 100 помидоров", "pomodoros", 100),
    ("p500", "Помидорный магнат", "Завершите 500 помидоров", "pomodoros", 500),
    ("h10", "Разогрев", "10 часов фокуса суммарно", "minutes", 600),
    ("h100", "Сто часов", "100 часов фокуса суммарно", "minutes", 6000),
    ("s3", "Три дня подряд", "Серия из 3 дней", "best_streak", 3),
    ("s7", "Неделя без пропусков", "Серия из 7 дней", "best_streak", 7),
    ("s30", "Месяц силы воли", "Серия из 30 дней", "best_streak", 30),
    ("g1", "Цель достигнута", "Выполните цель дня", "goal_hits", 1),
    ("g10", "Привычка", "Выполните цель дня 10 раз", "goal_hits", 10),
    ("d240", "Глубокое погружение", "4 часа фокуса за один день", "max_day", 240),
]

TITLES = [(1, "Семечко"), (3, "Росток"), (5, "Зелёный помидорчик"),
          (8, "Садовник"), (12, "Фермер"), (20, "Мастер фокуса"),
          (30, "Легенда грядки")]

XP_PER_MINUTE = 1
XP_PER_POMODORO = 5
XP_PER_GOAL_DAY = 20

CARD_PREFIX = "PT1:"


# --------------------------------------------------------------------------
# Вспомогательные функции
# --------------------------------------------------------------------------

def default_db_path() -> Path:
    """Файл базы лежит в %APPDATA%\\PomodoroTracker (Windows) или ~/.local/share."""
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or Path.home())
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    folder = base / APP_NAME
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "pomodoro.db"


def fmt_minutes(m) -> str:
    m = int(round(m))
    h, mm = divmod(abs(m), 60)
    sign = "-" if m < 0 else ""
    if h and mm:
        return f"{sign}{h} ч {mm:02d} мин"
    if h:
        return f"{sign}{h} ч"
    return f"{sign}{mm} мин"


def period_range(kind: str, anchor: date) -> tuple[date, date]:
    """Границы периода [start, end) для day / week (пн–вс) / month / year."""
    if kind == "day":
        start = anchor
        end = anchor + timedelta(days=1)
    elif kind == "week":
        start = anchor - timedelta(days=anchor.weekday())
        end = start + timedelta(days=7)
    elif kind == "month":
        start = anchor.replace(day=1)
        end = date(start.year + 1, 1, 1) if start.month == 12 else date(start.year, start.month + 1, 1)
    elif kind == "year":
        start = date(anchor.year, 1, 1)
        end = date(anchor.year + 1, 1, 1)
    else:
        raise ValueError(f"Неизвестный период: {kind}")
    return start, end


def shift_period(kind: str, anchor: date, step: int) -> date:
    if kind == "day":
        return anchor + timedelta(days=step)
    if kind == "week":
        return anchor + timedelta(days=7 * step)
    if kind == "month":
        m = anchor.month - 1 + step
        y = anchor.year + m // 12
        m = m % 12 + 1
        return date(y, m, min(anchor.day, calendar.monthrange(y, m)[1]))
    if kind == "year":
        y = anchor.year + step
        return date(y, anchor.month, min(anchor.day, calendar.monthrange(y, anchor.month)[1]))
    raise ValueError(f"Неизвестный период: {kind}")


def period_label(kind: str, anchor: date) -> str:
    start, end = period_range(kind, anchor)
    if kind == "day":
        return f"{anchor.day} {MONTHS_GEN[anchor.month - 1]} {anchor.year}"
    if kind == "week":
        last = end - timedelta(days=1)
        return (f"{start.day} {MONTHS_SHORT[start.month - 1]} — "
                f"{last.day} {MONTHS_SHORT[last.month - 1]} {last.year}")
    if kind == "month":
        return f"{MONTHS_NOM[anchor.month - 1]} {anchor.year}"
    return str(anchor.year)


def week_key(d: date) -> str:
    iso = d.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def level_threshold(level: int) -> int:
    """Сколько всего XP нужно, чтобы достичь уровня level (1 → 0, 2 → 100, 3 → 300 …)."""
    return 50 * level * (level - 1)


def title_for_level(level: int) -> str:
    title = TITLES[0][1]
    for lv, name in TITLES:
        if level >= lv:
            title = name
    return title


def level_info(xp: int) -> dict:
    level = 1
    while xp >= level_threshold(level + 1):
        level += 1
    cur = level_threshold(level)
    nxt = level_threshold(level + 1)
    return {"level": level, "title": title_for_level(level), "xp": xp,
            "into": xp - cur, "need": nxt - cur, "next_at": nxt}


# --------------------------------------------------------------------------
# Основной класс
# --------------------------------------------------------------------------

class Tracker:
    def __init__(self, path=None):
        if path == ":memory:":
            self.path = ":memory:"
        else:
            self.path = str(path or default_db_path())
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self):
        self.db.close()

    # ---------------------------------------------------------- настройки
    def get_kv(self, key, default=None):
        row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_kv(self, key, value):
        self.db.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
        self.db.commit()

    def get_settings(self) -> dict:
        out = dict(DEFAULT_SETTINGS)
        for row in self.db.execute("SELECT key, value FROM settings"):
            key = row["key"]
            if key in DEFAULT_SETTINGS:
                try:
                    out[key] = type(DEFAULT_SETTINGS[key])(row["value"])
                except (TypeError, ValueError):
                    pass
        return out

    def set_settings(self, values: dict):
        minimums = {"focus_min": 1, "short_break_min": 1, "long_break_min": 1, "long_every": 2}
        for key, value in values.items():
            if key not in DEFAULT_SETTINGS:
                continue
            default = DEFAULT_SETTINGS[key]
            if isinstance(default, int):
                value = max(int(value), minimums.get(key, 0))
            else:
                value = str(value).strip()[:64 if key == "theme" else 24] or default
            self.set_kv(key, value)

    def ensure_defaults(self):
        """При самом первом запуске создаёт несколько примерных проектов."""
        if self.get_kv("seeded"):
            return
        if not self.list_projects(include_archived=True):
            self.add_project("Работа", "#e5533d", 1)
            self.add_project("Учёба", "#3b82c4", 2)
            self.add_project("Личное", "#3aa675", 3)
        self.set_kv("seeded", 1)

    # ------------------------------------------------------------ проекты
    def add_project(self, name, color="#e5533d", priority=2,
                    daily_budget_min=0, weekly_budget_min=0) -> int:
        name = name.strip()
        if not name:
            raise ValueError("Название не может быть пустым")
        try:
            cur = self.db.execute(
                "INSERT INTO projects(name,color,priority,daily_budget_min,weekly_budget_min) "
                "VALUES(?,?,?,?,?)",
                (name, color, int(priority), int(daily_budget_min), int(weekly_budget_min)))
        except sqlite3.IntegrityError:
            raise ValueError(f"Проект «{name}» уже существует")
        self.db.commit()
        return int(cur.lastrowid or 0)

    def update_project(self, project_id, **fields):
        if "name" in fields:
            fields["name"] = fields["name"].strip()
            if not fields["name"]:
                raise ValueError("Название не может быть пустым")
        try:
            self._update("projects", project_id, fields,
                         {"name", "color", "priority", "daily_budget_min",
                          "weekly_budget_min", "archived"})
        except sqlite3.IntegrityError:
            raise ValueError(f"Проект «{fields.get('name')}» уже существует")

    def list_projects(self, include_archived=False) -> list[dict]:
        sql = "SELECT * FROM projects"
        if not include_archived:
            sql += " WHERE archived=0"
        sql += " ORDER BY archived, priority, name COLLATE NOCASE"
        return [dict(r) for r in self.db.execute(sql)]

    def get_project(self, project_id):
        row = self.db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        return dict(row) if row else None

    # -------------------------------------------------------------- задачи
    def add_task(self, project_id, title, priority=2, estimate_pomodoros=0) -> int:
        title = title.strip()
        if not title:
            raise ValueError("Название задачи не может быть пустым")
        cur = self.db.execute(
            "INSERT INTO tasks(project_id,title,priority,estimate_pomodoros) VALUES(?,?,?,?)",
            (project_id, title, int(priority), int(estimate_pomodoros)))
        self.db.commit()
        return int(cur.lastrowid or 0)

    def update_task(self, task_id, **fields):
        if "title" in fields:
            fields["title"] = fields["title"].strip()
            if not fields["title"]:
                raise ValueError("Название задачи не может быть пустым")
        self._update("tasks", task_id, fields,
                     {"title", "priority", "estimate_pomodoros", "done", "project_id"})

    def delete_task(self, task_id):
        self.db.execute("DELETE FROM tasks WHERE id=?", (task_id,))
        self.db.commit()

    def list_tasks(self, project_id=None, include_done=True) -> list[dict]:
        sql = ("SELECT t.*, (SELECT COUNT(*) FROM sessions s WHERE s.task_id=t.id "
               "AND s.completed=1 AND s.manual=0) AS done_pomodoros FROM tasks t")
        where, params = [], []
        if project_id is not None:
            where.append("t.project_id=?")
            params.append(project_id)
        if not include_done:
            where.append("t.done=0")
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY t.done, t.priority, t.id"
        return [dict(r) for r in self.db.execute(sql, params)]

    def _update(self, table, row_id, fields, allowed):
        sets, vals = [], []
        for key, value in fields.items():
            if key not in allowed:
                raise KeyError(key)
            sets.append(f"{key}=?")
            vals.append(value)
        if not sets:
            return
        vals.append(row_id)
        self.db.execute(f"UPDATE {table} SET {', '.join(sets)} WHERE id=?", vals)
        self.db.commit()

    # ------------------------------------------------------------- сессии
    def record_session(self, project_id, task_id, started_at: datetime, duration_sec,
                       completed=True, manual=False) -> dict:
        """Сохраняет фокус-сессию и возвращает итог: XP, новые уровни, достижения."""
        duration_sec = int(duration_sec)
        if duration_sec <= 0:
            raise ValueError("Длительность должна быть положительной")
        before = self._snapshot()
        cur = self.db.execute(
            "INSERT INTO sessions(project_id,task_id,started_at,duration_sec,completed,manual) "
            "VALUES(?,?,?,?,?,?)",
            (project_id, task_id, started_at.isoformat(timespec="seconds"),
             duration_sec, int(bool(completed)), int(bool(manual))))
        self.db.commit()
        goal_reached = self._check_goal(started_at.date())
        after = self._snapshot()
        titles = {a[0]: a[1] for a in ACHIEVEMENTS}
        new_ids = [i for i in after["unlocked"] if i not in before["unlocked"]]
        return {
            "id": cur.lastrowid,
            "goal_reached": goal_reached,
            "xp_gained": after["xp"] - before["xp"],
            "level_before": level_info(before["xp"])["level"],
            "level_after": level_info(after["xp"])["level"],
            "new_achievements": [titles[i] for i in new_ids],
        }

    def add_manual(self, project_id, task_id, minutes, day: date) -> dict:
        if minutes <= 0:
            raise ValueError("Минуты должны быть больше нуля")
        started = datetime.combine(day, dtime(12, 0))
        return self.record_session(project_id, task_id, started, minutes * 60,
                                   completed=True, manual=True)

    def _rows(self, start: date, end: date, project_id=ALL) -> list[sqlite3.Row]:
        sql = ("SELECT project_id, task_id, started_at, duration_sec, completed, manual "
               "FROM sessions WHERE started_at >= ? AND started_at < ?")
        params: list = [start.isoformat(), end.isoformat()]
        if project_id is None:
            sql += " AND project_id IS NULL"
        elif project_id is not ALL:
            sql += " AND project_id = ?"
            params.append(project_id)
        return self.db.execute(sql, params).fetchall()

    # --------------------------------------------------------- статистика
    def totals(self, start: date, end: date, project_id=ALL) -> dict:
        rows = self._rows(start, end, project_id)
        secs = sum(r["duration_sec"] for r in rows)
        return {
            "minutes": int(round(secs / 60)),
            "pomodoros": sum(1 for r in rows if r["completed"] and not r["manual"]),
            "sessions": len(rows),
            "active_days": len({r["started_at"][:10] for r in rows}),
        }

    def by_project(self, start: date, end: date) -> list[dict]:
        acc = {}
        for r in self._rows(start, end):
            a = acc.setdefault(r["project_id"], [0, 0])
            a[0] += r["duration_sec"]
            a[1] += 1 if (r["completed"] and not r["manual"]) else 0
        known = {p["id"]: p for p in self.list_projects(include_archived=True)}
        out = []
        for pid, (secs, pom) in acc.items():
            p = known.get(pid)
            out.append({
                "project_id": pid,
                "name": p["name"] if p else "Без проекта",
                "color": p["color"] if p else "#9aa0a6",
                "minutes": int(round(secs / 60)),
                "pomodoros": pom,
            })
        out.sort(key=lambda x: -x["minutes"])
        return out

    def buckets(self, kind: str, anchor: date, project_id=ALL):
        """Данные для столбчатой диаграммы: (подписи, подробные подписи, минуты)."""
        start, end = period_range(kind, anchor)
        if kind == "day":
            n = 24
            labels = [f"{h:02d}" for h in range(n)]
            titles = [f"{h:02d}:00–{h + 1:02d}:00" for h in range(n)]
            index = lambda dt: dt.hour
        elif kind == "week":
            n = 7
            days = [start + timedelta(days=i) for i in range(n)]
            labels = WEEKDAYS_SHORT[:]
            titles = [f"{WEEKDAYS_SHORT[d.weekday()]}, {d.day} {MONTHS_GEN[d.month - 1]}" for d in days]
            index = lambda dt: (dt.date() - start).days
        elif kind == "month":
            n = (end - start).days
            days = [start + timedelta(days=i) for i in range(n)]
            labels = [str(d.day) for d in days]
            titles = [f"{d.day} {MONTHS_GEN[d.month - 1]}" for d in days]
            index = lambda dt: dt.day - 1
        else:
            n = 12
            labels = [m.capitalize() for m in MONTHS_SHORT]
            titles = MONTHS_NOM[:]
            index = lambda dt: dt.month - 1
        secs = [0] * n
        for r in self._rows(start, end, project_id):
            dt = datetime.fromisoformat(r["started_at"])
            secs[index(dt)] += r["duration_sec"]
        return labels, titles, [int(round(s / 60)) for s in secs]

    def _active_days(self) -> set[date]:
        rows = self.db.execute("SELECT DISTINCT substr(started_at,1,10) AS d FROM sessions "
                               "WHERE duration_sec > 0").fetchall()
        return {date.fromisoformat(r["d"]) for r in rows}

    def current_streak(self, today: date | None = None) -> int:
        """Дней подряд с фокусом. Сегодняшний пустой день серию не обрывает."""
        days = self._active_days()
        today = today or date.today()
        d = today if today in days else today - timedelta(days=1)
        n = 0
        while d in days:
            n += 1
            d -= timedelta(days=1)
        return n

    def longest_streak(self) -> int:
        best = cur = 0
        prev = None
        for d in sorted(self._active_days()):
            cur = cur + 1 if prev is not None and (d - prev).days == 1 else 1
            best = max(best, cur)
            prev = d
        return best

    def goal_days(self, start: date, end: date) -> int:
        row = self.db.execute("SELECT COUNT(*) AS c FROM goal_hits WHERE day >= ? AND day < ?",
                              (start.isoformat(), end.isoformat())).fetchone()
        return row["c"]

    # ------------------------------------------------------------- цели
    def _check_goal(self, day: date) -> bool:
        """Фиксирует выполнение цели дня (один раз в день). True — выполнена только что."""
        goal = self.get_settings()["daily_goal_min"]
        if goal <= 0:
            return False
        if self.db.execute("SELECT 1 FROM goal_hits WHERE day=?", (day.isoformat(),)).fetchone():
            return False
        minutes = self.totals(day, day + timedelta(days=1))["minutes"]
        if minutes >= goal:
            self.db.execute("INSERT OR IGNORE INTO goal_hits(day) VALUES(?)", (day.isoformat(),))
            self.db.commit()
            return True
        return False

    def today_progress(self, today: date | None = None) -> dict:
        today = today or date.today()
        goal = self.get_settings()["daily_goal_min"]
        t = self.totals(today, today + timedelta(days=1))
        return {"minutes": t["minutes"], "pomodoros": t["pomodoros"], "goal": goal,
                "pct": (t["minutes"] / goal) if goal > 0 else 0.0}

    def weekly_challenge(self, today: date | None = None) -> dict:
        today = today or date.today()
        goal = self.get_settings()["weekly_goal_min"]
        start, end = period_range("week", today)
        fact = self.totals(start, end)["minutes"]
        last = self.totals(start - timedelta(days=7), start)["minutes"]
        days_left = (end - today).days  # включая сегодня
        done = goal > 0 and fact >= goal
        per_day = 0 if (done or goal <= 0) else math.ceil((goal - fact) / max(days_left, 1))
        return {"goal": goal, "fact": fact, "pct": (fact / goal) if goal > 0 else 0.0,
                "last_week": last, "delta": fact - last, "days_left": days_left,
                "done": done, "per_day_needed": per_day}

    # ------------------------------------------------------------- бюджет
    def budget_report(self, kind: str, anchor: date) -> dict:
        """План/факт по проектам на день или неделю."""
        if kind not in ("day", "week"):
            raise ValueError("Бюджет считается на день или неделю")
        start, end = period_range(kind, anchor)
        fact = {r["project_id"]: r["minutes"] for r in self.by_project(start, end)}
        settings = self.get_settings()
        rows, seen = [], set()
        for p in self.list_projects():
            budget = p["daily_budget_min"] if kind == "day" else p["weekly_budget_min"]
            f = fact.get(p["id"], 0)
            seen.add(p["id"])
            if budget > 0 or f > 0:
                rows.append(self._budget_row(p["id"], p["name"], p["color"], budget, f))
        for r in self.by_project(start, end):
            if r["project_id"] not in seen:
                rows.append(self._budget_row(r["project_id"], r["name"], r["color"], 0, r["minutes"]))
        total_budget = sum(r["budget"] for r in rows)
        total_fact = self.totals(start, end)["minutes"]
        goal = settings["daily_goal_min"] if kind == "day" else settings["weekly_goal_min"]
        return {"rows": rows, "total_budget": total_budget, "total_fact": total_fact,
                "goal": goal, "unallocated": goal - total_budget}

    @staticmethod
    def _budget_row(pid, name, color, budget, fact):
        return {"project_id": pid, "name": name, "color": color, "budget": budget,
                "fact": fact, "left": (budget - fact) if budget > 0 else None,
                "pct": (fact / budget) if budget > 0 else None}

    def auto_allocate_budgets(self, work_days=5) -> dict:
        """Делит цель дня между проектами пропорционально приоритету (3 : 2 : 1)."""
        goal = self.get_settings()["daily_goal_min"]
        projects = self.list_projects()
        if not projects or goal <= 0:
            return {}
        weights = {1: 3, 2: 2, 3: 1}
        total = sum(weights.get(p["priority"], 2) for p in projects)
        result = {}
        for p in projects:
            share = goal * weights.get(p["priority"], 2) / total
            daily = max(5, int(round(share / 5.0)) * 5)
            result[p["id"]] = (daily, daily * work_days)
            self.update_project(p["id"], daily_budget_min=daily,
                                weekly_budget_min=daily * work_days)
        return result

    # -------------------------------------------------------- геймификация
    def total_xp(self) -> int:
        r = self.db.execute(
            "SELECT COALESCE(SUM(duration_sec),0) AS s, "
            "COALESCE(SUM(CASE WHEN completed=1 AND manual=0 THEN 1 ELSE 0 END),0) AS c "
            "FROM sessions").fetchone()
        hits = self.db.execute("SELECT COUNT(*) AS c FROM goal_hits").fetchone()["c"]
        return (int(r["s"] // 60) * XP_PER_MINUTE + r["c"] * XP_PER_POMODORO
                + hits * XP_PER_GOAL_DAY)

    def _metrics(self) -> dict:
        r = self.db.execute(
            "SELECT COALESCE(SUM(duration_sec),0) AS s, "
            "COALESCE(SUM(CASE WHEN completed=1 AND manual=0 THEN 1 ELSE 0 END),0) AS c "
            "FROM sessions").fetchone()
        mx = self.db.execute(
            "SELECT COALESCE(MAX(s),0) AS m FROM (SELECT SUM(duration_sec) AS s FROM sessions "
            "GROUP BY substr(started_at,1,10))").fetchone()["m"]
        return {
            "pomodoros": r["c"],
            "minutes": int(r["s"] // 60),
            "best_streak": self.longest_streak(),
            "goal_hits": self.db.execute("SELECT COUNT(*) AS c FROM goal_hits").fetchone()["c"],
            "max_day": int(mx // 60),
        }

    def achievements(self) -> list[dict]:
        metrics = self._metrics()
        out = []
        for aid, title, desc, metric, target in ACHIEVEMENTS:
            value = metrics[metric]
            out.append({"id": aid, "title": title, "description": desc,
                        "value": min(value, target), "target": target,
                        "unlocked": value >= target})
        return out

    def _snapshot(self) -> dict:
        return {"xp": self.total_xp(),
                "unlocked": {a["id"] for a in self.achievements() if a["unlocked"]}}

    # -------------------------------------------- сообщество (офлайн-обмен)
    def my_card(self, today: date | None = None) -> dict:
        today = today or date.today()
        start, end = period_range("week", today)
        info = level_info(self.total_xp())
        return {"v": 1, "name": self.get_settings()["player_name"],
                "week": week_key(today),
                "minutes": self.totals(start, end)["minutes"],
                "xp": info["xp"], "level": info["level"],
                "streak": self.current_streak(today)}

    def export_card(self, today: date | None = None) -> str:
        raw = json.dumps(self.my_card(today), ensure_ascii=False, separators=(",", ":"))
        return CARD_PREFIX + base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")

    def import_card(self, code: str) -> str:
        """Добавляет/обновляет друга по коду. Возвращает его имя."""
        code = (code or "").strip()
        if not code.startswith(CARD_PREFIX):
            raise ValueError("Это не код карточки друга (должен начинаться с PT1:)")
        try:
            data = json.loads(base64.urlsafe_b64decode(code[len(CARD_PREFIX):].encode("ascii")).decode("utf-8"))
            name = re.sub(r"[\x00-\x1f]", "", str(data["name"])).strip()[:24]
            week = str(data["week"])
            numbers = {k: int(data[k]) for k in ("minutes", "xp", "level", "streak")}
        except Exception:
            raise ValueError("Не удалось прочитать код — скопируйте его целиком")
        if not name or not re.fullmatch(r"\d{4}-W\d{2}", week):
            raise ValueError("Код повреждён")
        for key, value in numbers.items():
            numbers[key] = max(0, min(value, 1_000_000))
        if name == self.get_settings()["player_name"]:
            raise ValueError("Это ваша собственная карточка (или у друга такое же имя)")
        self.db.execute(
            "INSERT INTO friends(name,week,minutes,xp,level,streak,imported_at) VALUES(?,?,?,?,?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET week=excluded.week, minutes=excluded.minutes, "
            "xp=excluded.xp, level=excluded.level, streak=excluded.streak, imported_at=excluded.imported_at",
            (name, week, numbers["minutes"], numbers["xp"], numbers["level"], numbers["streak"],
             datetime.now().isoformat(timespec="seconds")))
        self.db.commit()
        return name

    def delete_friend(self, name):
        self.db.execute("DELETE FROM friends WHERE name=?", (name,))
        self.db.commit()

    def leaderboard(self, today: date | None = None) -> list[dict]:
        today = today or date.today()
        me = self.my_card(today)
        entries = [{"name": me["name"], "minutes": me["minutes"], "xp": me["xp"],
                    "level": me["level"], "streak": me["streak"], "week": me["week"],
                    "is_you": True, "is_current": True}]
        for f in self.db.execute("SELECT * FROM friends"):
            entries.append({"name": f["name"], "minutes": f["minutes"], "xp": f["xp"],
                            "level": f["level"], "streak": f["streak"], "week": f["week"],
                            "is_you": False, "is_current": f["week"] == me["week"]})
        entries.sort(key=lambda e: (not e["is_current"], -e["minutes"], e["name"]))
        return entries

    # ------------------------------------------------------------- экспорт
    def export_csv(self, path) -> int:
        rows = self.db.execute(
            "SELECT s.started_at, COALESCE(p.name,'Без проекта') AS project, "
            "COALESCE(t.title,'') AS task, s.duration_sec, s.completed, s.manual "
            "FROM sessions s LEFT JOIN projects p ON p.id=s.project_id "
            "LEFT JOIN tasks t ON t.id=s.task_id ORDER BY s.started_at").fetchall()
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Дата", "Время", "Проект", "Задача", "Минуты", "Завершён", "Вручную"])
            for r in rows:
                d, t = r["started_at"].split("T")
                w.writerow([d, t, r["project"], r["task"],
                            str(round(r["duration_sec"] / 60, 1)).replace(".", ","),
                            "да" if r["completed"] else "нет", "да" if r["manual"] else "нет"])
        return len(rows)
