"""Stage 8 acceptance: isolated core and actual Windows GUI checks."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if (__name__ != "__main__" or not sys.flags.isolated or Path.cwd() != ROOT
        or ROOT.parent.name != "test_output" or ROOT.parent.parent.name != "tests"
        or not ROOT.name.startswith("oly-baseline-")
        or not (ROOT / ".oly-test-sandbox").is_file()
        or not {"core.database", "core.license", "core.activation"} <= sys.modules.keys()
        or "core.secrets" in sys.modules):
    raise SystemExit("REFUSED: run_baseline.py --stage8-core or --stage8-gui only")

import ast
from datetime import date, timedelta
import struct
import unittest
from unittest.mock import Mock, patch
import wave
from core import database as db
from utils.date_picker import DatePicker

GUI = sys.argv[1:] == ["--gui"]
sys.argv = [sys.argv[0]]

ICONS = set("attention calls finance happy health heavy home important mandetective meetings normal other plan rest search_find_lupa shop sport study time urgent work".split())


class CoreTests(unittest.TestCase):
    def test_default_and_iso_selection(self):
        self.assertEqual(DatePicker().get_date(), date.today().isoformat())
        picker = DatePicker(date(1, 1, 1))
        self.assertEqual(picker.get_date(), "0001-01-01")

    def test_leap_year_and_monday_first(self):
        picker = DatePicker(date(2028, 2, 1))
        weeks = picker.weeks()
        self.assertEqual(len(weeks), 6)
        self.assertTrue(all(len(week) == 7 for week in weeks))
        days = [d for week in weeks for d in week]
        self.assertEqual(days[0], date(2028, 1, 31))
        self.assertIn(date(2028, 2, 29), days)
        self.assertTrue(all(b - a == timedelta(days=1) for a, b in zip(days, days[1:])))
        self.assertTrue(picker.navigate(12))
        self.assertEqual(sum(d.month == 2 for week in picker.weeks() for d in week), 28)

    def test_navigation_cross_year_preserves_selection(self):
        picker = DatePicker(date(2026, 12, 31))
        self.assertTrue(picker.navigate(1))
        self.assertEqual((picker.year, picker.month), (2027, 1))
        self.assertEqual(picker.get_date(), "2026-12-31")
        self.assertTrue(picker.navigate(-12))
        self.assertEqual((picker.year, picker.month), (2026, 1))
        self.assertTrue(picker.navigate(-1))
        self.assertEqual((picker.year, picker.month), (2025, 12))
        picker.select(date(2026, 1, 1))
        self.assertEqual((picker.year, picker.month, picker.get_date()), (2026, 1, "2026-01-01"))

    def test_range_limits(self):
        first, last = DatePicker(date.min), DatePicker(date.max)
        self.assertFalse(first.navigate(-1))
        self.assertFalse(first.navigate(-12))
        self.assertFalse(last.navigate(1))
        self.assertFalse(last.navigate(12))
        self.assertEqual(first.weeks()[0][0], date.min)
        self.assertIn(date.max, sum(last.weeks(), ()))
        self.assertIn(None, sum(last.weeks(), ()))
        self.assertEqual(last.get_date(), "9999-12-31")

    def test_century_rules_and_grid_coverage(self):
        for year in (1900, 2000, 2024, 2028, 2100):
            for month in range(1, 13):
                picker = DatePicker(date(year, month, 1))
                days = sum(picker.weeks(), ())
                self.assertEqual(len(days), 42)
                self.assertEqual(days[0].weekday(), 0)
                self.assertTrue(all(b - a == timedelta(days=1) for a, b in zip(days, days[1:])))
                selected = [d for d in days if (d.year, d.month) == (year, month)]
                self.assertEqual(selected[0], date(year, month, 1))
                if month == 2:
                    self.assertEqual(len(selected), 29 if year in (2000, 2024, 2028) else 28)

    def test_runtime_imports_and_dependencies(self):
        forbidden = {"tkcalendar", "babel"}
        for path in [ROOT / "main.py", ROOT / "config.py",
                     *(p for directory in ("core", "ui", "utils") for p in (ROOT / directory).glob("*.py"))]:
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
                names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                         else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
                self.assertFalse({name.split(".")[0] for name in names} & forbidden, str(path))
        names = {line.split("==")[0] for line in (ROOT / "requirements.txt").read_text().splitlines()
                 if line and not line.startswith("#")}
        self.assertEqual(names, {"customtkinter", "Pillow", "darkdetect", "packaging", "cryptography", "cffi", "pycparser"})
        self.assertIn("/assets/", (ROOT / ".gitignore").read_text().splitlines())

    def test_required_assets_only(self):
        icons = ROOT / "assets/icons"
        self.assertEqual({p.name for p in icons.iterdir() if p.is_file()},
                         {name + ".png" for name in ICONS} | {"oly_logo.ico"})
        self.assertEqual({p.name for p in (ROOT / "assets/sounds").iterdir() if p.is_file()},
                         {"pyk-toon-n-n.wav"})
        self.assertTrue((ROOT / "assets/fonts/fontawesome-webfont.ttf").is_file())
        notice = (ROOT / "licenses/FontAwesome-OFL-1.1.txt").read_text(encoding="utf-8")
        self.assertIn("Copyright Dave Gandy 2016", notice)
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", notice)

    def test_wav_valid_smooth_loop(self):
        with wave.open(str(ROOT / "assets/sounds/pyk-toon-n-n.wav"), "rb") as sound:
            self.assertEqual((sound.getnchannels(), sound.getsampwidth(), sound.getframerate(),
                              sound.getcomptype()), (1, 2, 22050, "NONE"))
            self.assertEqual(sound.getnframes(), 33075)
            samples = struct.unpack("<" + "h" * sound.getnframes(), sound.readframes(sound.getnframes()))
        self.assertEqual(samples[0], 0)
        self.assertTrue(all(x == 0 for x in samples[-2205:]))
        self.assertGreater(max(abs(x) for x in samples), 4000)
        self.assertLess(max(abs(x) for x in samples), 10000)


class GuiTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        import customtkinter as ctk
        from utils.tk_lifecycle import ManagedRoot
        self.tk = tk
        self.ctk = ctk
        self.root = ManagedRoot()
        self.errors = []
        self.root.report_callback_exception = lambda exc, value, trace: self.errors.append(str(value))
        self.root.tk.createcommand("bgerror", lambda message: self.errors.append(message))
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.addCleanup(lambda: self.assertEqual(self.errors, []))

    def test_date_picker_controls_both_themes(self):
        from ui.move_calendar import MoveCalendar
        from ui.styles import BUTTON_FG, CALENDAR_WEEKEND_FG
        from utils.helpers import resolve_ctk_color
        previous = self.ctk.get_appearance_mode()
        try:
            for theme in ("Light", "Dark"):
                self.ctk.set_appearance_mode(theme)
                picker = MoveCalendar(self.root, date(2028, 2, 1))
                picker.pack()
                self.root.update_idletasks()
                days = sum(picker.model.weeks(), ())
                self.assertEqual(len(picker._day_buttons), 42)
                self.assertEqual(picker._day_buttons[days.index(date(2028, 2, 1))].cget("bg"),
                                 resolve_ctk_color(BUTTON_FG))
                self.assertEqual(picker._day_buttons[days.index(date(2028, 2, 5))].cget("fg"),
                                 resolve_ctk_color(CALENDAR_WEEKEND_FG))
                picker._day_buttons[days.index(date(2028, 2, 29))].invoke()
                self.assertEqual(picker.get_date(), "2028-02-29")
                picker._nav_buttons[1].invoke()
                self.assertEqual(picker.model.month, 3)
                self.assertEqual(picker.get_date(), "2028-02-29")
                picker._nav_buttons[12].invoke()
                self.assertEqual(picker.model.year, 2029)
                days = sum(picker.model.weeks(), ())
                picker._day_buttons[days.index(date(2029, 2, 26))].invoke()
                self.assertEqual(picker.get_date(), "2029-02-26")
                self.assertEqual(picker.model.month, 2)
                picker.destroy()
                self.root.update_idletasks()
        finally:
            self.ctk.set_appearance_mode(previous)

    def test_move_confirm_and_failure_keep_original(self):
        from ui.task_window import TaskWindow
        from ui.move_calendar import MoveCalendar
        with patch.object(db, "DB_PATH", str(ROOT / "data/move_stage8.db")):
            self.assertTrue(db.init_db())
            self.assertTrue(db.add_task("move-stage8", "2028-01-31", 1, "none", "work", "09:30"))
            task_id = db.get_tasks_by_date("2028-01-31")[0][0]
            window = TaskWindow(self.root, "2028-01-31")
            window.withdraw()
            btn = Mock()
            btn.winfo_rootx.return_value = 100
            btn.winfo_rooty.return_value = 100
            btn.winfo_height.return_value = 30
            original_binding = self.tk.Misc.bind(window, "<Button-1>")
            try:
                before = set(window.winfo_children())
                window._open_custom_move_calendar(task_id, btn)
                popup, = [w for w in window.winfo_children() if w not in before and isinstance(w, self.tk.Toplevel)]
                inner = popup.winfo_children()[0]
                picker = next(w for w in inner.winfo_children() if isinstance(w, MoveCalendar))
                confirm = next(w for w in inner.winfo_children() if isinstance(w, self.ctk.CTkButton))
                picker.model.select(date(2028, 2, 29))
                picker._render()
                with patch("ui.task_window.update_task_date", return_value=False), patch.object(window, "_save_error") as error:
                    confirm.invoke()
                    error.assert_called_once()
                    self.assertTrue(popup.winfo_exists())
                    self.assertEqual(len(db.get_tasks_by_date("2028-01-31")), 1)
                confirm.invoke()
                self.assertFalse(popup.winfo_exists())
                self.assertEqual(db.get_tasks_by_date("2028-01-31"), [])
                self.assertEqual(db.get_tasks_by_date("2028-02-29")[0][1:],
                                 ("move-stage8", 1, 0, "none", "work", "09:30"))
                self.assertEqual(self.tk.Misc.bind(window, "<Button-1>"), original_binding)
            finally:
                window.destroy()
                self.root.after(350, self.root.quit)
                self.root.mainloop()

    def test_popup_destroy_cleanup_repeated(self):
        from ui.task_window import TaskWindow
        self.assertTrue(db.init_db())
        window = TaskWindow(self.root, "2028-01-31")
        window.withdraw()
        btn = Mock()
        btn.winfo_rootx.return_value = 100
        btn.winfo_rooty.return_value = 100
        btn.winfo_height.return_value = 30
        original = self.tk.Misc.bind(window, "<Button-1>")
        try:
            for _ in range(2):
                previous = set(window.winfo_children())
                window._open_custom_move_calendar(1, btn)
                popup, = [w for w in window.winfo_children() if w not in previous and isinstance(w, self.tk.Toplevel)]
                self.assertNotEqual(self.tk.Misc.bind(window, "<Button-1>"), original)
                self.assertTrue(popup.bind("<Escape>"))
                popup.destroy()
                self.assertEqual(self.tk.Misc.bind(window, "<Button-1>"), original)
        finally:
            window.destroy()
            self.root.after(350, self.root.quit)
            self.root.mainloop()

    def test_alarm_requests_new_wav_and_stops(self):
        import ui.main_window as mw
        import winsound
        with patch.object(winsound, "PlaySound") as play:
            mw.MainWindow._start_alarm_sound(Mock())
            args = play.call_args.args
            self.assertEqual(Path(args[0]).resolve(), ROOT / "assets/sounds/pyk-toon-n-n.wav")
            self.assertEqual(args[1], winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
            mw.MainWindow._stop_alarm_sound(Mock())
            play.assert_called_with(None, 0)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(GuiTests if GUI else CoreTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() and not result.skipped else 1)
