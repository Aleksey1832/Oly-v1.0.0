"""Stage 8 UI02: global history and system theme; isolated runner only."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if (__name__ != "__main__" or not sys.flags.isolated or Path.cwd() != ROOT
        or ROOT.parent.name != "test_output" or ROOT.parent.parent.name != "tests"
        or not ROOT.name.startswith("oly-baseline-")
        or not (ROOT / ".oly-test-sandbox").is_file()
        or not {"core.database", "core.license", "core.activation"} <= sys.modules.keys()
        or "core.secrets" in sys.modules):
    raise SystemExit("REFUSED: run_baseline.py --ui02-core or --ui02-gui only")

import unittest
from unittest.mock import patch
from core import database as db

GUI = sys.argv[1:] == ["--gui"]
sys.argv = [sys.argv[0]]


class DataFixture(unittest.TestCase):
    def setUp(self):
        db_path = ROOT / "data" / (self._testMethodName + ".db")
        p = patch.object(db, "DB_PATH", str(db_path))
        p.start()
        self.addCleanup(p.stop)
        self.assertTrue(db.init_db())

    def add(self, text, day, done=False):
        self.assertTrue(db.add_task(text, day, 0, "none", "work", "none"))
        task_id = next(row[0] for row in db.get_tasks_by_date(day) if row[1] == text)
        if done:
            self.assertTrue(db.update_task_status(task_id, 1))
        return task_id


class CoreTests(DataFixture):
    def test_empty_history_and_only_active(self):
        self.assertEqual(db.get_completed_tasks(), [])
        self.add("active", "2026-01-01")
        self.assertEqual(db.get_completed_tasks(), [])

    def test_global_history_sorted_by_date_and_id(self):
        late = self.add("late", "2027-01-02", True)
        early = self.add("early first", "2025-12-31", True)
        second = self.add("early second", "2025-12-31", True)
        self.add("active", "2026-01-01")
        self.assertEqual(db.get_completed_tasks(), [
            (early, "early first", "2025-12-31"),
            (second, "early second", "2025-12-31"),
            (late, "late", "2027-01-02"),
        ])

    def test_restore_delete_and_complete_refresh(self):
        first = self.add("first", "2026-02-01", True)
        second = self.add("second", "2026-02-02", True)
        third = self.add("third", "2026-02-03")
        self.assertTrue(db.update_task_status(first, 0))
        self.assertTrue(db.delete_task(second))
        self.assertTrue(db.complete_task(third))
        self.assertEqual(db.get_completed_tasks(), [(third, "third", "2026-02-03")])
        self.assertEqual(db.get_tasks_by_date("2026-02-01")[0][3], 0)
        self.assertEqual(db.get_tasks_by_date("2026-02-02"), [])


class GuiTests(DataFixture):
    def test_global_history_in_any_day_and_restore(self):
        import customtkinter as ctk
        from ui.task_window import TaskWindow
        from utils.tk_lifecycle import ManagedRoot
        late = self.add("completed late", "2027-01-02", True)
        first = self.add("completed early", "2025-12-31", True)
        self.add("local active", "2026-01-01")
        self.add("other active", "2026-01-02")

        def history_labels(window):
            return [[w.cget("text") for w in card.winfo_children()
                     if isinstance(w, ctk.CTkLabel)]
                    for card in window.scroll_history.winfo_children()
                    if isinstance(card, ctk.CTkFrame)]

        def active_text(window):
            return [w.cget("text")
                    for card in window.scroll_active.winfo_children()
                    for row in card.winfo_children()
                    for w in row.winfo_children()
                    if isinstance(w, ctk.CTkLabel)]

        root = ManagedRoot()
        errors = []
        root.report_callback_exception = lambda exc, value, trace: errors.append(str(value))
        root.tk.createcommand("bgerror", lambda message: errors.append(message))
        root.withdraw()
        expected = [["✓ ", "2025-12-31", "completed early"], ["✓ ", "2027-01-02", "completed late"]]
        try:
            for day, active in [("2026-01-01", "local active"), ("2026-01-02", "other active")]:
                window = TaskWindow(root, day)
                window.withdraw()
                self.assertEqual(history_labels(window), expected)
                labels = active_text(window)
                self.assertIn(active, labels)
                self.assertNotIn("other active" if active == "local active" else "local active", labels)
                window.destroy()
            window = TaskWindow(root, "2026-01-01")
            window.withdraw()
            window._restore_task(first)
            self.assertEqual(history_labels(window), [expected[1]])
            self.assertNotIn("completed early", active_text(window))
            self.assertEqual(db.get_tasks_by_date("2025-12-31")[0][3], 0)
            window._delete_task(late)
            self.assertEqual(history_labels(window), [])
            window.destroy()
            root.after(350, root.quit)
            root.mainloop()
        finally:
            root.destroy()
        self.assertEqual(errors, [])

    def test_three_theme_modes_and_return_to_system(self):
        import customtkinter as ctk
        from ui.main_window import MainWindow
        ctk.set_appearance_mode("system")
        root = MainWindow()
        try:
            root.withdraw()
            self.assertEqual(root.theme_menu.get(), "System")
            self.assertEqual(root.theme_menu.cget("values"), ["System", "Light", "Dark"])
            handler = root.theme_menu.cget("command")
            handler("Dark")
            self.assertEqual(ctk.get_appearance_mode(), "Dark")
            handler("Light")
            self.assertEqual(ctk.get_appearance_mode(), "Light")
            with patch.object(ctk, "set_appearance_mode", wraps=ctk.set_appearance_mode) as set_mode:
                handler("System")
                set_mode.assert_called_once_with("system")
        finally:
            root.destroy()
            ctk.set_appearance_mode("system")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(GuiTests if GUI else CoreTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() and not result.skipped else 1)
