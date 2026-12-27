import logging
import os
import customtkinter as ctk
import calendar as pycal
from utils.helpers import Tooltip, get_resource_path
from ui.styles import (FRAME_BG, COLOR_GREEN, COLOR_RED,
                       FONT_CALENDAR_DAY, FONT_INFO, ACCENT_COLOR,
                       COLOR_HOVER, COLOR_TEXT_DIM, COLOR_TEXT_BRIGHT,
                       BORDER_COLOR, FONT_CASE, COLOR_YELLOW)
from datetime import datetime
from core.database import get_task_counts_for_month


class CalendarWidget(ctk.CTkFrame):
    """
    Виджет сетки календаря.
    Рисует рамки дней и расставляет числа.
    """

    def __init__(self, master, month, year):
        super().__init__(master, fg_color="transparent")
        self.month = month
        self.year = year
        self.day_frames = []  # Список для хранения рамок дней

        self._create_grid()


    def _create_grid(self):
        """
        Создает центрированную сетку с фиксированными отступами
        7x6 для отображения дней недели и чисел.
        """
        # 1. Заголовки дней недели (Пн, Вт...)
        days = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
        for i, day in enumerate(days):
            lbl = ctk.CTkLabel(self, text=day, font=FONT_INFO, text_color="gray")
            lbl.grid(row=0, column=i, pady=(0, 10), sticky="nsew")

        # 2. Создает 42 рамки для дней (сетка 6 строк по 7 дней)
        for row in range(1, 7):
            for col in range(7):
                # 1. Создает саму рамку
                frame = ctk.CTkFrame(
                    self,
                    width=100,
                    height=70,
                    fg_color=FRAME_BG,
                    border_width=1,
                    border_color=BORDER_COLOR
                )

                frame.grid(row=row, column=col, padx=2, pady=2)
                frame.grid_propagate(False)  # Чтобы рамка не сжималась под текст

                # 2. Создает ВСЕ элементы внутри (чтобы передать их в bind)
                day_label = ctk.CTkLabel(frame, text="", font=FONT_CALENDAR_DAY)
                day_label.place(x=8, y=5)

                # 3. Значок количества обычных дел (круг с числом). Счетчик задач.
                # По умолчанию скрыт (text="")
                count_label = ctk.CTkLabel(
                    frame,
                    text="",
                    width=20, height=20,
                    corner_radius=10,  # Делает круглым
                    font=FONT_CASE,
                    fg_color="transparent"  # Цвет будем менять динамически (зеленый/желтый/красный)
                )
                count_label.place(x=70, y=5)  # В правом верхнем углу рамки

                # 4. Значок ВАЖНОГО дела
                urgent_label = ctk.CTkLabel(
                    frame,
                    text="",
                    width=20, height=20,
                    corner_radius=10,
                    font=FONT_CASE,
                    fg_color="transparent"  # Будет красным, если есть важное дело
                )
                urgent_label.place(x=70, y=30)  # Чуть ниже основного счетчика

                # 5. --- ПРИВЯЗКА СОБЫТИЙ (BIND) ---
                # Создает список всех объектов в рамке, которые должны реагировать на мышь
                elements = [frame, day_label, count_label, urgent_label]

                for el in elements:
                    # Анимация наведения
                    el.bind("<Enter>", lambda e, f=frame, l=day_label: self._on_hover(e, f, l))
                    el.bind("<Leave>", lambda e, f=frame, l=day_label: self._on_leave(e, f, l))
                    # Клик (открытие окна задач)
                    el.bind("<Button-1>", lambda e, r=row, c=col: self._on_day_click(r, c))

                self.day_frames.append({
                    "frame": frame,
                    "label": day_label,
                    "count": count_label,  # Сохраняет ссылку на счетчик
                    "urgent": urgent_label  # Сохраняет ссылку на важный значок
                })


    def update_dates(self, month, year):
        """Заполняет сетку числами и значками из базы."""
        if not self.winfo_exists():
            return  # виджет календаря уже уничтожен — обновлять нечего
        self.month = month
        self.year = year

        cal = pycal.Calendar(firstweekday=0)
        all_days = list(cal.itermonthdays4(self.year, self.month))

        # --- 1. ШАГ: ПОЛУЧАЕТ ДАННЫЕ ОДИН РАЗ (ВНЕ ЦИКЛА) ---
        tasks_data = get_task_counts_for_month(self.year, self.month)

        # --- ШАГ 1: АБСОЛЮТНАЯ ОЧИСТКА ВСЕХ 42 РАМОК ---
        for item in self.day_frames:
            if not item["frame"].winfo_exists():
                continue

            # Чистит число дня
            item["label"].configure(text="", text_color=COLOR_TEXT_BRIGHT)

            # ИСПРАВЛЕНО: Полностью очищает текст и цвет ОБЫЧНОГО счетчика
            item["count"].configure(text="", fg_color="transparent")

            # ИСПРАВЛЕНО: Полностью очищает текст и цвет ВАЖНОГО счетчика
            item["urgent"].configure(text="", fg_color="transparent")

            # Сбрасывает границы к стандарту
            item["frame"].configure(border_color=BORDER_COLOR, border_width=1)

        today = datetime.now()

        # --- 2. ШАГ: ЗАПОЛНЯЕМ СЕТКУ ---
        for idx, (y, m, d, wd) in enumerate(all_days):
            if idx >= len(self.day_frames): break

            item = self.day_frames[idx]
            if not item["frame"].winfo_exists():
                continue
            # item["frame"].grid()
            item["label"].configure(text=str(d))
            item["real_date"] = f"{y}-{m:02d}-{d:02d}"

            # --- А) ЛОГИКА ЦВЕТА ТЕКСТА (Для всех дней) ---
            if m != self.month:
                # Если день из соседнего месяца — делает ТУСКЛЫМ
                item["label"].configure(text_color=COLOR_TEXT_DIM)
            else:
                # Если день нашего месяца — делает ЯРКИМ
                item["label"].configure(text_color=COLOR_TEXT_BRIGHT)

                # Подсветка "СЕГОДНЯ" (только внутри нашего месяца)
                if d == today.day and m == today.month and y == today.year:
                    item["frame"].configure(border_color=ACCENT_COLOR, border_width=2)
                else:
                    item["frame"].configure(border_color=BORDER_COLOR, border_width=1)

            if m == self.month:
                day_info = tasks_data.get(d)
                if day_info:
                    normal_count = day_info["normal"]
                    urgent_count = day_info["urgent"]
                    total_tasks = normal_count + urgent_count

                    # --- 1. ОБЫЧНЫЕ ЗАДАЧИ ---
                    if normal_count > 0:
                        dot_color = COLOR_GREEN if normal_count < 3 else (
                            COLOR_YELLOW if normal_count < 6 else COLOR_RED)
                        item["count"].configure(text=str(normal_count), fg_color=dot_color)
                    else:
                        item["count"].configure(text="", fg_color="transparent")

                    # --- 2. ВАЖНЫЕ ЗАДАЧИ ---
                    if urgent_count > 0:
                        item["urgent"].configure(
                            text=str(urgent_count),
                            fg_color=COLOR_RED,
                            width=20, height=20,
                            corner_radius=10
                        )
                    else:
                        item["urgent"].configure(text="", fg_color="transparent")

                    # --- 3. ФОРМИРОВАНИЕ ПОДСКАЗКИ ДЛЯ ДНЯ ---
                    tip_parts = []
                    if urgent_count > 0:
                        tip_parts.append((
                            get_resource_path(os.path.join("assets", "icons", "urgent.png")),
                            f"Важных: {urgent_count}"
                        ))

                    if normal_count > 0:
                        tip_parts.append((
                            get_resource_path(os.path.join("assets", "icons", "normal.png")),
                            f"Обычных: {normal_count}"
                        ))

                    if total_tasks > 3:
                        tip_parts.append((
                            get_resource_path(os.path.join("assets", "icons", "heavy.png")),
                            "Тяжёлый день!"
                        ))

                    # 🌟 ОПТИМИЗАЦИЯ: Обновляет контент БЕЗ пересоздания класса Tooltip!
                    # --- Обновление подсказки ---
                    current_tip = tip_parts if tip_parts else [
                        (
                            get_resource_path(
                                os.path.join("assets", "icons", "happy.png")
                            ),
                            "Нет дел"
                        )
                    ]

                    # Если Tooltip уже существует — обновляем только его содержимое.
                    # Если Tooltip ещё не создан — создаём его.
                    if getattr(item["frame"], "tooltip", None) is not None:
                        item["frame"].tooltip.content = current_tip
                    else:
                        item["frame"].tooltip = Tooltip(
                            [
                                item["frame"],
                                item["label"],
                                item["count"],
                                item["urgent"]
                            ],
                            current_tip
                        )

                else:
                    # Если данных нет — скрываем оба счётчика.
                    item["count"].configure(
                        text="",
                        fg_color="transparent"
                    )
                    item["urgent"].configure(
                        text="",
                        fg_color="transparent"
                    )

                    # Обновляем существующую подсказку вместо её пересоздания.
                    no_tasks_tip = [
                        (
                            get_resource_path(
                                os.path.join("assets", "icons", "happy.png")
                            ),
                            "Нет дел"
                        )
                    ]

                    if getattr(item["frame"], "tooltip", None) is not None:
                        item["frame"].tooltip.content = no_tasks_tip
                    else:
                        item["frame"].tooltip = Tooltip(
                            [
                                item["frame"],
                                item["label"],
                                item["count"],
                                item["urgent"]
                            ],
                            no_tasks_tip
                        )
            else:
                # Для дней другого месяца подсказка не нужна.
                if getattr(item["frame"], "tooltip", None) is not None:
                    item["frame"].tooltip.destroy()
                    item["frame"].tooltip = None

        # Узнает, сколько всего ячеек вернул календарь для этого месяца (35 или 42)
        total_visible_cells = len(all_days)

        for idx in range(len(self.day_frames)):
            item = self.day_frames[idx]
            if not item["frame"].winfo_exists():
                continue

            if idx >= total_visible_cells:
                # Если ячейка выходит за пределы недель этого месяца (весь 6-й ряд) — скрывает её!
                item["frame"].grid_remove()

                if hasattr(item["frame"], "tooltip") and item["frame"].tooltip:
                    item["frame"].tooltip.destroy()
                    item["frame"].tooltip = None
            else:
                # Если ячейка нужна для структуры месяца (1-5 ряды) — показывает её
                item["frame"].grid()


    def _on_day_click(self, row, column):
            """Определяет число нажатого дня и открывает окно задач."""
            # Находит индекс в нашем плоском списке day_frames
            idx = (row - 1) * 7 + column
            item = self.day_frames[idx]

            # Берет дату, которую мы сохранили при отрисовке в поле "real_date"
            selected_date = item.get("real_date")

            if selected_date:
                # Формирует дату в формате ГГГГ-ММ-ДД
                logging.info(f"Открываем задачи для: {selected_date}")
                # Вызывает открытие окна (метод в MainWindow)
                # noinspection PyUnresolvedReferences
                self.master.open_task_window(selected_date)

    @staticmethod
    def _on_hover(_event, frame, label):
        """Подсветка при наведении."""
        # Анимирует только те рамки, где есть число
        if label.cget("text") != "":
            # Если это не "сегодня", меняет цвет на бирюзовый
            if frame.cget("border_color") != ACCENT_COLOR:
                frame.configure(border_color=COLOR_HOVER)

    @staticmethod
    def _on_leave(_event, frame, label):
        """Возврат цвета при уходе мыши."""
        if label.cget("text") != "":
            # Если это не "сегодня", возвращает BORDER_COLOR из styles.py
            if frame.cget("border_color") != ACCENT_COLOR:
                frame.configure(border_color=BORDER_COLOR)
