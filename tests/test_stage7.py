"""Stage 7: meaningful gaps only; run via isolated run_baseline.py."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if (__name__ != "__main__" or not sys.flags.isolated or Path.cwd() != ROOT
        or ROOT.parent.name != "test_output" or ROOT.parent.parent.name != "tests"
        or not ROOT.name.startswith("oly-baseline-")
        or not (ROOT / ".oly-test-sandbox").is_file()
        or not {"core.database", "core.license", "core.activation"} <= sys.modules.keys()
        or "core.secrets" in sys.modules):
    raise SystemExit("REFUSED: run_baseline.py --stage7-core or --stage7-gui only")

import hashlib
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from threading import Barrier
from unittest.mock import Mock, call, patch

from core import alarms, database as db, activation, license as lic
from activation_fixture import fixture_key

GUI = sys.argv[1:] == ["--gui"]
sys.argv = [sys.argv[0]]


class IsolatedDB(unittest.TestCase):
    def setUp(self):
        path = ROOT / "data" / (self._testMethodName + ".db")
        p = patch.object(db, "DB_PATH", str(path))
        p.start()
        self.addCleanup(p.stop)
        self.assertTrue(db.init_db())

    def add_task(self, text, date="2028-01-31", importance=0, repeat="none",
                 category="work", time="none"):
        self.assertTrue(db.add_task(text, date, importance, repeat, category, time))
        return next(r[0] for r in db.get_tasks_by_date(date) if r[1] == text)


class CoreTests(IsolatedDB):
    def test_upcoming_filters_limits_and_completed_exclusion(self):
        self.add_task("normal", time="08:00")
        self.add_task("urgent home", importance=1, category="home", time="09:00")
        self.add_task("urgent work", importance=1, time="10:00")
        done = self.add_task("done", importance=1, time="07:00")
        self.assertTrue(db.update_task_status(done, 1))
        self.assertEqual([r[0] for r in db.get_upcoming_tasks(2)], ["normal", "urgent home"])
        self.assertEqual([r[0] for r in db.get_upcoming_tasks(10, "important")],
                         ["urgent home", "urgent work"])
        self.assertEqual([r[0] for r in db.get_upcoming_tasks(10, "work")],
                         ["normal", "urgent work"])
        self.assertEqual(db.get_upcoming_tasks(10, "absent"), [])
        self.assertEqual(db.get_upcoming_tasks(0), [])
        self.assertEqual(db.get_task_counts_for_month(2028, 1), {31: {"normal": 1, "urgent": 2}})

    def test_search_literal_and_completed_exclusion(self):
        self.add_task("План 100%_готов")
        self.add_task("План 100X готов", date="2028-02-01")
        done = self.add_task("План 100%_готов архив", date="2028-02-02")
        self.assertTrue(db.update_task_status(done, 1))
        self.assertEqual(db.search_tasks("%_ГОТОВ"), [("План 100%_готов", "2028-01-31", 0)])
        self.assertEqual(db.search_tasks("' OR 1=1 --"), [])
        self.assertEqual(len(db.get_tasks_by_date("2028-01-31")), 1)

    def test_migration_rollback_on_incompatible_subtasks(self):
        path = ROOT / "data" / "incompatible_subtasks.db"
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute("CREATE TABLE tasks(id INTEGER PRIMARY KEY, task_text TEXT, task_date TEXT, importance INTEGER, status INTEGER)")
            conn.execute("INSERT INTO tasks VALUES(1,'keep','2028-01-31',0,0)")
            conn.execute("CREATE TABLE subtasks(id INTEGER PRIMARY KEY, task_id INTEGER, subtask_text TEXT, status INTEGER)")
        with patch.object(db, "DB_PATH", str(path)):
            self.assertFalse(db.init_db())
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual([r[1] for r in conn.execute("PRAGMA table_info(tasks)")],
                             ["id", "task_text", "task_date", "importance", "status"])
            self.assertEqual(conn.execute("SELECT * FROM tasks").fetchall(),
                             [(1, "keep", "2028-01-31", 0, 0)])

    def test_concurrent_completion_creates_one_successor(self):
        task = self.add_task("repeat", repeat="daily", time="09:00")
        barrier = Barrier(2)
        def complete():
            barrier.wait(timeout=5)
            return db.complete_task(task)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(complete) for _ in range(2)]
            results = [f.result(timeout=15) for f in futures]
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(db.get_tasks_by_date("2028-01-31")[0][3], 1)
        self.assertEqual(len(db.get_tasks_by_date("2028-02-01")), 1)

    def test_date_overflow_and_invalid_move_preserve_original(self):
        task = self.add_task("last", date="9999-12-31", repeat="daily")
        original = db.get_tasks_by_date("9999-12-31")
        self.assertFalse(db.complete_task(task))
        self.assertFalse(db.update_task_date(task, "2026-02-30"))
        self.assertEqual(db.get_tasks_by_date("9999-12-31"), original)
        with closing(sqlite3.connect(db.DB_PATH)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 1)

    def test_connection_closed_on_success_and_failure(self):
        connect = sqlite3.connect
        opened = []
        def track(*args, **kwargs):
            conn = connect(*args, **kwargs)
            opened.append(conn)
            return conn
        with patch.object(db.sqlite3, "connect", side_effect=track):
            self.assertTrue(db.add_task("valid", "2028-01-31"))
            self.assertFalse(db.add_task(None, "2028-01-31"))
        self.assertEqual(len(opened), 2)
        for conn in opened:
            with self.assertRaises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")
        self.assertEqual(len(db.get_tasks_by_date("2028-01-31")), 1)

    def test_alarm_partial_delivery_then_retry(self):
        self.add_task("first", time="09:00")
        self.add_task("second", time="09:00")
        self.add_task("third", time="09:00")
        poller = alarms.AlarmPoller()
        notify = Mock(side_effect=[None, RuntimeError("simulated failure"), None, None])
        poller.poll(datetime(2028, 1, 31, 9, 0, 1), notify)
        poller.poll(datetime(2028, 1, 31, 9, 1, 1), notify)
        poller.poll(datetime(2028, 1, 31, 9, 1, 20), notify)
        self.assertEqual(notify.call_args_list, [
            call("first", 0, "work"), call("second", 0, "work"),
            call("second", 0, "work"), call("third", 0, "work")])

    def test_new_alarm_session_does_not_replay_past(self):
        self.add_task("past", time="08:59")
        self.add_task("current", time="09:00")
        notify = Mock()
        alarms.AlarmPoller().poll(datetime(2028, 1, 31, 9, 0, 30), notify)
        notify.assert_called_once_with("current", 0, "work")


class LicenseTests(unittest.TestCase):
    def setUp(self):
        folder = lic.LICENSE_DIR / self._testMethodName
        folder.mkdir()
        hwid = hashlib.sha256(b"oly-stage7-synthetic").hexdigest()
        self.key = fixture_key(hwid[:16])
        p = patch.multiple(lic, LICENSE_DIR=folder, LICENSE_FILE=folder / "license.dat",
                           ATTEMPTS_FILE=folder / "attempts.dat", get_hardware_id=lambda: hwid)
        p.start()
        self.addCleanup(p.stop)
        self.manager = lic.LicenseManager()
        self.assertTrue(self.manager.activate_first_run("1234", self.key))

    def test_active_pin_cannot_be_overwritten(self):
        previous = lic.LICENSE_FILE.read_bytes()
        self.assertFalse(self.manager.create_pin("5678"))
        self.assertFalse(self.manager.activate_first_run("5678", self.key))
        self.assertEqual(lic.LICENSE_FILE.read_bytes(), previous)
        self.assertTrue(lic.LicenseManager().verify_pin("1234"))

    def test_attempts_persist_across_restart_below_threshold(self):
        for _ in range(4):
            self.assertFalse(lic.LicenseManager().verify_pin("0000"))
        restarted = lic.LicenseManager()
        self.assertEqual(restarted.get_pin_status(), (4, None))
        self.assertFalse(restarted.verify_pin("0000"))
        self.assertTrue(lic.LicenseManager().is_blocked()[0])

    def test_correct_pin_denied_if_attempt_reset_fails(self):
        self.assertFalse(self.manager.verify_pin("0000"))
        previous = lic.ATTEMPTS_FILE.read_bytes()
        unlink = Path.unlink
        def deny(path, *args, **kwargs):
            if path == lic.ATTEMPTS_FILE:
                raise PermissionError("simulated denial")
            return unlink(path, *args, **kwargs)
        with patch.object(Path, "unlink", deny):
            self.assertFalse(self.manager.verify_pin("1234"))
        self.assertTrue(self.manager.is_blocked()[0])
        self.assertEqual(lic.ATTEMPTS_FILE.read_bytes(), previous)
        self.assertTrue(lic.LicenseManager().verify_pin("1234"))


class GuiTests(IsolatedDB):
    def test_startup_authentication_gate(self):
        import main
        for authorized in (False, True):
            with (
                self.subTest(authorized=authorized),
                patch.object(main, "init_db", return_value=True),
                patch.object(main, "LicenseManager"),
                patch.object(main, "PinDialog") as pin,
                patch.object(main, "MainWindow") as window,
                patch.object(main, "ctk"),
            ):
                pin.return_value.result = authorized
                self.assertEqual(main.main(), 0)
                pin.return_value.mainloop.assert_called_once()
                pin.return_value.destroy.assert_called_once()
                if authorized:
                    window.return_value.mainloop.assert_called_once()
                else:
                    window.assert_not_called()

    def test_real_task_form_persists_values_and_blank_is_ignored(self):
        from ui.task_window import TaskWindow
        from utils.tk_lifecycle import ManagedRoot
        root = ManagedRoot()
        errors = []
        root.report_callback_exception = lambda exc, value, trace: errors.append(str(value))
        root.tk.createcommand("bgerror", lambda message: errors.append(message))
        try:
            root.withdraw()
            window = TaskWindow(root, "2028-01-31")
            window.withdraw()
            window.task_entry.insert(0, "   ")
            window._save_task()
            self.assertEqual(db.get_tasks_by_date("2028-01-31"), [])
            window.task_entry.delete(0, "end")
            window.task_entry.insert(0, "Stage 7 task")
            window.important_var.set(True)
            window.repeat_menu.set(next(k for k, v in window.repeat_options.items() if v == "daily"))
            category = window.category_options["work"]
            window.category_menu.set(category[1] if isinstance(category, (tuple, list)) else category)
            window.time_enable_var.set(True)
            window.hour_menu.set("09")
            window.minute_menu.set("30")
            window._save_task()
            rows = db.get_tasks_by_date("2028-01-31")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][1:], ("Stage 7 task", 1, 0, "daily", "work", "09:30"))
            self.assertEqual(window.task_entry.get(), "")
            self.assertFalse(window.time_enable_var.get())
            window.destroy()
            root.after(350, root.quit)
            root.mainloop()
        finally:
            root.destroy()
        self.assertEqual(errors, [])

    def test_real_multiple_alerts_stop_sound_only_after_last(self):
        from ui.main_window import MainWindow
        # MainWindow imports DB functions from core.database; DB_PATH is isolated.
        root = MainWindow()
        errors = []
        root.report_callback_exception = lambda exc, value, trace: errors.append(str(value))
        root.tk.createcommand("bgerror", lambda message: errors.append(message))
        try:
            root.withdraw()
            with patch.object(root, "_start_alarm_sound") as start, patch.object(root, "_stop_alarm_sound") as stop:
                root._trigger_alarm_alert("first", 0, "work")
                root._trigger_alarm_alert("second", 1, "home")
                self.assertEqual(len(root._alert_windows), 2)
                self.assertEqual(start.call_count, 2)
                first, second = list(root._alert_windows)
                first.destroy()
                self.assertEqual(len(root._alert_windows), 1)
                stop.assert_not_called()
                second.destroy()
                self.assertEqual(len(root._alert_windows), 0)
                stop.assert_called_once()
                root.update()
        finally:
            root.destroy()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for cls in ((GuiTests,) if GUI else (CoreTests, LicenseTests)):
        suite.addTests(loader.loadTestsFromTestCase(cls))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() and not result.skipped else 1)
