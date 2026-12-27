"""Compact Oly-native date selector for moving an existing task."""
import tkinter as tk
import customtkinter as ctk

from utils.date_picker import DatePicker
from utils.helpers import resolve_ctk_color as color
from ui.styles import (
    BUTTON_FG, BUTTON_HOVER, DROPDOWN_BG, INACTIVE_BUTTON_TEXT, FRAME_BG,
    COLOR_TEXT_BRIGHT, CALENDAR_WEEKEND_BG, CALENDAR_WEEKEND_FG,
    CALENDAR_OTHER_BG, CALENDAR_OTHER_FG,
)

MONTHS = ("Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
          "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь")
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
FONT = ("Roboto", 9)


class MoveCalendar(ctk.CTkFrame):
    """CustomTkinter container with lightweight native Tk day controls.

    Selection changes only on a day press. Month/year navigation alone does
    not change the date that will be passed to the existing confirmation.
    """
    def __init__(self, master, selected=None):
        super().__init__(master, fg_color=FRAME_BG, corner_radius=0)
        self.model = DatePicker(selected)
        self._day_buttons = []
        self._week_labels = []
        self._nav_buttons = {}

        header = tk.Frame(self, bg=color(BUTTON_FG))
        header.pack(fill="x")
        header.grid_columnconfigure(1, weight=1)
        header.grid_columnconfigure(4, weight=1)
        self._month_label = tk.Label(header, font=FONT, bg=color(BUTTON_FG), fg="white")
        self._month_label.grid(row=0, column=1, sticky="ew")
        self._year_label = tk.Label(header, font=FONT, bg=color(BUTTON_FG), fg="white")
        self._year_label.grid(row=0, column=4, sticky="ew")
        for column, months, symbol in ((0, -1, "‹"), (2, 1, "›"),
                                       (3, -12, "‹"), (5, 12, "›")):
            button = tk.Button(
                header, text=symbol, command=lambda offset=months: self._navigate(offset),
                font=FONT, bg=color(BUTTON_FG), fg="white",
                activebackground=color(BUTTON_HOVER), activeforeground="white",
                disabledforeground=color(CALENDAR_OTHER_FG), bd=0, padx=4, pady=2,
                highlightthickness=0, takefocus=True,
            )
            button.grid(row=0, column=column, sticky="ns")
            self._nav_buttons[months] = button

        grid = tk.Frame(self, bg=color(FRAME_BG))
        grid.pack(fill="both", expand=True)
        for column in range(8):
            grid.grid_columnconfigure(column, weight=1, uniform="date")
        for row in range(7):
            grid.grid_rowconfigure(row, weight=1)
        for column, title in enumerate(("№", *WEEKDAYS)):
            tk.Label(grid, text=title, font=FONT, bg=color(DROPDOWN_BG),
                     fg=color(INACTIVE_BUTTON_TEXT)).grid(
                         row=0, column=column, sticky="nsew")
        for row in range(1, 7):
            week_label = tk.Label(grid, font=FONT, bg=color(DROPDOWN_BG),
                                  fg=color(INACTIVE_BUTTON_TEXT))
            week_label.grid(row=row, column=0, sticky="nsew")
            self._week_labels.append(week_label)
            for column in range(1, 8):
                button = tk.Button(grid, font=FONT, bd=0, padx=0, pady=0,
                                   highlightthickness=1,
                                   highlightbackground=color(FRAME_BG),
                                   highlightcolor=color(BUTTON_FG),
                                   takefocus=True)
                button.grid(row=row, column=column, sticky="nsew")
                self._day_buttons.append(button)
        self._render()

    def get_date(self):
        return self.model.get_date()

    def _navigate(self, months):
        if self.model.navigate(months):
            self._render()

    def _choose(self, day):
        self.model.select(day)
        self._render()

    def _render(self):
        self._month_label.configure(text=MONTHS[self.model.month - 1])
        self._year_label.configure(text=str(self.model.year))
        for months, button in self._nav_buttons.items():
            button.configure(state="normal" if self.model.can_navigate(months) else "disabled")
        for row, week in enumerate(self.model.weeks()):
            valid_day = next((day for day in week if day is not None), None)
            self._week_labels[row].configure(text=valid_day.isocalendar().week if valid_day else "")
            for col, day in enumerate(week):
                button = self._day_buttons[row * 7 + col]
                if day is None:
                    button.configure(text="", state="disabled", command="", takefocus=False,
                                     bg=color(FRAME_BG), disabledforeground=color(FRAME_BG))
                    continue
                if day == self.model.selected:
                    bg, fg = color(BUTTON_FG), "white"
                elif day.month != self.model.month:
                    bg, fg = color(CALENDAR_OTHER_BG), color(CALENDAR_OTHER_FG)
                elif col >= 5:
                    bg, fg = color(CALENDAR_WEEKEND_BG), color(CALENDAR_WEEKEND_FG)
                else:
                    bg, fg = color(FRAME_BG), color(COLOR_TEXT_BRIGHT)
                button.configure(
                    text=str(day.day), state="normal", takefocus=True,
                    command=lambda value=day: self._choose(value),
                    bg=bg, fg=fg, activebackground=color(BUTTON_HOVER),
                    activeforeground="white",
                )
