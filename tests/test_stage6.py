"""Regression of F01–F11 (F05 deferred), via run_baseline.py --functional only."""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parent
if (__name__ != "__main__" or not sys.flags.isolated or Path.cwd() != ROOT
        or ROOT.parent.name != "test_output" or ROOT.parent.parent.name != "tests"
        or not ROOT.name.startswith("oly-baseline-")
        or not (ROOT / ".oly-test-sandbox").is_file()
        or "core.database" not in sys.modules or "core.secrets" in sys.modules):
    raise SystemExit("REFUSED: run_baseline.py --functional only")

import sqlite3
import unittest
from contextlib import closing
from datetime import datetime
from unittest.mock import patch, Mock
import tkinter as tk
import customtkinter as ctk
from utils.helpers import IconManager
from core import database as db, alarms
from ui.task_window import TaskWindow
from ui import main_window
from utils.tk_lifecycle import ManagedRoot, ManagedToplevel, cancel_pending_callbacks
from customtkinter.windows.widgets.appearance_mode.appearance_mode_tracker import AppearanceModeTracker
from customtkinter.windows.widgets.scaling.scaling_tracker import ScalingTracker
import main

class Stage6(unittest.TestCase):
    def setUp(self):
        path = ROOT / "data" / (self._testMethodName + ".db")
        self.patcher = patch.object(db, "DB_PATH", str(path))
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.assertTrue(db.init_db())

    def task(self, date="2026-01-31", repeat="none", time="09:30"):
        self.assertTrue(db.add_task("task", date, 1, repeat, "work", time))
        return db.get_tasks_by_date(date)[-1][0]

    def test_f01_cascade_and_orphan_insert(self):
        a = self.task()
        # Separate dates give deterministic IDs.
        b = self.task("2026-02-01")
        self.assertTrue(db.add_subtask(a, "one"))
        self.assertTrue(db.add_subtask(b, "keep"))
        self.assertFalse(db.add_subtask(999999, "orphan"))
        self.assertTrue(db.delete_task(a))
        self.assertEqual(db.get_subtasks_by_task_id(a), [])
        self.assertEqual(len(db.get_subtasks_by_task_id(b)), 1)
        with closing(sqlite3.connect(db.DB_PATH)) as conn:
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_f01_legacy_orphan_cleanup(self):
        a = self.task()
        self.assertTrue(db.add_subtask(a, "keep"))
        with closing(sqlite3.connect(db.DB_PATH)) as conn, conn:
            conn.execute("INSERT INTO subtasks(task_id,subtask_text) VALUES(999,'old orphan')")
        self.assertTrue(db.init_db())
        self.assertEqual(len(db.get_subtasks_by_task_id(a)), 1)
        self.assertEqual(db.get_subtasks_by_task_id(999), [])

    def test_f02_daily_weekly_monthly(self):
        for date, repeat, next_date in [
            ("2026-01-31", "daily", "2026-02-01"),
            ("2026-03-01", "weekly", "2026-03-08"),
            ("2028-01-31", "monthly", "2028-02-29"),
            ("2026-12-31", "monthly", "2027-01-31"),
        ]:
            with self.subTest(repeat=repeat,date=date):
                task_id = self.task(date, repeat)
                self.assertTrue(db.complete_task(task_id))
                self.assertEqual(db.get_tasks_by_date(date)[0][3], 1)
                self.assertEqual(db.get_tasks_by_date(next_date)[0][1:],
                                 ("task", 1, 0, repeat, "work", "09:30"))
                self.assertFalse(db.complete_task(task_id))
                self.assertEqual(len(db.get_tasks_by_date(next_date)), 1)

    def test_f03_insert_failure_rolls_back(self):
        task_id = self.task(repeat="daily")
        with closing(sqlite3.connect(db.DB_PATH)) as conn, conn:
            conn.execute("CREATE TRIGGER reject_insert BEFORE INSERT ON tasks BEGIN SELECT RAISE(ABORT,'test'); END")
        self.assertFalse(db.complete_task(task_id))
        self.assertEqual(db.get_tasks_by_date("2026-01-31")[0][3], 0)
        self.assertEqual(db.get_tasks_by_date("2026-02-01"), [])

    def test_f03_ignored_insert_does_not_complete(self):
        task_id = self.task(repeat="daily")
        with closing(sqlite3.connect(db.DB_PATH)) as conn, conn:
            conn.execute("CREATE TRIGGER ignore_insert BEFORE INSERT ON tasks BEGIN SELECT RAISE(IGNORE); END")
        self.assertFalse(db.complete_task(task_id))
        self.assertEqual(db.get_tasks_by_date("2026-01-31")[0][3], 0)
        self.assertEqual(db.get_tasks_by_date("2026-02-01"), [])

    def test_f03_update_failure_rolls_back_insert(self):
        task_id = self.task(repeat="daily")
        with closing(sqlite3.connect(db.DB_PATH)) as conn, conn:
            conn.execute("CREATE TRIGGER reject_update BEFORE UPDATE ON tasks BEGIN SELECT RAISE(ABORT,'test'); END")
        self.assertFalse(db.complete_task(task_id))
        self.assertEqual(db.get_tasks_by_date("2026-01-31")[0][3], 0)
        self.assertEqual(db.get_tasks_by_date("2026-02-01"), [])

    def test_f03_nonrecurring(self):
        task_id = self.task()
        self.assertTrue(db.complete_task(task_id))
        self.assertEqual(db.get_tasks_by_date("2026-01-31")[0][3], 1)
        self.assertEqual(db.get_tasks_by_date("2026-02-01"), [])

    def test_f03_invalid_repeat_does_not_complete(self):
        task_id = self.task(repeat="invalid")
        self.assertFalse(db.complete_task(task_id))
        self.assertEqual(db.get_tasks_by_date("2026-01-31")[0][3], 0)

    def test_f04_poll_skipped_seconds_and_minutes(self):
        self.task("2026-01-31", time="23:59")
        self.task("2026-02-01", time="00:00")
        self.task("2026-02-01", time="00:01")
        poller = alarms.AlarmPoller()
        notify = Mock()
        poller.poll(datetime(2026,1,31,23,59,17), notify)
        poller.poll(datetime(2026,1,31,23,59,30), notify)
        self.assertEqual(notify.call_count,1)
        poller.poll(datetime(2026,2,1,0,1,12), notify)
        self.assertEqual(notify.call_count,3)
        poller.poll(datetime(2026,2,1,0,0,20), notify)
        poller.poll(datetime(2026,2,1,0,1,20), notify)
        self.assertEqual(notify.call_count,3)

    def test_f04_task_added_after_first_poll(self):
        poller=alarms.AlarmPoller(); notify=Mock()
        poller.poll(datetime(2026,1,31,9,30,1),notify)
        self.task()
        poller.poll(datetime(2026,1,31,9,30,12),notify)
        self.assertEqual(notify.call_count,1)
        self.task()
        poller.poll(datetime(2026,1,31,9,31,1),notify)
        self.assertEqual(notify.call_count,2)

    def test_f04_retry_database_failure(self):
        now=datetime(2026,1,31,9,30,20)
        self.task()
        poller=alarms.AlarmPoller(); notify=Mock()
        with patch.object(alarms,"get_due_alarms",return_value=None):
            poller.poll(now,notify)
        poller.poll(datetime(2026,1,31,9,31,20),notify)
        self.assertEqual(notify.call_count,1)

    def test_f04_retry_notification_failure(self):
        self.task()
        now=datetime(2026,1,31,9,30,20)
        poller=alarms.AlarmPoller(); notify=Mock(side_effect=RuntimeError("test"))
        poller.poll(now,notify)
        notify.side_effect=None
        poller.poll(now,notify)
        poller.poll(now,notify)
        self.assertEqual(notify.call_count,2)

    def test_f04_no_completed_future_or_untimed_alarms(self):
        a=self.task(time="09:00")
        self.assertTrue(db.update_task_status(a,1))
        self.task(time="09:31")
        self.task(time="none")
        self.assertEqual(db.get_due_alarms(datetime(2026,1,31,9),datetime(2026,1,31,9,30)),[])

    def test_f06_add_task_failure_preserves_form(self):
        obj=Mock()
        obj.task_entry.get.return_value="text"
        obj.important_var.get.return_value=True
        obj.repeat_menu.get.return_value="Каждый день"
        obj.repeat_options={"Каждый день":"daily"}
        obj.category_menu.get.return_value="Работа"
        obj.category_options={"work":"Работа"}
        obj.time_enable_var.get.return_value=True
        obj.hour_menu.get.return_value="09"
        obj.minute_menu.get.return_value="30"
        obj.date_string="2026-01-31"
        with patch("ui.task_window.add_task",return_value=False) as insert:
            TaskWindow._save_task(obj)
        insert.assert_called_once_with("text","2026-01-31",1,"daily","work","09:30")
        obj._save_error.assert_called_once()
        obj.task_entry.delete.assert_not_called()
        obj.repeat_menu.set.assert_not_called()
        obj.category_menu.set.assert_not_called()
        obj._load_tasks.assert_not_called()

    def test_f06_delete_restore_failures(self):
        obj=Mock()
        with patch("ui.task_window.delete_task",return_value=False), patch("ui.task_window.update_task_status",return_value=False):
            TaskWindow._delete_task(obj,1)
            TaskWindow._restore_task(obj,1)
        self.assertEqual(obj._save_error.call_count,2)
        obj._load_tasks.assert_not_called()

    def test_f06_add_subtask_failure_preserves_form(self):
        obj=Mock(); obj._commit_subtask_text.side_effect=lambda *args: TaskWindow._commit_subtask_text(obj,*args)
        entry=Mock(); entry.get.return_value="text"
        with patch("ui.task_window.add_subtask", return_value=False):
            TaskWindow._add_subtask_keep_open(obj,entry,1,Mock())
            TaskWindow._save_and_close_subtask(obj,entry,1)
        self.assertEqual(obj._save_error.call_count,2)
        obj._load_subtasks_container.assert_not_called()
        obj._clear_active_panel.assert_not_called()
        entry.delete.assert_not_called()

    def test_f06_edit_subtask_failure_preserves_form(self):
        obj=Mock(); obj._editing_subtask_id=1
        entry=Mock(); entry.get.return_value="new text"
        with patch("ui.task_window.update_subtask_text",return_value=False):
            TaskWindow._save_subtask_edit(obj,entry,1,Mock(),1)
        self.assertEqual(obj._editing_subtask_id,1)
        obj._save_error.assert_called_once()
        obj._load_subtasks_container.assert_not_called()

    def test_f06_toggle_failure_reverts_checkbox(self):
        obj=Mock(); cb=Mock(); cb.get.return_value=1
        with patch("ui.task_window.get_subtasks_by_task_id",return_value=[(1,"text",0)]), patch("ui.task_window.update_subtask_status",return_value=False):
            TaskWindow._toggle_subtask(obj,1,Mock(),1,cb)
        cb.deselect.assert_called_once()
        obj._save_error.assert_called_once()
        obj._load_subtasks_container.assert_not_called()

    def test_f06_complete_failure_no_toast(self):
        obj=Mock()
        with patch("ui.task_window.complete_task",return_value=False):
            TaskWindow._mark_as_done(obj,1)
        obj._save_error.assert_called_once()
        obj._show_toast.assert_not_called()
        obj._load_tasks.assert_not_called()

    def test_f06_move_failure(self):
        obj=Mock(); obj.date_string="2026-01-31"
        with patch("ui.task_window.update_task_date",return_value=False) as update:
            TaskWindow._execute_task_move(obj,1,7)
        update.assert_called_once_with(1,"2026-02-07")
        obj._save_error.assert_called_once()
        obj._load_tasks.assert_not_called()

    def test_f07_init_failure_stops_startup(self):
        with patch.object(main,"init_db",return_value=False), patch.object(main,"_show_database_error") as error, patch.object(main,"PinDialog") as pin:
            self.assertEqual(main.main(),1)
        error.assert_called_once(); pin.assert_not_called()

    def test_f07_bad_database_path(self):
        with patch.object(db,"DB_PATH",str(ROOT/"missing-parent"/"test.db")):
            self.assertFalse(db.init_db())

    def test_f07_incompatible_schema_fails(self):
        path=ROOT/"data/incompatible.db"
        with closing(sqlite3.connect(path)) as conn,conn:
            conn.execute("CREATE TABLE tasks(id INTEGER PRIMARY KEY)")
        with patch.object(db,"DB_PATH",str(path)):
            self.assertFalse(db.init_db())
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual([row[1] for row in conn.execute("PRAGMA table_info(tasks)")], ["id"])

    def test_f07_legacy_columns(self):
        path=ROOT/"data/legacy.db"
        with closing(sqlite3.connect(path)) as conn,conn:
            conn.execute("CREATE TABLE tasks(id INTEGER PRIMARY KEY, task_text TEXT NOT NULL,task_date TEXT NOT NULL,importance INTEGER DEFAULT 0,status INTEGER DEFAULT 0)")
            conn.execute("INSERT INTO tasks VALUES(1,'old','2026-01-31',0,0)")
        with patch.object(db,"DB_PATH",str(path)):
            self.assertTrue(db.init_db())
            self.assertTrue(db.init_db())
            self.assertEqual(db.get_tasks_by_date("2026-01-31")[0][1:],("old",0,0,"none","none","none"))

    def test_f08_no_winsound(self):
        obj=Mock()
        with patch.object(main_window,"winsound",None):
            main_window.MainWindow._start_alarm_sound(obj)
            main_window.MainWindow._stop_alarm_sound(obj)
        obj.bell.assert_called_once()

    def test_f08_windows_audio_failure(self):
        obj=Mock()
        fake=Mock(SND_FILENAME=1,SND_ASYNC=2,SND_LOOP=4)
        fake.PlaySound.side_effect=RuntimeError("test")
        with patch.object(main_window,"winsound",fake):
            main_window.MainWindow._start_alarm_sound(obj)
            main_window.MainWindow._stop_alarm_sound(obj)
        obj.bell.assert_called_once()
        self.assertEqual(fake.PlaySound.call_count,2)

    def test_f09_tcl_timer_cancellation(self):
        interpreter=tk.Tcl()
        callback=Mock()
        timer=interpreter.after(0,callback)
        cancel_pending_callbacks(interpreter,whole_root=True)
        self.assertNotIn(timer,interpreter.tk.splitlist(interpreter.tk.call("after","info")))
        interpreter.eval("update")
        callback.assert_not_called()

    def test_f09_owned_timers_only(self):
        interpreter=tk.Tcl()
        a=Mock(); b=Mock()
        timer_a=interpreter.after(0,a)
        timer_b=interpreter.after(0,b)
        fake=Mock(tk=interpreter.tk)
        fake._tclCommands=[interpreter.tk.splitlist(interpreter.tk.call("after","info",timer_a))[0]]
        fake.winfo_children.return_value=[]
        cancel_pending_callbacks(fake)
        self.assertIn(timer_b,interpreter.tk.splitlist(interpreter.tk.call("after","info")))
        interpreter.eval("update")
        a.assert_not_called(); b.assert_called_once()

    @unittest.skipUnless(sys.platform=="win32", "Real GUI Windows control required")
    def test_f09_real_root_and_toplevel_lifecycle(self):
        errors=[]
        for _ in range(2):
            window=ManagedRoot()
            window.withdraw()
            window.tk.createcommand("bgerror", lambda message: errors.append(message))
            child=ManagedToplevel(window)
            child.after(10,lambda: errors.append("destroyed-child callback ran"))
            child.destroy()
            window.after(50,window.quit)
            window.mainloop()
            window.destroy()
            self.assertFalse(AppearanceModeTracker.update_loop_running)
            self.assertFalse(ScalingTracker.update_loop_running)
        self.assertEqual(errors,[])

    @unittest.skipUnless(sys.platform=="win32", "Real GUI Windows control required")
    def test_f09_real_application_window_cycle(self):
        errors=[]
        self.task()
        window=main_window.MainWindow()
        window.report_callback_exception=lambda exc, value, trace: errors.append(str(value))
        window.tk.createcommand("bgerror", lambda message: errors.append(message))
        try:
            window.withdraw()
            for _ in range(2):
                window.open_task_window("2026-01-31")
                child=window.task_win
                child.destroy()  # close before delayed icon/focus callbacks
                window.after(350,window.quit)
                window.mainloop()
        finally:
            window.destroy()
        self.assertEqual(errors,[])

    def test_f09_icon_cache_root_scope(self):
        first, second = Mock(), Mock()
        with patch.object(tk, "_default_root", first):
            icon = IconManager.get_icon("work")
            self.assertIs(icon, IconManager.get_icon("work"))
        with patch.object(tk, "_default_root", second):
            new_icon = IconManager.get_icon("work")
            self.assertIsNot(icon, new_icon)
            self.assertIs(new_icon, IconManager.get_icon("work"))

    @unittest.skipUnless(sys.platform=="win32", "Real GUI Windows control required")
    def test_f09_real_icon_cache_across_roots(self):
        previous = None
        for _ in range(2):
            root = ManagedRoot()
            try:
                root.withdraw()
                icon = IconManager.get_icon("work")
                self.assertIsNot(icon, previous)
                label = ctk.CTkLabel(root, image=icon, text="")
                label.pack()
                root.update_idletasks()
                previous = icon
            finally:
                root.destroy()

    @unittest.skipUnless(sys.platform=="win32", "Real GUI Windows control required")
    def test_f10_real_calendar_binding_cleanup(self):
        self.task()
        root=ManagedRoot()
        root.withdraw()
        try:
            window=TaskWindow(root,"2026-01-31")
            before=tk.Misc.bind(window,"<Button-1>")
            btn=Mock()
            btn.winfo_rootx.return_value=100
            btn.winfo_rooty.return_value=100
            btn.winfo_height.return_value=30
            for _ in range(2):
                previous=set(window.winfo_children())
                window._open_custom_move_calendar(1,btn)
                popups=[w for w in window.winfo_children() if w not in previous and isinstance(w,tk.Toplevel)]
                self.assertEqual(len(popups),1)
                self.assertNotEqual(tk.Misc.bind(window,"<Button-1>"),before)
                popups[0].destroy()
                self.assertEqual(tk.Misc.bind(window,"<Button-1>"),before)
        finally:
            root.destroy()

    def test_f11_missing_rows_false(self):
        for call,args in [(db.update_task_status,(999,1)),(db.update_task_text,(999,"x")),
                          (db.update_task_date,(999,"2026-01-01")),(db.delete_task,(999,)),
                          (db.update_subtask_status,(999,1)),(db.update_subtask_text,(999,"x")),
                          (db.delete_subtask,(999,)),(db.complete_task,(999,))]:
            with self.subTest(method=call.__name__):
                self.assertFalse(call(*args))

    def test_f11_date_update(self):
        task_id=self.task()
        self.assertTrue(db.update_task_date(task_id,"2026-02-05"))
        self.assertEqual(db.get_tasks_by_date("2026-01-31"),[])
        self.assertEqual(db.get_tasks_by_date("2026-02-05")[0][0],task_id)

if __name__=="__main__":
    unittest.main(verbosity=2)
