import os
import textwrap
import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox
from config import logger
from datetime import datetime, timedelta
from config import ASSETS_DIR
from PIL import Image
from utils.helpers import (Tooltip, IconManager, MenuToggleManager, ScrollableDropdown,
                           resolve_ctk_color, set_window_icon)
from utils.tk_lifecycle import ManagedToplevel, destroy_widget
from utils.task_categories import get_category_display, IMPORTANT_DOT_COLOR, NORMAL_DOT_COLOR, IMPORTANT_DOT_SIZE
from ui.move_calendar import MoveCalendar
from ui.styles import (APP_BG, ACCENT_COLOR, FRAME_BG, COLOR_TEXT_BRIGHT, BUTTON_HOVER, BUTTON_FG,
                       DELETE_HOVER_COLOR, EDIT_HOVER_COLOR, CHECKBOX_BORDER_COLOR, REPEAT_BADGE_HOVER_COLOR,
                       DONE_HOVER_COLOR, DELETE_ICON_COLOR, DONE_ICON_COLOR, FONT_EM, FONT_MOVE_TASK,
                       FONT_BUTTON_SMALL, FONT_ICON_BUTTON, FONT_TASK_EMOJI, FONT_INFO,
                       ARROW_BUTTON_HOVER, DROPDOWN_TEXT, ARROW_BUTTON_NORMAL, COLOR_GREEN,
                       TASK_ENTRY_BG, TASK_ENTRY_BORDER, MENU_FG_COLOR, MENU_TEXT_COLOR, FONT_CASE,
                       IMPORTANT_CHECKBOX_FG, IMPORTANT_CHECKBOX_HOVER, FONT_HISTORY, FONT_DELETE, FONT_DATE,
                       TAB_UNSELECTED_FG, TAB_UNSELECTED_HOVER, TAB_UNSELECTED_BG, CHECKMARK_COLOR,
                       MOVE_ICON_COLOR, MOVE_HOVER_COLOR, SUBTASK_PANEL_BORDER, SUBTASK_CHECK_HOVER,
                       CALENDAR_BORDER_COLOR, TOAST_TEXT_COLOR, FONT_BUTTON_FACE, INACTIVE_BUTTON_TEXT)
from core.database import (
    add_task, get_tasks_by_date, get_completed_tasks, delete_task, update_task_status,
    add_subtask, get_subtasks_by_task_id, update_subtask_status,
    update_subtask_text, delete_subtask,
    update_task_text, update_task_date, complete_task
)


class TaskWindow(ManagedToplevel):
    """
    Окно управления задачами для конкретной даты.
    """

    def __init__(self, master, date_string):
        super().__init__(master)

        self.date_string = date_string

        # Единое хранилище "какая панель сейчас открыта" (редактирование ИЛИ перенос).
        # key — уникальный идентификатор панели, например (task_id, "edit") или (task_id, "move")
        # close — функция без аргументов, которая закрывает эту панель
        self._active_panel_key = None
        self._active_panel_close = None

        # Настройки окна
        self.title(f"Задачи на {self.date_string}")

        # 1. Задаёт жесткие размеры для окна задач
        window_width = 950
        window_height = 500

        # 2. Получает размеры экрана монитора
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()

        # 3. Высчитывает координаты центра
        x = (screen_width // 2) - (window_width // 2)
        y = (screen_height // 2) - (window_height // 2)

        # 4. Устанавливает размеры и позицию строго по центру экрана
        self.geometry(f"{window_width}x{window_height}+{x}+{y}")

        # Защита: запрещаем окну сжиматься меньше этих размеров
        self.minsize(window_width, window_height)

        self.configure(fg_color=APP_BG)

        # Системная иконка (в заголовке)
        self.after(250, lambda: set_window_icon(self, "oly_logo.ico"))  # noqa
        # self.after(250, lambda: self._apply_window_icon(
        #     get_resource_path(os.path.join("assets", "icons", "tasks_list.ico"))
        # ))  # noqa

        # task_id -> True/False, хранит режим добавления отдельно от виджета
        self._subtask_add_mode = {}

        # ID подзадачи, которая сейчас в режиме редактирования (или None, если ничего не редактируется)
        self._editing_subtask_id = None

        # Делает окно поверх основного
        self.attributes("-topmost", False)

        # Путь к папке с иконками. Подключает глобальный путь к ресурсам из config.py
        ICONS_DIR = os.path.join(ASSETS_DIR, "icons")

        self.load_icon = lambda name: ctk.CTkImage(
            light_image=Image.open(os.path.join(ICONS_DIR, name)),
            dark_image=Image.open(os.path.join(ICONS_DIR, name)),
            size=(14, 14)
        )

        # Загружает все иконки
        self.icons = IconManager.get_icons_dict(size=(16, 16))

        self._setup_ui()
        self._load_tasks()

    def _create_checkbox(self, variable, fg_color, hover_color, tooltip_text):
        """
        Создаёт стандартный чекбокс с единым стилем.

        Args:
            variable: BooleanVar для привязки
            fg_color: цвет заливки при включённой галочке
            hover_color: цвет при наведении
            tooltip_text: текст подсказки

        Returns:
            CTkCheckBox: созданный чекбокс
        """
        checkbox = ctk.CTkCheckBox(
            self.controls_sub_frame,
            text="",
            variable=variable,
            width=20, height=20,
            fg_color=fg_color,
            hover_color=hover_color,
            border_color=CHECKBOX_BORDER_COLOR,  # border_color — цвет рамки, когда чекбокс пустой (серый / темно-серый)
            checkmark_color=CHECKMARK_COLOR      # checkmark_color — цвет самой галочки (белый в обеих темах)
        )
        checkbox.pack(side="left", padx=(7, 3))
        Tooltip(checkbox, tooltip_text)
        return checkbox

    def _setup_ui(self):
        """Отрисовка интерфейса окна задач с закладками"""
        # --- ВЕРХНЯЯ ЧАСТЬ: ВВОД НОВОЙ ЗАДАЧИ (Оставляет как было) ---
        self.input_frame = ctk.CTkFrame(self, fg_color=FRAME_BG, corner_radius=15)
        self.input_frame.pack(pady=(20, 10), padx=20, fill="x")

        # 1. 👇 Текстовое поле ввода (на всю ширину вверху рамки)
        self.task_entry = ctk.CTkEntry(
            self.input_frame,
            placeholder_text="Что нужно сделать?",
            height=40,
            font=FONT_TASK_EMOJI,
            corner_radius = 10,
            border_width = 1,
            fg_color = TASK_ENTRY_BG,
            border_color = TASK_ENTRY_BORDER
        )
        self.task_entry.pack(pady=(15, 10), padx=15, fill="x")

        # Создаёт дополнительный невидимый контейнер для нижнего ряда кнопок и настроек
        self.controls_sub_frame = ctk.CTkFrame(self.input_frame, fg_color="transparent")
        self.controls_sub_frame.pack(fill="x", padx=15, pady=(5, 15))

        # --- ОБЩИЙ БАЗОВЫЙ СТИЛЬ ДЛЯ ВСЕХ ВЫПАДАЮЩИХ МЕНЮ ОКНА ---
        base_menu_style = {
            "height": 28,
            "fg_color": MENU_FG_COLOR,
            "button_color": ARROW_BUTTON_NORMAL,
            "text_color": MENU_TEXT_COLOR,
            "corner_radius": 6
        }
        # Стиль для "Повтор"/"Тег" — свой шрифт и доп. параметр dropdown_font
        menu_style = {
            **base_menu_style,
            "font": FONT_BUTTON_FACE,
            "dropdown_font": FONT_BUTTON_SMALL
        }

        # 2. 👇 Настройка "Повтор" (слева, сразу за "Важное")
        self.repeat_label = ctk.CTkLabel(
            self.controls_sub_frame,
            text="Повтор:",
            font=FONT_BUTTON_FACE
        )
        self.repeat_label.pack(side="left", padx=(10, 0))

        # Словарик для красивого отображения в интерфейсе
        self.repeat_options = {
            "Не повторять": "none",
            "Каждый день": "daily",
            "Каждую неделю": "weekly",
            "Каждый месяц": "monthly"
        }

        # Сам выпадающий список
        self.repeat_menu = ctk.CTkOptionMenu(
            self.controls_sub_frame,
            values=list(self.repeat_options.keys()),
            width=95,
            **menu_style
        )

        self.repeat_menu.pack(side="left", padx=3)
        # По умолчанию выбираем первый пункт
        self.repeat_menu.set("Не повторять")
        MenuToggleManager(self.repeat_menu)

        # 3. 👇 Выбор категории/тега задачи (раздельная подсветка стрелочки)
        self.category_label = ctk.CTkLabel(
            self.controls_sub_frame,
            text="Тег:",
            font=FONT_BUTTON_FACE
        )
        self.category_label.pack(side="left", padx=(25, 2))

        self.category_options = {
            "other": (self.icons["other"].cget("light_image") if "other" in self.icons else None, "Без тега"),
            "work": (self.icons["work"].cget("light_image") if "work" in self.icons else None, "Работа"),
            "home": (self.icons["home"].cget("light_image") if "home" in self.icons else None, "Дом"),
            "health": (self.icons["health"].cget("light_image") if "health" in self.icons else None, "Здоровье"),
            "rest": (self.icons["rest"].cget("light_image") if "rest" in self.icons else None, "Отдых"),
            "sport": (self.icons["sport"].cget("light_image") if "sport" in self.icons else None, "Спорт"),
            "study": (self.icons["study"].cget("light_image") if "study" in self.icons else None, "Учеба"),
            "shop": (self.icons["shop"].cget("light_image") if "shop" in self.icons else None, "Покупки"),
            "finance": (self.icons["finance"].cget("light_image") if "finance" in self.icons else None, "Финансы"),
            "calls": (self.icons["calls"].cget("light_image") if "calls" in self.icons else None, "Звонки"),
            "meetings": (self.icons["meetings"].cget("light_image") if "meetings" in self.icons else None, "Встречи"),
        }

        # Собирает текстовые значения для самого CTkOptionMenu
        menu_values = [data[1] for data in self.category_options.values()]

        # Сам выпадающий список со встроенной стрелочкой!
        self.category_menu = ctk.CTkOptionMenu(
            self.controls_sub_frame,
            # values=list(self.category_options.keys()),
            values=menu_values,
            width=110,
            **menu_style
        )
        self.category_menu.pack(side="left", padx=3)
        self.category_menu.set("Без тега")
        MenuToggleManager(self.category_menu, category_map=self.category_options)

        # 4. 👇 Флаг "Важно" (независим от тега категории)
        self.important_label = ctk.CTkLabel(
            self.controls_sub_frame,
            text=" Важно:",
            image=self.icons["important"],  # та же PNG-иконка, что и в тегах задач
            compound="left",
            font=FONT_BUTTON_FACE
        )
        self.important_label.pack(side="left", padx=(25, 2))

        # Чекбокс-переключатель: ВАЖНО
        self.important_var = ctk.BooleanVar(value=False)
        self.important_check = self._create_checkbox(
            self.important_var,
            IMPORTANT_CHECKBOX_FG,     # fg_color — цвет заливки при включённой галочке
            IMPORTANT_CHECKBOX_HOVER,  # hover_color — цвет свечения рамки при наведении мыши
            "Отметить как важную — независимо от тега"
        )

        # Стиль для часов/минут — свой шрифт и фиксированная ширина
        menu_style_time = {
            **base_menu_style,
            "width": 55,
            "font": FONT_BUTTON_SMALL
        }

        # 5. 👇 Выбор времени напоминания
        self.time_label = ctk.CTkLabel(
            self.controls_sub_frame,
            text=" Время:",
            image=self.icons["time"],
            compound="left",
            font=FONT_BUTTON_FACE
        )
        self.time_label.pack(side="left", padx=(15, 2))

        # Чекбокс-переключатель: нужен ли звуковой сигнал вообще
        self.time_enable_var = ctk.BooleanVar(value=False)
        self.time_enable_check = self._create_checkbox(
            self.time_enable_var,
            ACCENT_COLOR,        # fg_color — цвет заливки при включённой галочке (акцентный цвет приложения)
            ARROW_BUTTON_HOVER,  # hover_color — цвет свечения рамки при наведении мыши
            "Добавить время напоминания\n(в указанный час прозвучит звуковой сигнал)"
        )

        # Списки часов (00-23) и минут (00, 05, 10... с шагом 5 для удобства кликов)
        hours_list = [f"{i:02d}" for i in range(24)]
        minutes_list = [f"{i:02d}" for i in range(60)]

        # Выпадающее меню для часов
        self.hour_menu = ctk.CTkOptionMenu(
            self.controls_sub_frame,
            values=hours_list,
            **menu_style_time  # Распаковываем общий стиль!
        )
        self.hour_menu.pack(side="left", padx=2)
        self.hour_menu.set("12")
        ScrollableDropdown(self.hour_menu, max_visible_items=12)

        # Двоеточие между часами и минутами
        self.time_divider = ctk.CTkLabel(self.controls_sub_frame, text=":", font=FONT_CASE)
        self.time_divider.pack(side="left")

        # Выпадающее меню для Минут
        self.minute_menu = ctk.CTkOptionMenu(
            self.controls_sub_frame,
            values=minutes_list,
            **menu_style_time  # Распаковываем этот же стиль сюда!
        )
        self.minute_menu.pack(side="left", padx=2)
        self.minute_menu.set("00")
        ScrollableDropdown(self.minute_menu, max_visible_items=12)

        # 6. 👇 Кнопка "Добавить" (строго справа)
        self.add_btn = ctk.CTkButton(
            self.controls_sub_frame,
            text="Добавить",
            font=FONT_DATE,
            fg_color=BUTTON_FG,
            hover_color=BUTTON_HOVER,
            height=32,
            width=100,
            corner_radius=8,
            command=self._save_task
        )
        self.add_btn.pack(side="right", padx=(25, 10))

        # 7. 👇 Нижняя часть: вкладки "Активные" / "История"
        self.tab_view = ctk.CTkTabview(
            self,
            # АКТИВНАЯ ВКЛАДКА
            segmented_button_selected_color=BUTTON_FG,
            segmented_button_selected_hover_color=BUTTON_HOVER,

            # НЕАКТИВНЫЕ ВКЛАДКИ
            # Цвет неактивной вкладки
            segmented_button_unselected_color=TAB_UNSELECTED_FG,
            # Цвет неактивной вкладки при наведении мыши
            segmented_button_unselected_hover_color=TAB_UNSELECTED_HOVER,

            fg_color="transparent",
            corner_radius=8
        )
        self.tab_view.pack(fill="both", expand=True, padx=15, pady=(0, 15))

        # Добавляет две вкладки
        self.tab_view.add("Активные")
        self.tab_view.add("История")

        # --- Точечная настройка шрифта и разделения цветов текста ---
        if hasattr(self.tab_view, "_segmented_button"):
            hidden_button = getattr(self.tab_view, "_segmented_button")

            # 1. Устанавливает обычный шрифт Segoe UI
            hidden_button.configure(font=FONT_BUTTON_FACE)

            # 2. ЖЕСТКО ЗАДАЕМ ЦВЕТА НАПРЯМУЮ ВО ВНУТРЕННИЙ КЛАСС (Без ошибок)
            hidden_button.configure(
                # 👇 Цвет текста для АКТИВНОЙ (выбранной) вкладки — всегда чистый белый!
                text_color=CHECKMARK_COLOR,

                # Фон неактивной вкладки (светло-серый в light-теме, тёмно-серый в dark-теме)
                unselected_color=TAB_UNSELECTED_BG,

                # Цвет текста для невыбранной вкладки (графитовый в светлой теме / белый в тёмной)
                text_color_disabled=DROPDOWN_TEXT,
            )

        # Создаёт прокручиваемый список для "Активных" задач внутри первой вкладки
        self.scroll_active = ctk.CTkScrollableFrame(self.tab_view.tab("Активные"), fg_color="transparent")
        self.scroll_active.pack(fill="both", expand=True)

        # Создаёт прокручиваемый список для "Истории" внутри второй вкладки
        self.scroll_history = ctk.CTkScrollableFrame(self.tab_view.tab("История"), fg_color="transparent")
        self.scroll_history.pack(fill="both", expand=True)

    def _load_tasks(self):
        """Загружает задачи и распределяет их по вкладкам 'Активные' и 'История'."""
        # Список полностью перестраивается — все старые панели (редактирование/перенос)
        # уничтожаются вместе со своими карточками, поэтому сбрасывает состояние переключателя,
        # чтобы следующий клик по кнопке не думал, что панель ещё "открыта"
        self._active_panel_key = None
        self._active_panel_close = None

        # 1. Очищает оба списка перед перерисовкой
        for widget in self.scroll_active.winfo_children():
            destroy_widget(widget)
        for widget in self.scroll_history.winfo_children():
            destroy_widget(widget)

        # 2. Получает все задачи на эту дату из базы
        tasks = get_tasks_by_date(self.date_string)

        # 3. Распределяет задачи по вкладкам
        for t_id, text, importance, status, repeat_type, task_category, task_time in tasks:

            # --- ВКЛАДКА "АКТИВНЫЕ" (Задачи, которые нужно сделать) ---
            if status == 0:
                # Главный контейнер карточки (теперь он объединяет задачу и её подзадачи)
                card_container = ctk.CTkFrame(self.scroll_active, fg_color="transparent")
                card_container.pack(fill="x", pady=6, padx=5)

                # Верхняя строчка карточки (сама главная задача)
                task_frame = ctk.CTkFrame(card_container, fg_color=FRAME_BG)
                task_frame.pack(fill="x")

                # --- МАРКИРОВКА ПОВТОРОВ ---
                # Человекочитаемая подпись для подсказки, в зависимости от типа повторения
                repeat_display = {
                    "daily": "Каждый день",
                    "weekly": "Каждую неделю",
                    "monthly": "Каждый месяц",
                }

                # --- МАРКИРОВКА ВРЕМЕНИ (Временно для теста) ---
                time_prefix = f" [{task_time}] " if task_time != "none" else ""

                # --- КАТЕГОРИЯ ЗАДАЧИ (единая логика, utils/task_categories.py) ---
                tag_text, tag_bg, icon_key = get_category_display(task_category)
                current_icon = self.icons.get(icon_key, self.icons["other"])

                # Если тег выбран, рисуем аккуратный цветной ярлычок перед текстом
                if tag_text:
                    tag_lbl = ctk.CTkLabel(
                        task_frame,
                        text=tag_text,
                        image=current_icon,
                        compound="left",
                        font=FONT_EM,
                        fg_color=tag_bg,
                        text_color=TOAST_TEXT_COLOR,
                        corner_radius=6,
                        width=90,
                        height=22
                    )
                    tag_lbl.pack(side="left", padx=(10, 5), pady=5)

                # --- ИНДИКАТОР ПРИОРИТЕТА (красный/зелёный, всегда на своём месте) ---
                dot_color = IMPORTANT_DOT_COLOR if importance == 1 else NORMAL_DOT_COLOR
                dot_canvas = tk.Canvas(
                    task_frame,
                    width=IMPORTANT_DOT_SIZE, height=IMPORTANT_DOT_SIZE,
                    bg=resolve_ctk_color(FRAME_BG), highlightthickness=0
                )
                dot_canvas.create_oval(
                    1, 1, IMPORTANT_DOT_SIZE - 1, IMPORTANT_DOT_SIZE - 1,
                    fill=dot_color, outline=""
                )
                dot_canvas.pack(side="left", padx=(0, 5), pady=5)
                Tooltip(dot_canvas, "Важная задача" if importance == 1 else "Обычная задача")

                # --- ЭМБЛЕМА ПОВТОРА (🔁) — отдельным виджетом, тем же стилем,
                # что и иконки "Удалить"/"Выполнено", а не текстом внутри задачи.
                # Показывается только для повторяющихся задач.
                if repeat_type in repeat_display:
                    repeat_badge = ctk.CTkButton(
                        task_frame, text="🔁", width=30, height=25,
                        font=FONT_ICON_BUTTON,
                        fg_color="transparent", text_color=ACCENT_COLOR,
                        hover_color=REPEAT_BADGE_HOVER_COLOR
                    )
                    repeat_badge.pack(side="left", padx=(0, 5), pady=5)
                    Tooltip(repeat_badge, f"Повторяется: {repeat_display[repeat_type]}")

                # Кнопка "Удаления ❌"
                del_btn = ctk.CTkButton(
                    task_frame, text="❌", width=30, height=25,
                    font=FONT_ICON_BUTTON,
                    fg_color="transparent", text_color=DELETE_ICON_COLOR,
                    hover_color=DELETE_HOVER_COLOR,
                    command=lambda i=t_id: self._delete_task(i)
                )
                del_btn.pack(side="right", padx=5)
                Tooltip(del_btn, "Удалить навсегда")

                # Кнопка "Перенос задачи ➡️"
                move_btn = ctk.CTkButton(
                    task_frame,
                    text="➡️",
                    width=30,
                    height=25,
                    font=FONT_ICON_BUTTON,
                    fg_color="transparent",
                    text_color=ACCENT_COLOR,
                    hover_color=MOVE_HOVER_COLOR,
                    # 👇 Передаёт оба контейнера для точного позиционирования соседей!
                    command=lambda i=t_id, tf=task_frame, cc=card_container: self._toggle_panel(
                        (i, "move"),
                        lambda: self._show_move_menu(i, tf, cc)
                    )
                )
                move_btn.pack(side="right", padx=5)
                Tooltip(move_btn, "Перенести на другой день")

                # Кнопка "Выполнено ✔"
                done_btn = ctk.CTkButton(
                    task_frame, text="✔", width=30, height=25,
                    font=FONT_ICON_BUTTON,
                    fg_color="transparent", text_color=DONE_ICON_COLOR,
                    hover_color=DONE_HOVER_COLOR,
                    command=lambda i=t_id: self._mark_as_done(i)
                )
                done_btn.pack(side="right", padx=5)
                Tooltip(done_btn, "Выполнено")

                # Скрытый фрейм подзадач, изначально свернут
                sub_container = ctk.CTkFrame(
                    card_container, fg_color=FRAME_BG,
                    border_width=1,
                    border_color=SUBTASK_PANEL_BORDER
                )

                # Кнопка "Свернуть/развернуть подзадачи ▼"
                arrow_btn = ctk.CTkButton(
                    task_frame, text="▼", width=30, height=25,
                    font=FONT_ICON_BUTTON,
                    fg_color="transparent", text_color=MOVE_ICON_COLOR,
                    command=lambda f=sub_container, i=t_id: self._toggle_panel(
                        (i, "subtasks"),
                        lambda: self._open_subtasks_panel(f, i)
                    )
                )
                arrow_btn.pack(side="right", padx=5)
                Tooltip(arrow_btn, "Показать или скрыть подзадачи")

                # Кнопка "Редактировать ✏️"
                edit_btn = ctk.CTkButton(
                    task_frame, text="✏️", width=30, height=25,
                    font=FONT_ICON_BUTTON,
                    fg_color="transparent", text_color=ACCENT_COLOR,
                    hover_color=REPEAT_BADGE_HOVER_COLOR
                )
                edit_btn.pack(side="right", padx=5)
                Tooltip(edit_btn, "Редактировать текст задачи")

                # ТЕКСТ ЗАДАЧИ — пакуется ПОСЛЕДНИМ (после всех кнопок), чтобы метка
                # забрала всё оставшееся место и переносилась по ширине сама,
                # не выталкивая кнопки за пределы видимой области карточки,
                # wraplength фиксированный, не пересчитывается на лету.
                lbl = ctk.CTkLabel(
                    task_frame,
                    text=f"{time_prefix}{text}",
                    font=FONT_TASK_EMOJI,
                    text_color=COLOR_TEXT_BRIGHT,
                    justify="left",
                    anchor="w",
                    wraplength=550
                )
                lbl.pack(side="left", fill="both", expand=True, padx=(5, 10), pady=5)

                # Установка на "Редактировать" команду (ссылка именно на эту метку)
                edit_btn.configure(
                    command=lambda i=t_id, l=lbl, raw=text: self._toggle_panel(
                        (i, "edit"),
                        lambda: self._start_edit_task(i, l, raw)
                    )
                )

        # --- ВКЛАДКА "ИСТОРИЯ": выполненные задачи всех дат ---
        for t_id, text, task_date in get_completed_tasks():
            task_frame = ctk.CTkFrame(self.scroll_history, fg_color=FRAME_BG)
            task_frame.pack(fill="x", pady=4, padx=5)

            # 1. Создаёт отдельную метку только для ЗЕЛЁНОЙ галочки
            check_lbl = ctk.CTkLabel(
                task_frame,
                text="✓ ",
                # 👇 Задаёт красивый системный зелёный цвет (светлый для светлой темы, сочный для тёмной)
                text_color=COLOR_GREEN,
                font=FONT_BUTTON_FACE
            )
            # Пакует её первой слева с небольшим отступом справа (padx=(10, 2))
            check_lbl.pack(side="left", padx=(10, 2), pady=5)
            date_lbl = ctk.CTkLabel(
                task_frame, text=task_date, font=FONT_DATE,
                text_color=COLOR_TEXT_BRIGHT,
            )
            date_lbl.pack(side="left", padx=(2, 10), pady=5)

            # 2. Создаёт метку для самого текста задачи (оставляем серый курсив, как у вас)
            lbl = ctk.CTkLabel(
                task_frame,
                text=text,
                text_color="gray",
                font=FONT_HISTORY,
                justify="left", anchor="w", wraplength=620
            )

            # Кнопка окончательного удаления
            del_btn = ctk.CTkButton(
                task_frame, text="❌", width=30, height=25,
                fg_color="transparent", text_color=DELETE_ICON_COLOR,
                hover_color=DELETE_HOVER_COLOR,
                command=lambda i=t_id: self._delete_task(i)
            )
            del_btn.pack(side="right", padx=(0, 5))
            Tooltip(del_btn, "Удалить навсегда")

            # ↩️ Восстановить задачу обратно в активные (статус 1 -> 0)
            # Пакует ПОСЛЕ del_btn — при side="right" следующий упакованный
            # виджет встаёт ЛЕВЕЕ предыдущего, поэтому эта кнопка окажется
            # слева от "❌ Удалить", как и требовалось
            restore_btn = ctk.CTkButton(
                task_frame, text="↩️", width=30, height=25,
                font=FONT_ICON_BUTTON,
                fg_color="transparent", text_color=ACCENT_COLOR,
                hover_color=EDIT_HOVER_COLOR,
                command=lambda i=t_id: self._restore_task(i)
            )
            restore_btn.pack(side="right", padx=(5, 1))
            Tooltip(restore_btn, "Вернуть в активные")
            lbl.pack(side="left", fill="both", expand=True, padx=(0, 10), pady=5)

    def _load_subtasks_container(self, container_frame, task_id):
        """
        Подзадачи. Очищает и заново заполняет блок подзадач внутри карточки главной задачи.
        Верхняя часть блока переключается между двумя видами в зависимости от
        флага container_frame._add_mode (хранится прямо на виджете-контейнере,
        чтобы переживать перерисовку при добавлении/отметке подзадач):
            False -> обычная кнопка "➕ Добавить подзадачу"
            True -> строка: [поле ввода] [Добавить] [Отмена] [Сохранить]

        container_frame: невидимый фрейм под главной задачей
        task_id: ID главной задачи
        """
        # 1. Очищает старое содержимое контейнера перед перерисовкой
        for widget in container_frame.winfo_children():
            destroy_widget(widget)

        # Читает текущий режим (по умолчанию — обычный просмотр, без формы ввода)
        add_mode = self._subtask_add_mode.get(task_id, False)

        if not add_mode:
            # --- ОБЫЧНЫЙ ВИД: только кнопка запуска добавления подзадачи ---
            trigger_row = ctk.CTkFrame(container_frame, fg_color="transparent")
            trigger_row.pack(fill="x", padx=10, pady=5)

            add_trigger_btn = ctk.CTkButton(
                trigger_row, text="➕ Добавить подзадачу", height=28,
                fg_color="transparent", text_color=ACCENT_COLOR,
                hover_color=EDIT_HOVER_COLOR,
                command=lambda: self._enter_subtask_add_mode(container_frame, task_id)
            )
            add_trigger_btn.pack(side="left")
        else:
            # --- РЕЖИМ ДОБАВЛЕНИЯ: поле ввода + три кнопки справа ---
            input_sub_frame = ctk.CTkFrame(container_frame, fg_color="transparent")
            input_sub_frame.pack(fill="x", padx=10, pady=5)

            # ⚠️ Сначала создаём поле ввода (виджет нужен для команд кнопок),
            # но пока НЕ упаковываем его — иначе оно с expand=True сразу заберёт
            # всё доступное место, и кнопки, упакованные позже, окажутся
            # вытолкнуты за пределы видимой области.
            sub_entry = ctk.CTkEntry(
                input_sub_frame,
                placeholder_text="Текст новой подзадачи...",
                height=28,
                font=FONT_INFO
            )

            # "Сохранить" — сохраняет текущий текст (если есть) и ЗАКРЫВАЕТ форму ввода
            save_sub_btn = ctk.CTkButton(
                input_sub_frame, text="Сохранить", width=90, height=28,
                font=FONT_BUTTON_SMALL,
                fg_color=BUTTON_FG,
                hover_color=BUTTON_HOVER,
                text_color="white",
                command=lambda e=sub_entry: self._save_and_close_subtask(e, task_id)
            )
            save_sub_btn.pack(side="right", padx=(5, 0))

            # "Отмена" — закрывает форму ввода БЕЗ сохранения набранного текста
            cancel_sub_btn = ctk.CTkButton(
                input_sub_frame, text="Отмена", width=90, height=28,
                fg_color="transparent",
                text_color=ACCENT_COLOR,
                border_width=1,
                border_color=ACCENT_COLOR,
                hover_color=EDIT_HOVER_COLOR,
                command=lambda: self._cancel_subtask_add(container_frame, task_id)
            )
            cancel_sub_btn.pack(side="right")

            # "Добавить" — сохраняет подзадачу И ОСТАВЛЯЕТ форму ввода открытой,
            # чтобы удобно было сразу вводить следующую подзадачу подряд
            add_sub_btn = ctk.CTkButton(
                input_sub_frame, text="Добавить", width=90, height=28,
                font=FONT_BUTTON_SMALL,
                fg_color=BUTTON_FG,
                hover_color=BUTTON_HOVER,
                text_color=TOAST_TEXT_COLOR,
                command=lambda e=sub_entry: self._add_subtask_keep_open(e, task_id, container_frame)
            )
            add_sub_btn.pack(side="right", padx=(5, 5))

            # 👇 Поле ввода упаковываем ПОСЛЕДНИМ: все три кнопки уже заняли своё
            # место справа, и sub_entry с expand=True просто дозаполнит остаток
            # слева, не перекрывая и не выталкивая кнопки.
            sub_entry.pack(side="left", fill="x", expand=True, padx=(0, 5))
            sub_entry.focus_set()

            # Горячие клавиши: Enter = "Добавить", Escape = "Отмена"
            sub_entry.bind(
                "<Return>",
                lambda ev, e=sub_entry: self._add_subtask_keep_open(e, task_id, container_frame)
            )
            sub_entry.bind(
                "<Escape>",
                lambda ev: self._cancel_subtask_add(container_frame, task_id)
            )

        # 2. СПИСОК СУЩЕСТВУЮЩИХ ПОДЗАДАЧ ИЗ БАЗЫ
        subtasks_list = get_subtasks_by_task_id(task_id)
        total_subtasks = len(subtasks_list)  # нужно, чтобы узнать, какая строка последняя

        for idx, (sub_id, sub_text, sub_status) in enumerate(subtasks_list):

            is_last_subtask = (idx == total_subtasks - 1)
            row_bottom_padding = 15 if is_last_subtask else 2

            sub_row = ctk.CTkFrame(container_frame, fg_color="transparent")
            sub_row.pack(fill="x", padx=15, pady=(5, row_bottom_padding))

            # Если именно ЭТА подзадача сейчас редактируется — показываем поле ввода вместо чекбокса
            if self._editing_subtask_id == sub_id:
                edit_sub_entry = ctk.CTkEntry(sub_row, font=FONT_INFO, height=26, width=700)
                edit_sub_entry.insert(0, sub_text)
                edit_sub_entry.focus_set()

                # 👇 Порядок .pack(side="right") важен — первый упакованный оказывается
                # САМЫМ ПРАВЫМ. Чтобы получить порядок слева направо [✓ сохранить][❌ отмена]
                # (как [✏️ редактировать][❌ удалить] в обычных строках), сначала
                # упаковываем "❌ Отмена" (она встанет крайней справа),
                # а потом "✓ Сохранить" (встанет левее, на месте "редактировать").

                # ❌ Отменить редактирование — тот же красный, что и "Удалить" основной задачи
                cancel_edit_btn = ctk.CTkButton(
                    sub_row, text="❌", width=26, height=26,
                    fg_color="transparent", text_color=DELETE_ICON_COLOR,
                    hover_color=DELETE_HOVER_COLOR,
                    command=lambda f=container_frame, t_id=task_id: self._cancel_subtask_edit(f, t_id)
                )
                cancel_edit_btn.pack(side="right", padx=(2, 5))
                Tooltip(cancel_edit_btn, "Отменить редактирование")

                # ✔ Сохранить изменённый текст — тот же зелёный, что и "Выполнено" основной задачи
                save_edit_btn = ctk.CTkButton(
                    sub_row, text="✔", width=26, height=26,
                    fg_color="transparent", text_color=DONE_ICON_COLOR,
                    hover_color=DONE_HOVER_COLOR,
                    command=lambda e=edit_sub_entry, s_id=sub_id, f=container_frame, t_id=task_id:
                        self._save_subtask_edit(e, s_id, f, t_id)
                )
                save_edit_btn.pack(side="right", padx=(2, 0))
                Tooltip(save_edit_btn, "Сохранить изменения")

                # Поле ввода упаковываем ПОСЛЕДНИМ — кнопки уже заняли своё место
                # справа, а поле с expand=True дозаполнит оставшееся пространство слева
                edit_sub_entry.pack(side="left", expand=True, padx=(5, 5))
                edit_sub_entry.select_range(0, "end")

                # Enter = сохранить, Escape = отменить (быстрые клавиши, как и у остальных форм)
                edit_sub_entry.bind(
                    "<Return>",
                    lambda ev, e=edit_sub_entry, s_id=sub_id, f=container_frame, t_id=task_id:
                        self._save_subtask_edit(e, s_id, f, t_id)
                )
                edit_sub_entry.bind(
                    "<Escape>",
                    lambda ev, f=container_frame, t_id=task_id: self._cancel_subtask_edit(f, t_id)
                )

            else:
                # --- ОБЫЧНЫЙ ВИД: чекбокс + текст + иконки редактировать/удалить ---

                # Определяем стиль: если выполнено (1) — зачеркнуто или серый цвет
                sub_color = "gray" if sub_status == 1 else INACTIVE_BUTTON_TEXT

                # Переносим длинный текст подзадачи по ширине (~65 символов на строку —
                # почти вплотную к иконкам редактирования/удаления справа),
                # иначе очень длинная строка растягивает карточку и выталкивает
                # иконки редактирования/удаления за пределы видимой области
                wrapped_sub_text = textwrap.fill(sub_text, width=120)

                # Использует чекбокс для отметки выполнения подзадачи
                sub_check = ctk.CTkCheckBox(
                    sub_row,
                    text=wrapped_sub_text,
                    font=FONT_INFO,
                    text_color=sub_color,
                    # fg_color — цвет ЗАЛИВКИ чекбокса, когда он ОТМЕЧЕН (галочка стоит) — зелёный
                    fg_color=DONE_ICON_COLOR,
                    # hover_color — цвет подсветки при наведении мыши
                    hover_color=SUBTASK_CHECK_HOVER,
                    # border_color — цвет рамки, когда чекбокс пустой (серый / темно-серый)
                    border_color = CHECKBOX_BORDER_COLOR,
                    # checkmark_color — цвет самой галочки (белый в обеих темах)
                    checkmark_color = CHECKMARK_COLOR,
                    # При клике на чекбокс меняем статус подзадачи
                )
                sub_check.configure(command=lambda s_id=sub_id, f=container_frame, t_id=task_id, cb=sub_check: self._toggle_subtask(s_id, f, t_id, cb))
                sub_check.pack(side="left", padx=5)
                tooltip_text = "Снять отметку о выполнении" if sub_status == 1 else "Отметить как выполнено"
                Tooltip(sub_check, tooltip_text)

                # Если статус в базе выполненный, ставим галочку в чекбокс
                if sub_status == 1:
                    sub_check.select()

                # 👇 Порядок .pack(side="right") важен: первый упакованный виджет
                # оказывается САМЫМ ПРАВЫМ. Чтобы получить порядок слева направо
                # [✏️ редактировать][❌ удалить], сначала упаковываем "удалить",
                # а уже потом "редактировать" — оно встанет левее.

                # ❌ Удалить подзадачу — те же цвета, что и у "Удалить" основной задачи
                delete_sub_btn = ctk.CTkButton(
                    sub_row, text="❌", width=26, height=26,
                    fg_color="transparent", text_color=DELETE_ICON_COLOR,
                    hover_color=DELETE_HOVER_COLOR,
                    command=lambda s_id=sub_id, f=container_frame, t_id=task_id:
                        self._delete_subtask_click(s_id, f, t_id)
                )
                delete_sub_btn.pack(side="right", padx=(2, 5))
                Tooltip(delete_sub_btn, "Удалить подзадачу")

                # ✏️ Редактировать текст подзадачи — те же цвета, что и у "Редактировать" основной задачи.
                # Показываем эту иконку ТОЛЬКО для невыполненных подзадач (status == 0) —
                # редактировать текст уже выполненной подзадачи незачем, доступно только удаление
                if sub_status == 0:
                    edit_sub_btn = ctk.CTkButton(
                        sub_row, text="✏️", width=26, height=26,
                        fg_color="transparent", text_color=ACCENT_COLOR,
                        hover_color=EDIT_HOVER_COLOR,
                        command=lambda s_id=sub_id, f=container_frame, t_id=task_id:
                        self._start_subtask_edit(s_id, f, t_id)
                    )
                    edit_sub_btn.pack(side="right", padx=(2, 0))
                    Tooltip(edit_sub_btn, "Редактировать подзадачу")

    def _open_subtasks_panel(self, container_frame, task_id):
        """
        Показывает панель подзадач под задачей и заполняет её актуальными данными.

        Используется как "opener" для общего переключателя _toggle_panel
        (см. arrow_btn), поэтому ОБЯЗАТЕЛЬНО возвращает функцию close() —
        именно её вызовет _toggle_panel, если нужно скрыть эту панель
        (повторный клик по стрелке, либо клик по кнопке "Редактировать"/"Перенести").

        container_frame: невидимый фрейм под главной задачей
        task_id: ID главной задачи
        """
        # Каждое новое открытие начинается с чистого вида (без открытой формы добавления)
        self._subtask_add_mode[task_id] = False
        container_frame.pack(fill="x", padx=15, pady=(5, 5))
        self._load_subtasks_container(container_frame, task_id)

        def close_subtasks_panel():
            """Скрывает панель подзадач (вызывается _toggle_panel при закрытии/переключении)."""
            if container_frame.winfo_exists():
                container_frame.pack_forget()

        return close_subtasks_panel

    def _enter_subtask_add_mode(self, container_frame, task_id):
        """Включает режим добавления подзадачи: показывает поле ввода и 3 кнопки."""
        self._subtask_add_mode[task_id] = True
        self._load_subtasks_container(container_frame, task_id)

    def _cancel_subtask_add(self, container_frame, task_id):
        """
        Команда кнопки "Отмена".
        Закрывает форму ввода БЕЗ сохранения набранного текста
        и возвращает панель к обычному виду (кнопка "➕ Добавить подзадачу" + список).
        """
        self._subtask_add_mode[task_id] = False
        self._load_subtasks_container(container_frame, task_id)

    def _commit_subtask_text(self, entry_widget, task_id):
        """
        Общая логика сохранения текста поля ввода как новой подзадачи в базе данных.
        Пустой текст (только пробелы) игнорируется — ничего не сохраняется.
        """
        text = entry_widget.get()
        if text.strip() and not add_subtask(task_id, text):
            self._save_error()
            return False
        return True

    def _add_subtask_keep_open(self, entry_widget, task_id, container_frame):
        """
        Команда кнопки "Добавить".
        Сохраняет введённый текст как новую подзадачу и сразу перерисовывает панель,
        ОСТАВЛЯЯ форму ввода открытой — новая подзадача появляется отдельной
        строкой со своим чекбоксом, а поле ввода готово для следующей подзадачи.
        """
        if not self._commit_subtask_text(entry_widget, task_id):
            return
        self._subtask_add_mode[task_id] = True  # форма ввода остаётся открытой
        self._load_subtasks_container(container_frame, task_id)

    def _save_and_close_subtask(self, entry_widget, task_id):
        """
        Команда кнопки "Сохранить".
        Сохраняет введённый текст (если он не пустой) как последнюю подзадачу,
        а затем полностью ЗАКРЫВАЕТ всю панель подзадач — как повторный клик по ▼.
        Остаётся видна только сама задача, без списка подзадач и без формы ввода.
        """
        if not self._commit_subtask_text(entry_widget, task_id):
            return

        # Сбрасывает режим добавления на будущее открытие панели
        self._subtask_add_mode[task_id] = False

        # Полностью закрываем панель подзадач через общий переключатель:
        # он вызовет close_subtasks_panel() из _open_subtasks_panel (container_frame.pack_forget())
        # и сбросит self._active_panel_key / self._active_panel_close
        self._clear_active_panel()

    def _toggle_subtask(self, subtask_id, container_frame, task_id, checkbox=None):
        """При ошибке возвращает состояние флажка, не уничтожая форму ввода."""
        for s_id, _, current_status in get_subtasks_by_task_id(task_id):
            if s_id == subtask_id:
                if update_subtask_status(subtask_id, 1 if current_status == 0 else 0):
                    self._load_subtasks_container(container_frame, task_id)
                    return
                break
        if checkbox is not None:
            if checkbox.get():
                checkbox.deselect()
            else:
                checkbox.select()
        self._save_error()

    def _start_subtask_edit(self, subtask_id, container_frame, task_id):
        """Включает режим редактирования конкретной подзадачи (показывает поле ввода вместо чекбокса)."""
        self._editing_subtask_id = subtask_id
        self._load_subtasks_container(container_frame, task_id)

    def _cancel_subtask_edit(self, container_frame, task_id):
        """Отменяет редактирование подзадачи без сохранения изменений, возвращает обычный вид строки."""
        self._editing_subtask_id = None
        self._load_subtasks_container(container_frame, task_id)

    def _save_subtask_edit(self, entry_widget, subtask_id, container_frame, task_id):
        """Сохраняет новый текст подзадачи в базу данных и возвращает обычный вид строки."""
        new_text = entry_widget.get().strip()
        if not new_text:
            return
        if not update_subtask_text(subtask_id, new_text):
            self._save_error()
            return
        self._editing_subtask_id = None
        self._load_subtasks_container(container_frame, task_id)

    def _delete_subtask_click(self, subtask_id, container_frame, task_id):
        """Удаляет подзадачу из базы данных и перерисовывает список."""
        if not delete_subtask(subtask_id):
            self._save_error()
            return
        self._load_subtasks_container(container_frame, task_id)

    def _save_task(self):
        """Логика сохранения задачи с учетом цикличности и тегов и времени."""
        text = self.task_entry.get()
        if text.strip():
            importance = 1 if self.important_var.get() else 0

            # --- ЧИТАЕМ ТИП ПОВТОРЕНИЯ ---
            selected__repeat = self.repeat_menu.get()
            # Достаёт системное имя из нашего словарика (например, 'daily')
            repeat_type = self.repeat_options.get(selected__repeat, "none")

            # --- ЧИТАЕМ ВЫБРАННУЮ КАТЕГОРИЮ ---
            selected_category = self.category_menu.get().strip()  # Получили "Здоровье", "Работа" и т.д.
            task_category = "other"  # По умолчанию, если ничего не найдем

            # Проходит по нашему умному словарю с иконками
            for sys_name, data in self.category_options.items():
                # data — это кортеж вида (Pillow_image, "Здоровье")
                if isinstance(data, (tuple, list)) and len(data) > 1:
                    if str(data[1]).strip() == selected_category:
                        task_category = sys_name
                        break
                # На случай, если где-то осталась старая одиночная строка вместо кортежа
                elif str(data).strip() == selected_category:
                    task_category = sys_name
                    break

            # --- ЧИТАЕМ ВРЕМЯ НАПОМИНАНИЯ ---
            if self.time_enable_var.get():
                # Собирает строку формата '14:30'
                task_time = f"{self.hour_menu.get()}:{self.minute_menu.get()}"
            else:
                task_time = "none"

            # Передаёт собранные параметры в add_task
            if add_task(text, self.date_string, importance, repeat_type, task_category, task_time):
                self.task_entry.delete(0, 'end')
                self.repeat_menu.set("Не повторять")  # Сбрасывает меню на значение по умолчанию

                # Сбрасывает OptionMenu через .set() (а не .configure())
                self.category_menu.set("Без тега")
                # Сбрасывает чекбокс "Важно" после сохранения
                self.important_var.set(False)

                self.time_enable_var.set(False)  # Сбрасывает будильник

                # Обновляет список задач на экране
                self._load_tasks()
            else:
                self._save_error()

    def _save_error(self):
        messagebox.showerror("Ошибка сохранения", "Изменение не сохранено. Проверьте доступность базы данных или обновите список.", parent=self)

    def _delete_task(self, task_id):
        """Удаляет задачу и обновляет список."""
        if delete_task(task_id):
            self._load_tasks()
        else:
            self._save_error()

    def _restore_task(self, task_id):
        """Возвращает выполненную задачу обратно в активные (статус 1 -> 0)."""
        if update_task_status(task_id, 0):
            self._load_tasks()
        else:
            self._save_error()

    def _toggle_panel(self, key, opener):
        """
        Общий переключатель для панелей "Редактировать" и "Перенести задачу".

        key — уникальный идентификатор панели, например (task_id, "edit") или (task_id, "move"),
        opener — функция без аргументов, которая СОЗДАЁТ панель и должна вернуть
                 функцию close() для последующего закрытия этой же панели.

        Логика:
        - Если кликнули по той же кнопке, что уже открыта — закрываем панель (как "Отмена").
        - Если открыта ДРУГАЯ панель — сначала закрываем её, потом открываем новую.
        - Если ничего не открыто — просто открываем новую.
        """
        # Клик по уже открытой панели — закрываем её и выходим (повторное нажатие = закрытие)
        if self._active_panel_key == key:
            self._clear_active_panel()
            return

        # Открыта другая панель — закрываем её перед тем как открыть новую
        if self._active_panel_close is not None:
            self._clear_active_panel()

        # Открываем новую панель и запоминаем, как её закрыть
        close_fn = opener()
        self._active_panel_key = key
        self._active_panel_close = close_fn

    def _clear_active_panel(self):
        """Закрывает текущую активную панель (если есть) и сбрасывает состояние."""
        if self._active_panel_close is not None:
            try:
                self._active_panel_close()
            except Exception as e:
                logger.debug(f"DEBUG: Ошибка при закрытии активной панели: {e}")  # ✅
        self._active_panel_key = None
        self._active_panel_close = None

    def _start_edit_task(self, task_id, label_widget, raw_text):
        """
        Для редактирования: заменяет текстовую метку задачи на поле ввода + кнопки Сохранить/Отмена.
        Возвращает функцию close() — она нужна общему переключателю _toggle_panel,
        чтобы можно было закрыть эту панель "снаружи" (например, если открыли перенос).
        """
        parent = label_widget.master           # task_frame — строка с кнопками и текстом
        card_container = parent.master          # родитель строки — сюда добавим панель кнопок снизу

        label_widget.pack_forget()

        # Шрифт для текста задачи, который пользователь видит и редактирует прямо в этой строке
        edit_entry = ctk.CTkEntry(
            parent,
            font=("Roboto", 12)
        )
        edit_entry.insert(0, raw_text)
        edit_entry.pack(side="left", fill="x", expand=True, padx=(5, 10), pady=5)
        edit_entry.focus_set()
        edit_entry.select_range(0, "end")

        # 👇 Панель для блока редактирования с кнопками "Отмена" / "Сохранить" под строкой задачи
        controls_frame = ctk.CTkFrame(card_container, fg_color="transparent")
        controls_frame.pack(fill="x", padx=(5, 5), pady=(5, 5))

        def cleanup():
            """Для редактирования: убирает поле ввода и панель кнопок, возвращает обычную метку текста."""
            if edit_entry.winfo_exists():
                destroy_widget(edit_entry)
            if controls_frame.winfo_exists():
                destroy_widget(controls_frame)
            if label_widget.winfo_exists():
                label_widget.pack(side="left", fill="both", expand=True, padx=(5, 10), pady=5)

        def save(event=None):  # noqa
            """Для редактирования: сохраняет введённый текст задачи в базу и закрывает панель."""
            if not edit_entry.winfo_exists():
                return
            new_text = edit_entry.get().strip()
            if not new_text:
                return
            if not update_task_text(task_id, new_text):
                self._save_error()
                return
            cleanup()
            # Сохранение произошло — панели больше нет — сбрасывает глобальное состояние
            self._active_panel_key = None
            self._active_panel_close = None
            self._load_tasks()

        def cancel(event=None):  # noqa
            """Для редактирования: закрывает панель БЕЗ сохранения изменений."""
            cleanup()
            # Отмена — панели больше нет — сбрасывает глобальное состояние
            self._active_panel_key = None
            self._active_panel_close = None

        save_btn = ctk.CTkButton(
            controls_frame,
            text="Сохранить",
            width=100,
            height=28,
            font=FONT_BUTTON_SMALL,
            text_color=TOAST_TEXT_COLOR,
            fg_color=BUTTON_FG,
            hover_color=BUTTON_HOVER,
            command=save
        )
        save_btn.pack(side="right", padx=(5, 0))

        cancel_btn = ctk.CTkButton(
            controls_frame,
            text="Отмена",
            width=100,
            height=28,
            fg_color="transparent",
            text_color=ACCENT_COLOR,
            border_width=1,
            border_color=ACCENT_COLOR,
            hover_color=EDIT_HOVER_COLOR,
            command=cancel
        )
        cancel_btn.pack(side="right")

        edit_entry.bind("<Return>", save)
        edit_entry.bind("<Escape>", cancel)
        # ⚠️ <FocusOut> убран намеренно: иначе клик по кнопке "Отмена"/"Сохранить"
        # сначала терял бы фокус и срабатывал автосейв раньше, чем нажатие кнопки

        # Функция, которую вызовет _toggle_panel, если нужно закрыть эту панель "снаружи"
        # (например, пользователь нажал кнопку "Перенести" на этой же задаче)
        def close_from_outside():
            """Для редактирования: закрывает панель "снаружи" (например, если открыли другую панель)."""
            cleanup()

        return close_from_outside

    def _show_toast(self, message, duration_ms=2000):
        """
        Показывает лёгкое ненавязчивое уведомление внизу окна задач,
        которое само исчезает через `duration_ms` — без кнопки "ОК"
        и без блокировки интерфейса (в отличие от модального окна).
        """
        # Если предыдущий тост ещё виден — убираем его, чтобы не копились
        # друг на друге при быстром выполнении нескольких задач подряд
        if hasattr(self, "_toast_window") and self._toast_window is not None:
            try:
                destroy_widget(self._toast_window)
            except tk.TclError as exc:
                logger.debug("Окно уведомления уже закрыто: %s", exc)
            self._toast_window = None

        toast = tk.Toplevel(self)
        toast.wm_overrideredirect(True)
        toast.attributes("-topmost", True)

        # какое значение взять — под текущую активную тему приложения
        bg_color = resolve_ctk_color(COLOR_GREEN)  # (светлая тема, тёмная тема)
        fg_color = TOAST_TEXT_COLOR  # белый в обеих темах — резолвить нечего, просто строка

        label = tk.Label(
            toast,
            text=f"  ✔  {message}  ",
            font=FONT_DELETE,
            background=bg_color,
            foreground=fg_color,
            padx=14, pady=8
        )
        label.pack()

        # Позиционирует по центру, снизу окна задач
        self.update_idletasks()
        toast.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - toast.winfo_reqwidth()) // 2
        y = self.winfo_rooty() + self.winfo_height() - toast.winfo_reqheight() - 30
        toast.wm_geometry(f"+{x}+{y}")

        self._toast_window = toast
        # Автоматически скрывает тост через duration_ms миллисекунд.
        # Передаётся сама ссылка на метод (без лямбды) — after() сам её вызовет.
        toast.after(duration_ms, self._hide_toast)  # noqa

    def _hide_toast(self):
        """Уничтожает текущий тост, если он ещё существует."""
        if hasattr(self, "_toast_window") and self._toast_window is not None:
            try:
                destroy_widget(self._toast_window)
            except tk.TclError as exc:
                logger.debug("Окно уведомления уже закрыто: %s", exc)
            self._toast_window = None

    def _mark_as_done(self, task_id):
        """Перенос повторяющейся задачи и завершение выполняются атомарно в БД."""
        if complete_task(task_id):
            self._load_tasks()
            self._show_toast("Добавлено в архив")
        else:
            self._save_error()

    def _show_move_menu(self, task_id, task_frame, card_container):
        """
        Создает и показывает мини-панель для выбора даты переноса строго ПОД строкой задачи.
        Возвращает функцию close() — нужна общему переключателю _toggle_panel,
        чтобы можно было закрыть эту панель "снаружи" (например, если открыли редактирование).
        """
        # 1. Создаёт мини-панель переноса внутри карточки (она не зажата по высоте!)
        menu_frame = ctk.CTkFrame(card_container, fg_color="transparent")
        menu_frame.is_move_menu = True

        # Получает список всех элементов внутри карточки
        all_children = card_container.winfo_children()

        # Находит, на каком месте в списке стоит наша строка задачи (task_frame)
        try:
            task_idx = all_children.index(task_frame)
            # Все элементы, которые идут СТРОГО ПОСЛЕ строки задачи (подзадачи, история и т.д.)
            widgets_below = all_children[task_idx + 1:]
        except ValueError:
            widgets_below = []

        # Временно скрываем с экрана всё, что находится под строкой задачи
        visible_widgets_below = []
        for w in widgets_below:
            if w.winfo_viewable() and w != menu_frame:
                visible_widgets_below.append(w)
                w.pack_forget()

        # 3. Спокойно пакуем меню переноса — теперь оно гарантированно встанет СТРОГО ПОД строкой задачи!
        menu_frame.pack(fill="x", padx=15, pady=5)

        # 4. Возвращает подзадачи и историю на экран — они послушно встанут ниже нашего меню!
        for w in visible_widgets_below:
            # Сначала сохраним их исходные параметры перед pack_forget
            pass

        # --- Наполнение кнопок ---

        # Текстовая подпись слева от кнопок — просто поясняет назначение панели,
        # сама по себе не кликабельна и никакого command у неё нет
        lbl = ctk.CTkLabel(
            menu_frame,
            text="Перенести задачу :",
            font=FONT_MOVE_TASK
        )  # курсив — визуально отличает подпись от кнопок
        lbl.pack(side="left", padx=(5, 5))  # отступ 5px и слева, и справа от подписи

        # Кнопка "На завтра" — переносит задачу на +1 день от текущей даты
        tomorrow_btn = ctk.CTkButton(
            menu_frame,
            text="На завтра",
            width=80,
            height=28,
            font=FONT_BUTTON_SMALL,
            fg_color=BUTTON_FG,     # цвет заливки кнопки
            hover_color=BUTTON_HOVER,  # цвет при наведении курсора
            text_color=TOAST_TEXT_COLOR,                  # цвет текста на кнопке — белый в обеих темах

            # При клике вызываем перенос задачи на 1 день вперёд
            command=lambda: self._execute_task_move(task_id, 1)
        )
        tomorrow_btn.pack(side="left", padx=5)  # отступ 5px с обеих сторон

        # Кнопка "На неделю" — переносит задачу на +7 дней от текущей даты
        week_btn = ctk.CTkButton(
            menu_frame,
            text="На неделю",
            width=80,
            height=28,
            font=FONT_BUTTON_SMALL,
            fg_color=BUTTON_FG,
            hover_color=BUTTON_HOVER,
            text_color=TOAST_TEXT_COLOR,

            # При клике вызываем перенос задачи на 7 дней вперёд
            command=lambda: self._execute_task_move(task_id, 7)
        )
        week_btn.pack(side="left", padx=0)  # без отступа — вплотную к предыдущей кнопке справа

        # Кнопка "Выбрать дату" (календарь)
        # Загружает иконку календаря нужного размера (14x14)
        # noinspection PyBroadException
        cal_icon = self.icons.get("plan")

            # 1. Сначала создаем саму кнопку без аргумента command
        cal_btn = ctk.CTkButton(
            menu_frame,
            text=" Выбрать дату...",
            image=cal_icon,
            compound="left",
            width=100,
            height=28,
            font=FONT_BUTTON_SMALL,
            text_color=TOAST_TEXT_COLOR,
            fg_color=BUTTON_FG,
            hover_color=BUTTON_HOVER,
        )

        # Настраивает command сразу после создания — переменная cal_btn
        # уже существует к этому моменту, поэтому лямбда может на неё сослаться
        cal_btn.configure(
            command=lambda btn=cal_btn: self._open_custom_move_calendar(task_id, btn)
        )

        # 3. Спокойно пакуем её в ряд к остальным кнопкам
        cal_btn.pack(side="left", padx=5)

        # Функция, которую вызовет _toggle_panel, если нужно закрыть эту панель "снаружи"
        # (например, пользователь нажал кнопку "Редактировать" на этой же задаче)
        def close_move_menu():
            if menu_frame.winfo_exists():
                destroy_widget(menu_frame)

        return close_move_menu

    def _execute_task_move(self, task_id, days_to_add):
        """Меняет дату существующей задачи."""
        try:
            new_date = datetime.strptime(self.date_string, "%Y-%m-%d") + timedelta(days=days_to_add)
        except (ValueError, OverflowError):
            logger.exception("Некорректная дата переноса")
            self._save_error()
            return
        if update_task_date(task_id, new_date.strftime("%Y-%m-%d")):
            self._load_tasks()
        else:
            self._save_error()

    def _open_custom_move_calendar(self, task_id, btn):
        """Открывает маленькое окно выбора даты строго под кнопкой 'Выбрать дату'."""
        # Вычисляет экранные координаты кнопки, чтобы окно упало ровно под неё
        x = btn.winfo_rootx()
        y = btn.winfo_rooty() + btn.winfo_height()

        # Создаёт маленькое всплывающее окошко без системных рамок Windows
        cal_win = tk.Toplevel(self)
        cal_win.wm_overrideredirect(True)
        # Сохраняет компактный размер существующего окна выбора даты.
        cal_win.wm_geometry(f"250x270+{x}+{y}")
        cal_win.attributes("-topmost", True)

        # Системная иконка (в заголовке)
        set_window_icon(cal_win, "oly_logo.ico")

        # Задаёт цвет рамки под единый стиль приложения
        border_color = resolve_ctk_color(CALENDAR_BORDER_COLOR)  # (светлая тема, тёмная тема)
        cal_win.configure(bg=border_color)

        # Внутренний контейнер с отступом для рамки.
        # Использовал APP_BG для автоматического переключения фона подложки (белый/графит)
        inner_frame = tk.Frame(cal_win, bg=resolve_ctk_color(APP_BG))
        inner_frame.pack(fill="both", expand=True, padx=1, pady=1)

        calendar_widget = MoveCalendar(inner_frame)
        calendar_widget.pack(fill="both", expand=True, padx=5, pady=5)

        def on_date_selected():
            # Получает выбранную дату в формате 'YYYY-MM-DD'
            selected_date_str = calendar_widget.get_date()

            if update_task_date(task_id, selected_date_str):
                destroy_widget(cal_win)
                self._load_tasks()
            else:
                self._save_error()

        # Кнопка подтверждения выбора
        select_btn = ctk.CTkButton(
            inner_frame,
            text="Перенести",
            height=24,
            font=FONT_DELETE,
            fg_color=BUTTON_FG,
            hover_color=BUTTON_HOVER,
            command=on_date_selected
        )
        select_btn.pack(fill="x", padx=5, pady=(0, 5))

        # Закрывает календарь, если пользователь кликнул мимо него
        # 👇 2. ВМЕСТО НЕГО ВКЛЮЧАЕМ УМНУЮ ПРОВЕРКУ КЛИКА МИМО ОКНА:
        def check_click_outside(event):
            if not cal_win.winfo_exists():
                return
            x, y = cal_win.winfo_rootx(), cal_win.winfo_rooty()
            if not (x <= event.x_root <= x + cal_win.winfo_width()
                    and y <= event.y_root <= y + cal_win.winfo_height()):
                destroy_widget(cal_win)

        owner = self.winfo_toplevel()
        # Tkinter bind возвращает идентификатор только этого обработчика.
        binding = tk.Misc.bind(owner, "<Button-1>", check_click_outside, "+")
        def remove_binding(event):
            if event.widget is cal_win and owner.winfo_exists():
                tk.Misc.unbind(owner, "<Button-1>", binding)
        cal_win.bind("<Destroy>", remove_binding, "+")

        # Закрытие по Escape — дополнительно к закрытию по клику мимо окна
        cal_win.bind("<Escape>", lambda event: destroy_widget(cal_win))
        cal_win.focus_set()
