"""Тесты ядра. Запуск: python -m unittest -v test_core"""
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta

import pomodoro_core as core

TODAY = date(2026, 11, 28)  # суббота


def dt(day: date, hour=10, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute)


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.t = core.Tracker(":memory:")
        self.work = self.t.add_project("Работа", "#ff0000", 1, 60, 300)
        self.study = self.t.add_project("Учёба", "#0000ff", 2, 30, 150)

    def tearDown(self):
        self.t.close()

    # ---- периоды
    def test_period_range(self):
        self.assertEqual(core.period_range("day", TODAY), (TODAY, date(2026, 11, 29)))
        self.assertEqual(core.period_range("week", TODAY), (date(2026, 11, 23), date(2026, 11, 30)))
        self.assertEqual(core.period_range("month", TODAY), (date(2026, 11, 1), date(2026, 12, 1)))
        self.assertEqual(core.period_range("month", date(2026, 12, 15)), (date(2026, 12, 1), date(2027, 1, 1)))
        self.assertEqual(core.period_range("year", TODAY), (date(2026, 1, 1), date(2027, 1, 1)))
        with self.assertRaises(ValueError):
            core.period_range("decade", TODAY)

    def test_shift_period(self):
        self.assertEqual(core.shift_period("month", date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(core.shift_period("month", date(2026, 1, 15), -1), date(2025, 12, 15))
        self.assertEqual(core.shift_period("year", date(2024, 2, 29), 1), date(2025, 2, 28))
        self.assertEqual(core.shift_period("week", TODAY, -1), date(2026, 11, 21))

    def test_labels_and_format(self):
        self.assertEqual(core.period_label("day", TODAY), "28 ноября 2026")
        self.assertEqual(core.period_label("month", TODAY), "Ноябрь 2026")
        self.assertEqual(core.fmt_minutes(0), "0 мин")
        self.assertEqual(core.fmt_minutes(125), "2 ч 05 мин")
        self.assertEqual(core.fmt_minutes(120), "2 ч")
        self.assertEqual(core.week_key(TODAY), "2026-W48")

    # ---- проекты и задачи
    def test_projects(self):
        with self.assertRaises(ValueError):
            self.t.add_project(" Работа ")  # пробелы срезаются → дубликат
        with self.assertRaises(ValueError):
            self.t.add_project("   ")
        self.t.update_project(self.study, archived=1)
        names = [p["name"] for p in self.t.list_projects()]
        self.assertNotIn("Учёба", names)
        self.assertIn("Учёба", [p["name"] for p in self.t.list_projects(include_archived=True)])
        with self.assertRaises(KeyError):
            self.t.update_project(self.work, bogus=1)

    def test_priority_order(self):
        low = self.t.add_project("Хобби", priority=3)
        order = [p["id"] for p in self.t.list_projects()]
        self.assertEqual(order[0], self.work)
        self.assertEqual(order[-1], low)

    def test_tasks_progress(self):
        tid = self.t.add_task(self.work, "Отчёт", 1, 3)
        self.t.record_session(self.work, tid, dt(TODAY), 25 * 60)
        self.t.record_session(self.work, tid, dt(TODAY, 11), 10 * 60, completed=False)
        task = self.t.list_tasks(self.work)[0]
        self.assertEqual(task["done_pomodoros"], 1)  # неполный не считается помидором
        self.t.update_task(tid, done=1)
        self.assertEqual(self.t.list_tasks(self.work, include_done=False), [])

    # ---- сессии и статистика
    def _fill(self):
        self.t.record_session(self.work, None, dt(TODAY, 9), 25 * 60)
        self.t.record_session(self.work, None, dt(TODAY, 10), 25 * 60)
        self.t.record_session(self.study, None, dt(TODAY, 15), 20 * 60, completed=False)
        self.t.record_session(None, None, dt(TODAY - timedelta(days=2), 8), 25 * 60)
        self.t.add_manual(self.study, None, 30, TODAY - timedelta(days=10))

    def test_totals_and_by_project(self):
        self._fill()
        d0, d1 = core.period_range("day", TODAY)
        tot = self.t.totals(d0, d1)
        self.assertEqual((tot["minutes"], tot["pomodoros"], tot["sessions"]), (70, 2, 3))
        week = self.t.totals(*core.period_range("week", TODAY))
        self.assertEqual(week["minutes"], 95)
        self.assertEqual(week["active_days"], 2)
        self.assertEqual(self.t.totals(d0, d1, self.work)["minutes"], 50)
        self.assertEqual(self.t.totals(*core.period_range("week", TODAY), None)["minutes"], 25)
        rows = self.t.by_project(*core.period_range("week", TODAY))
        self.assertEqual([r["name"] for r in rows], ["Работа", "Без проекта", "Учёба"])
        self.assertEqual(rows[0]["minutes"], 50)
        # ручное время считается в минутах, но не в помидорах
        month = self.t.totals(*core.period_range("month", TODAY))
        self.assertEqual(month["minutes"], 125)
        self.assertEqual(month["pomodoros"], 3)

    def test_buckets(self):
        self._fill()
        labels, titles, vals = self.t.buckets("day", TODAY)
        self.assertEqual((len(labels), len(titles), len(vals)), (24, 24, 24))
        self.assertEqual(vals[9], 25)
        self.assertEqual(sum(vals), 70)
        labels, titles, vals = self.t.buckets("week", TODAY)
        self.assertEqual(len(vals), 7)
        self.assertEqual(vals[5], 70)  # суббота
        self.assertEqual(vals[3], 25)  # среда
        _, _, vals = self.t.buckets("month", TODAY)
        self.assertEqual(len(vals), 30)
        _, _, vals = self.t.buckets("year", TODAY)
        self.assertEqual(vals[10], 125)
        _, _, vals = self.t.buckets("week", TODAY, self.work)
        self.assertEqual(sum(vals), 50)

    def test_streaks(self):
        for i in range(3):
            self.t.record_session(self.work, None, dt(TODAY - timedelta(days=i)), 600)
        self.t.record_session(self.work, None, dt(TODAY - timedelta(days=10)), 600)
        self.assertEqual(self.t.current_streak(TODAY), 3)
        self.assertEqual(self.t.longest_streak(), 3)
        # сегодня ещё пусто — серия не обрывается
        self.assertEqual(self.t.current_streak(TODAY + timedelta(days=1)), 3)
        self.assertEqual(self.t.current_streak(TODAY + timedelta(days=2)), 0)

    # ---- цели, XP, уровни, достижения
    def test_goal_xp_level(self):
        self.t.set_settings({"daily_goal_min": 50})
        r1 = self.t.record_session(self.work, None, dt(TODAY, 9), 25 * 60)
        self.assertFalse(r1["goal_reached"])
        self.assertEqual(r1["xp_gained"], 25 + 5 + 0)
        self.assertIn("Первый помидор", r1["new_achievements"])
        r2 = self.t.record_session(self.work, None, dt(TODAY, 10), 25 * 60)
        self.assertTrue(r2["goal_reached"])
        self.assertEqual(r2["xp_gained"], 25 + 5 + 20)
        r3 = self.t.record_session(self.work, None, dt(TODAY, 11), 25 * 60)
        self.assertFalse(r3["goal_reached"])  # бонус только один раз в день
        # 75 минут + 3 помидора по 5 XP + бонус за цель дня 20 XP
        self.assertEqual(self.t.total_xp(), 75 + 3 * 5 + 20)
        self.assertEqual(self.t.goal_days(*core.period_range("month", TODAY)), 1)
        prog = self.t.today_progress(TODAY)
        self.assertEqual(prog["minutes"], 75)
        self.assertAlmostEqual(prog["pct"], 1.5)

    def test_levels(self):
        self.assertEqual(core.level_info(0)["level"], 1)
        self.assertEqual(core.level_info(99)["level"], 1)
        self.assertEqual(core.level_info(100)["level"], 2)
        self.assertEqual(core.level_info(300)["level"], 3)
        info = core.level_info(150)
        self.assertEqual((info["into"], info["need"]), (50, 200))
        self.assertEqual(core.title_for_level(1), "Семечко")
        self.assertEqual(core.title_for_level(6), "Зелёный помидорчик")
        self.assertEqual(core.title_for_level(99), "Легенда грядки")

    def test_level_up_reported(self):
        r = self.t.record_session(self.work, None, dt(TODAY), 120 * 60)  # 120 + 5 XP
        self.assertEqual((r["level_before"], r["level_after"]), (1, 2))

    def test_achievements(self):
        self.t.set_settings({"daily_goal_min": 0})
        for i in range(10):
            self.t.record_session(self.work, None, dt(TODAY - timedelta(days=i)), 25 * 60)
        got = {a["id"]: a for a in self.t.achievements()}
        self.assertTrue(got["first"]["unlocked"])
        self.assertTrue(got["p10"]["unlocked"])
        self.assertTrue(got["s7"]["unlocked"])
        self.assertFalse(got["s30"]["unlocked"])
        self.assertEqual(got["s30"]["value"], 10)
        self.assertFalse(got["g1"]["unlocked"])

    def test_weekly_challenge(self):
        self.t.set_settings({"weekly_goal_min": 300})
        self.t.record_session(self.work, None, dt(TODAY), 100 * 60)
        self.t.record_session(self.work, None, dt(TODAY - timedelta(days=7)), 60 * 60)
        wc = self.t.weekly_challenge(TODAY)
        self.assertEqual((wc["fact"], wc["last_week"], wc["delta"]), (100, 60, 40))
        self.assertEqual(wc["days_left"], 2)
        self.assertEqual(wc["per_day_needed"], 100)
        self.assertFalse(wc["done"])

    # ---- бюджет
    def test_budget_report(self):
        self.t.record_session(self.work, None, dt(TODAY), 75 * 60)
        self.t.record_session(None, None, dt(TODAY, 12), 10 * 60)
        rep = self.t.budget_report("day", TODAY)
        rows = {r["name"]: r for r in rep["rows"]}
        self.assertEqual(rows["Работа"]["budget"], 60)
        self.assertEqual(rows["Работа"]["left"], -15)
        self.assertAlmostEqual(rows["Работа"]["pct"], 1.25)
        self.assertEqual(rows["Учёба"]["fact"], 0)
        self.assertIsNone(rows["Без проекта"]["pct"])
        self.assertEqual(rep["total_budget"], 90)
        self.assertEqual(rep["total_fact"], 85)
        self.assertEqual(rep["unallocated"], 120 - 90)
        wk = self.t.budget_report("week", TODAY)
        self.assertEqual(wk["total_budget"], 450)
        with self.assertRaises(ValueError):
            self.t.budget_report("month", TODAY)

    def test_auto_allocate(self):
        self.t.set_settings({"daily_goal_min": 120})
        res = self.t.auto_allocate_budgets()
        # веса 3:2 → 72 и 48 минут → округление до 5: 70 и 50
        self.assertEqual(res[self.work], (70, 350))
        self.assertEqual(res[self.study], (50, 250))
        self.assertEqual(self.t.get_project(self.work)["daily_budget_min"], 70)

    # ---- настройки
    def test_settings(self):
        s = self.t.get_settings()
        self.assertEqual(s["focus_min"], 25)
        self.t.set_settings({"focus_min": 0, "long_every": 1, "player_name": "  Аня  ", "sound": 0})
        s = self.t.get_settings()
        self.assertEqual(s["focus_min"], 1)
        self.assertEqual(s["long_every"], 2)
        self.assertEqual(s["player_name"], "Аня")
        self.assertEqual(s["sound"], 0)
        self.assertEqual(s["theme"], "light")
        self.t.set_settings({"theme": "monokai-pro-very-long-" + "x" * 60})
        self.assertEqual(len(self.t.get_settings()["theme"]), 64)

    def test_seed_once(self):
        t = core.Tracker(":memory:")
        t.ensure_defaults()
        self.assertEqual(len(t.list_projects()), 3)
        for p in t.list_projects():
            t.update_project(p["id"], archived=1)
        t.ensure_defaults()
        self.assertEqual(len(t.list_projects()), 0)  # повторно не создаётся

    # ---- сообщество
    def test_cards_roundtrip(self):
        self.t.set_settings({"player_name": "Аня"})
        self.t.record_session(self.work, None, dt(TODAY), 90 * 60)
        code = self.t.export_card(TODAY)
        self.assertTrue(code.startswith("PT1:"))

        other = core.Tracker(":memory:")
        other.set_settings({"player_name": "Боря"})
        other.record_session(None, None, dt(TODAY), 30 * 60)
        self.assertEqual(other.import_card(code), "Аня")
        board = other.leaderboard(TODAY)
        self.assertEqual([e["name"] for e in board], ["Аня", "Боря"])
        self.assertTrue(board[1]["is_you"])
        self.assertEqual(board[0]["minutes"], 90)
        # повторный импорт обновляет, а не дублирует
        other.import_card(code)
        self.assertEqual(len(other.leaderboard(TODAY)), 2)
        # карточка с прошлой недели уходит вниз таблицы
        stale = other.leaderboard(TODAY + timedelta(days=7))
        self.assertTrue(stale[0]["is_you"])
        self.assertFalse(stale[1]["is_current"])
        other.delete_friend("Аня")
        self.assertEqual(len(other.leaderboard(TODAY)), 1)

    def test_cards_invalid(self):
        for bad in ("", "hello", "PT1:@@@", "PT1:" + "e30="):  # e30= → "{}"
            with self.assertRaises(ValueError):
                self.t.import_card(bad)
        self.t.set_settings({"player_name": "Аня"})
        with self.assertRaises(ValueError):
            self.t.import_card(self.t.export_card(TODAY))  # своя карточка

    # ---- экспорт
    def test_csv(self):
        self._fill()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "out.csv")
            self.assertEqual(self.t.export_csv(path), 5)
            with open(path, encoding="utf-8-sig") as f:
                text = f.read()
        self.assertIn("Дата;Время;Проект", text)
        self.assertIn("Без проекта", text)
        self.assertIn("25,0", text)

    def test_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "p.db")
            a = core.Tracker(path)
            pid = a.add_project("Диск")
            a.record_session(pid, None, dt(TODAY), 600)
            a.close()
            b = core.Tracker(path)
            self.assertEqual(b.list_projects()[0]["name"], "Диск")
            self.assertEqual(b.totals(*core.period_range("day", TODAY))["minutes"], 10)
            b.close()


if __name__ == "__main__":
    unittest.main()
