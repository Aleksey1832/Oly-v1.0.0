"""Жизненный цикл Tk/CustomTkinter 5.2.x; не выполняет ожидающие callbacks при закрытии."""
import tkinter as tk
import customtkinter as ctk
from customtkinter.windows.widgets.appearance_mode.appearance_mode_tracker import AppearanceModeTracker
from customtkinter.windows.widgets.scaling.scaling_tracker import ScalingTracker
from config import logger


def cancel_pending_callbacks(widget, *, whole_root=False):
    """Отменяет только callbacks удаляемой ветки или всего закрываемого root.

    Tcl after cancel не удаляет зарегистрированное Python-имя: Tkinter удалит
    его сам при destroy, из правильного владельца.
    """
    try:
        commands = set()
        if not whole_root:
            stack = [widget]
            while stack:
                child = stack.pop()
                commands.update(getattr(child, "_tclCommands", None) or ())
                stack.extend(child.winfo_children())
        for timer in widget.tk.splitlist(widget.tk.call("after", "info")):
            script = widget.tk.splitlist(widget.tk.call("after", "info", timer))[0]
            if whole_root or (widget.tk.splitlist(script) and
                              widget.tk.splitlist(script)[0] in commands):
                widget.tk.call("after", "cancel", timer)
    except tk.TclError as exc:
        logger.debug("Tk уже закрыт при отмене таймеров: %s", exc)


def destroy_widget(widget):
    if widget.winfo_exists():
        cancel_pending_callbacks(widget)
        widget.destroy()


class ManagedRoot(ctk.CTk):
    """Приложение использует один CTk root одновременно (PIN, затем главное окно)."""

    def destroy(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        interpreter = self.tk
        cancel_pending_callbacks(self, whole_root=True)
        super().destroy()
        # CTk 5.2.2 не очищает списки root и флаги таймера при destroy.
        # Без сброса новый root после PIN не перезапускает системные трекеры.
        AppearanceModeTracker.app_list[:] = [
            app for app in AppearanceModeTracker.app_list if app.tk is not interpreter
        ]
        for window in list(ScalingTracker.window_dpi_scaling_dict):
            if window.tk is interpreter:
                ScalingTracker.window_dpi_scaling_dict.pop(window, None)
                ScalingTracker.window_widgets_dict.pop(window, None)
        if not AppearanceModeTracker.app_list:
            AppearanceModeTracker.update_loop_running = False
        if not ScalingTracker.window_widgets_dict:
            ScalingTracker.update_loop_running = False


class ManagedToplevel(ctk.CTkToplevel):
    def destroy(self):
        cancel_pending_callbacks(self)
        super().destroy()
