import sys
import tkinter as tk
from tkinter import messagebox
from core.database import init_db
import customtkinter as ctk
from ui.main_window import MainWindow
from core.license import LicenseManager
from core.pin_dialog import PinDialog
from config import logger


def _log_uncaught_exception(exc_type, exc_value, exc_traceback):
    logger.error("Необработанное исключение приложения",
                 exc_info=(exc_type, exc_value, exc_traceback))


def _show_database_error():
    try:
        root = tk.Tk()
        try:
            root.withdraw()
            messagebox.showerror("Oly", "Не удалось инициализировать базу данных. Проверьте права доступа и журнал Oly.", parent=root)
        finally:
            root.destroy()
    except tk.TclError:
        logger.exception("Не удалось показать ошибку запуска")


def main():
    if not init_db():
        _show_database_error()
        return 1
    ctk.set_appearance_mode("system")
    ctk.set_default_color_theme("blue")
    dialog = PinDialog(LicenseManager())
    dialog.report_callback_exception = _log_uncaught_exception
    try:
        dialog.mainloop()
        authorized = dialog.result
    finally:
        dialog.destroy()
    if not authorized:
        return 0
    app = MainWindow()
    app.report_callback_exception = _log_uncaught_exception
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.excepthook = _log_uncaught_exception
    sys.exit(main())
