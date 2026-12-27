import os
from config import ASSETS_DIR, logger
import customtkinter as ctk
from core.database import search_tasks, get_upcoming_tasks
from ui.calendar_widget import CalendarWidget
from datetime import datetime
from PIL import Image
try:
    import winsound
except ImportError:
    winsound = None
from utils.task_categories import get_category_display, IMPORTANT_DOT_COLOR, NORMAL_DOT_COLOR, IMPORTANT_DOT_SIZE
from utils.helpers import get_resource_path, IconManager, Tooltip, set_window_icon, MenuToggleManager
from ui.styles import (APP_BG, FONT_LOGO, ACCENT_COLOR, BUTTON_FG, BUTTON_HOVER, FONT_THEME_SWITCH,
                       FONT_MONTH, FRAME_BG, COLOR_RED, FONT_DELETE, DELETE_HOVER_COLOR, FONT_UPCOMING_HEADER, ICON_TEXT_COLOR,
                       INACTIVE_BUTTON_FG, BORDER_COLOR, FONT_EMPTY_STATE, FONT_CASE, MONTH_BUTTON_HOVER,
                       OVERDUE_DATE_COLOR, FONT_DATE, FONT_TASKS, COLOR_AMBER,
                       FONT_INFO, INACTIVE_BUTTON_TEXT, SEARCH_RESULT_HOVER_COLOR,
                       MENU_FG_COLOR, MENU_TEXT_COLOR, ARROW_BUTTON_NORMAL, ARROW_BUTTON_HOVER)
from ui.task_window import TaskWindow
from core.alarms import AlarmPoller
from utils.tk_lifecycle import ManagedRoot, ManagedToplevel, destroy_widget


THEME_MODES = {"System": "system", "Light": "light", "Dark": "dark"}


class MainWindow(ManagedRoot):
    """
    Главное окно Oly.
    Центрируется при старте, поддерживает изменение размеров.
    """

    def __init__(self):
        """Инициализирует главное окно: дату, размеры/позицию окна, иконки и строит интерфейс."""
        super().__init__()
        self._alarm_poller = AlarmPoller()
        self._alert_windows = set()
        self._closing = False
        logger.info("Запуск приложения Oly")

        # Текущая дата — нужна календарю, чтобы знать, какой месяц/год показать при старте
        self.current_date = datetime.now()
        self.month = self.current_date.month
        self.year = self.current_date.year

        # --- Настройки окна ---
        self.title("Oly Organizer")

        # Начальный размер окна
        window_width = 1230
        window_height = 900

        # Центрирование окна на экране пользователя
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()

        x = (screen_width // 2) - (window_width // 2)
        y = (screen_height // 2) - (window_height // 2)

        self.geometry(f"{window_width}x{window_height}+{x}+{y}")
        self.minsize(800, 600)  # Ограничивает минимальный размер, чтобы календарь не "схлопнулся"
        self.maxsize(1400, 1000)
        self.configure(fg_color=APP_BG)

        # Системная иконка (в заголовке)
        set_window_icon(self, "oly_logo.ico")

        # Загрузка иконок для поиска
        self.search_icon = ctk.CTkImage(
            light_image=Image.open(os.path.join(ASSETS_DIR, "icons", "search_find_lupa.png")),
            dark_image=Image.open(os.path.join(ASSETS_DIR, "icons", "search_find_lupa.png")),
            size=(24, 24)  # размер для отображения в строке "Ничего не найдено"
        )

        self.detective_icon = ctk.CTkImage(
            light_image=Image.open(os.path.join(ASSETS_DIR, "icons", "mandetective.png")),
            dark_image=Image.open(os.path.join(ASSETS_DIR, "icons", "mandetective.png")),
            size=(16, 16)  # размер для кнопок результатов
        )

        # Дочернее окно задач: изначально закрыто, поэтому ссылка на него пустая (None)
        self.task_win = None

        # Путь к папке с иконками. Подключаем глобальный путь к ресурсам из config.py
        ICONS_DIR = os.path.join(ASSETS_DIR, "icons")

        self.load_icon = lambda name: ctk.CTkImage(
            light_image=Image.open(os.path.join(ICONS_DIR, name)),
            dark_image=Image.open(os.path.join(ICONS_DIR, name)),
            size=(14, 14)
        )

        # Загружает все иконки категорий одним словарём (кэшируются в IconManager)
        self.icons = IconManager.get_icons_dict(size=(14, 14))

        # Строит весь интерфейс окна
        self._setup_ui()

    def _setup_ui(self):
        """Строит всю разметку интерфейса: шапку, поиск, календарь и панель ближайших напоминаний."""
        # Регистрирует шрифтовые иконки Font Awesome 4
        try:
            ctk.FontManager.load_font(get_resource_path("assets/fonts/fontawesome-webfont.ttf"))
        except Exception as font_err:
            logger.error(f"Не удалось загрузить шрифт иконок: {font_err}")

        # --- ВЕРХНЯЯ ГЛАВНАЯ ПАНЕЛЬ (ШАПКА) ---
        self.top_header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.top_header_frame.pack(fill="x", padx=30, pady=15)

        # Переменная для хранения всплывающего окна результатов поиска
        self.search_results_window = None

        # ЛЕВАЯ ЧАСТЬ ШАПКИ: живые часы
        self.time_label = ctk.CTkLabel(
            self.top_header_frame,
            text="00:00:00",
            font=FONT_LOGO,
            text_color=ICON_TEXT_COLOR
        )
        self.time_label.pack(side="left", anchor="center")
        self._update_clock()  # Запускает тиканье часов

        # ПРАВАЯ ЧАСТЬ ШАПКИ: системная, светлая или тёмная тема.
        # ПРАВАЯ ЧАСТЬ ШАПКИ: выбор темы
        self.theme_frame = ctk.CTkFrame(
            self.top_header_frame,
            fg_color="transparent"
        )
        self.theme_frame.pack(side="right", anchor="center")

        self.theme_label = ctk.CTkLabel(
            self.theme_frame,
            text="Тема:",
            font=FONT_THEME_SWITCH,
            text_color=MENU_TEXT_COLOR,
            height=20
        )
        self.theme_label.pack(anchor="w", pady=(0, 2))

        self.theme_menu = ctk.CTkOptionMenu(
            self.theme_frame,
            values=list(THEME_MODES),
            width=135,
            height=28,
            font=FONT_THEME_SWITCH,
            dropdown_font=FONT_THEME_SWITCH,
            fg_color=MENU_FG_COLOR,
            button_color=ARROW_BUTTON_NORMAL,
            button_hover_color=ARROW_BUTTON_HOVER,
            text_color=MENU_TEXT_COLOR,
            command=self._toggle_theme,
        )
        self.theme_menu.set("System")
        self.theme_menu.pack()
        MenuToggleManager(self.theme_menu)

        # ЦЕНТРАЛЬНАЯ ЧАСТЬ ШАПКИ: логотип и название приложения
        # Контейнер для центра — нужен, чтобы выровнять картинку СЛЕВА от текста
        self.logo_combined_frame = ctk.CTkFrame(self.top_header_frame, fg_color="transparent")
        # expand=True центрирует этот фрейм между левым и правым краем шапки
        self.logo_combined_frame.pack(expand=True, anchor="center")

        self.logo_text = ctk.CTkLabel(
            self.logo_combined_frame,
            text="Oly",
            font=FONT_LOGO,
            text_color=ACCENT_COLOR
        )
        self.logo_text.pack(side="left")

        # --- Блок поиска и панель управления календарём ---
        self.nav_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.nav_frame.pack(fill="x", padx=30, pady=(10, 10))

        # СЛЕВА: строка поиска (встаёт ровно под часами)
        self.search_entry = ctk.CTkEntry(
            self.nav_frame,
            placeholder_text="🔍 Найти задачу...",
            width=180,
            height=28,
            font=FONT_THEME_SWITCH
        )
        self.search_entry.pack(side="left", anchor="center")
        # Привязывает живой поиск: результаты обновляются при каждом нажатии клавиши
        self.search_entry.bind("<KeyRelease>", self._on_search_type)

        # --- КНОПКА ОЧИСТКИ ПОИСКА ('X' внутри поля ввода) ---
        self.clear_search_btn = ctk.CTkButton(
            self.search_entry,  # Встроена прямо внутрь текстового поля
            text="✕",
            width=18,
            height=18,
            font=FONT_DELETE,
            fg_color="transparent",  # В покое кнопка полностью прозрачная
            text_color=COLOR_RED,
            # При наведении фон становится чуть светлее: мягкий розовый в светлой теме, графитовый в тёмной
            hover_color=DELETE_HOVER_COLOR,
            corner_radius=4,
            command=self._clear_search_field  # При клике стирает текст поиска
        )

        # ПО ЦЕНТРУ: блок переключения месяцев
        # Отдельный внутренний контейнер для стрелочек и названия месяца
        self.month_switch_frame = ctk.CTkFrame(self.nav_frame, fg_color="transparent")
        # expand=True заставляет этот контейнер занять строго центральное положение
        self.month_switch_frame.place(relx=0.5, rely=0.5, anchor="center")

        # Кнопка "Назад" (влево) внутри центрального контейнера
        self.prev_btn = ctk.CTkButton(
            self.month_switch_frame, text="◀", width=30, height=28,
            command=self._prev_month, fg_color="transparent",
            text_color=ACCENT_COLOR,
            hover_color=MONTH_BUTTON_HOVER
        )
        self.prev_btn.pack(side="left", padx=5)

        # Название текущего месяца по центру
        self.month_label = ctk.CTkLabel(
            self.month_switch_frame, text=self._get_month_name(), font=FONT_MONTH
        )
        self.month_label.pack(side="left", padx=15)

        # Кнопка "Вперёд" (вправо) внутри центрального контейнера
        self.next_btn = ctk.CTkButton(
            self.month_switch_frame, text="▶", width=30, height=28,
            command=self._next_month, fg_color="transparent",
            text_color=ACCENT_COLOR,
            hover_color=MONTH_BUTTON_HOVER
        )
        self.next_btn.pack(side="left", padx=5)

        # СПРАВА: невидимая заглушка такой же ширины, что и поле поиска слева —
        # без неё блок переключения месяцев сместился бы от истинного центра окна
        self.balancer_frame = ctk.CTkFrame(self.nav_frame, width=180, height=1, fg_color="transparent")
        self.balancer_frame.pack(side="right")

        # Создаёт сам виджет календаря (сетку дней месяца)
        self.calendar_view = CalendarWidget(self, self.month, self.year)
        self.calendar_view.pack(
            side="top",       # Прижат к верхней стороне
            anchor="center",  # Но внутри этой стороны центрирован по горизонтали
            pady=(10, 0),
            padx=20
        )

        # Сразу заполняет календарь числами текущего месяца при старте приложения
        self.calendar_view.update_dates(self.month, self.year)

        # --- НИЖНЯЯ ПАНЕЛЬ: БЛИЖАЙШИЕ НАПОМИНАНИЯ ---
        # Контейнер для заголовка панели — нужен, чтобы эмодзи ⏳ и текст
        # заголовка можно было покрасить в РАЗНЫЕ цвета (у одного CTkLabel
        # весь текст всегда одного цвета, поэтому делим на два лейбла)
        self.upcoming_header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.upcoming_header_frame.pack(anchor="w", padx=30, pady=(10, 0))

        # Иконка ⏳ — цвет как у часов на главном экране (серый, под тему)
        self.upcoming_icon_label = ctk.CTkLabel(
            self.upcoming_header_frame,
            text="⏳",
            font=FONT_UPCOMING_HEADER,
            text_color=ICON_TEXT_COLOR
        )
        self.upcoming_icon_label.pack(side="left", padx=(0, 5))

        # Текст заголовка панели — тот же цвет, что и у иконки и часов
        self.upcoming_label = ctk.CTkLabel(
            self.upcoming_header_frame,
            text="Ближайшие напоминания:",
            font=FONT_UPCOMING_HEADER,
            text_color=ICON_TEXT_COLOR
        )
        self.upcoming_label.pack(side="left")

        # --- ПАНЕЛЬ КНОПОК-ФИЛЬТРОВ ПО КАТЕГОРИЯМ ---
        self.filter_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.filter_frame.pack(anchor="w", padx=30, pady=(5, 5))

        # Текущий активный фильтр (по умолчанию — показываются все задачи)
        self.current_filter = "all"
        # Хранит ссылки на все кнопки-фильтры, чтобы менять им цвет при переключении
        self.filter_buttons = {}

        # Название кнопки, её системный тег (как в базе данных) и файл иконки
        all_filters = [
            ("Все", "all", "plan.png"),
            ("Важно", "important", "important.png"),
            ("Работа", "work", "work.png"),
            ("Дом", "home", "home.png"),
            ("Здоровье", "health", "health.png"),
            ("Отдых", "rest", "rest.png"),
            ("Спорт", "sport", "sport.png"),
            ("Учеба", "study", "study.png"),
            ("Покупки", "shop", "shop.png"),
            ("Финансы", "finance", "finance.png"),
            ("Звонки", "calls", "calls.png"),
            ("Встречи", "meetings", "meetings.png"),
            ("Другое", "other", "other.png")
        ]

        # Наполняет панель кнопками-фильтрами из единого списка all_filters
        for display_name, sys_name, img_file in all_filters:
            btn_image = None

            # Если для кнопки задан файл картинки — загружает его через центральный ASSETS_DIR
            if img_file:
                img_path = os.path.join(ASSETS_DIR, "icons", img_file)
                try:
                    pil_img = Image.open(img_path)
                    # Ресайз с фильтром Resampling.LANCZOS убирает любые рваные пиксели
                    pil_img = pil_img.resize((16, 16), Image.Resampling.LANCZOS)
                    btn_image = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(16, 16))
                except Exception as img_err:
                    logger.error(f"Не удалось загрузить иконку {img_file}: {img_err}")

            # --- 👇 Создаёт кнопку фильтра под текстом "Ближайшие напоминания" ---
            # УПРАВЛЕНИЕ ЦВЕТОМ КНОПОК-ФИЛЬТРОВ:
            btn = ctk.CTkButton(
                self.filter_frame,
                text=display_name,
                image=btn_image,
                compound="left",  # Картинка встаёт строго СЛЕВА от текста кнопки
                width=84,
                height=24,
                font=FONT_CASE,
                fg_color=BUTTON_FG if sys_name == "all" else INACTIVE_BUTTON_FG,
                text_color="white" if sys_name == "all" else INACTIVE_BUTTON_TEXT,
                hover_color=BUTTON_HOVER,
                command=lambda name=sys_name: self._change_upcoming_filter(name)
            )
            btn.pack(side="left", padx=2)
            self.filter_buttons[sys_name] = btn

        # Создаёт прокручиваемую панель со списком ближайших задач
        self.upcoming_panel = ctk.CTkScrollableFrame(
            self,
            fg_color=FRAME_BG,
            border_width=1,
            border_color=BORDER_COLOR
        )
        # Отключает propagation именно у внутреннего холста виджета —
        # это сохранит контент видимым, но запретит Tkinter улетать в бесконечный ресайз
        parent_canvas = getattr(self.upcoming_panel, "_parent_canvas", None)
        if parent_canvas:
            parent_canvas.pack_propagate(False)

        self.upcoming_panel.pack(fill="both", expand=True, padx=20, pady=(5, 20))
        # Заполняет панель задачами сразу при старте приложения
        self.update_upcoming_panel()

    def _get_month_name(self):
        """ Возвращает строку типа 'Май 2026' """
        russian_months = [
            "", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
            "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"
        ]
        return f"{russian_months[self.month]} {self.year}"

    def _prev_month(self):
        """Переключает календарь на один месяц назад (с переходом на предыдущий год при январе)."""
        if self.month == 1:
            self.month = 12
            self.year -= 1
        else:
            self.month -= 1
        logger.info(f"Переход к {self.month}.{self.year}")
        # Обновляет текст заголовка месяца
        self.month_label.configure(text=self._get_month_name())
        # Обновляет саму сетку календаря под новый месяц/год
        self.calendar_view.update_dates(self.month, self.year)

    def _next_month(self):
        """Переключает календарь на один месяц вперёд (с переходом на следующий год при декабре)."""
        if self.month == 12:
            self.month = 1
            self.year += 1
        else:
            self.month += 1
        logger.info(f"Переход к {self.month}.{self.year}")
        # Обновляет текст заголовка месяца
        self.month_label.configure(text=self._get_month_name())
        # Обновляет саму сетку календаря под новый месяц/год
        self.calendar_view.update_dates(self.month, self.year)

    def _update_calendar(self):
        """Обновляет текст заголовка месяца и перерисовывает сетку календаря."""
        self.month_label.configure(text=self._get_month_name())
        self.calendar_view.update_dates(self.month, self.year)

    def open_task_window(self, date_string):
        """
        Метод для вызова окна задач.
        date_string: строка даты в формате 'YYYY-MM-DD'.
        Открывает окно задач и вешает хук на его закрытие.
        """
        logger.info(f"Запрос на открытие окна задач для даты: {date_string}")

        # Создаёт экземпляр окна задач
        self.task_win = TaskWindow(self, date_string)

        # Принудительно поднимает окно поверх всех и забирает фокус.
        # Одного .focus() часто недостаточно на Windows из-за защиты
        # от "кражи фокуса" — окно может остаться позади главного.
        self.task_win.lift()
        self.task_win.attributes("-topmost", True)
        # noinspection PyTypeChecker
        task_window = self.task_win
        task_window.after(50, lambda: task_window.attributes("-topmost", False))
        self.task_win.focus_force()

        self.task_win.bind("<Destroy>", lambda event: self._on_task_window_close(event))

    def _on_task_window_close(self, event):
        """Срабатывает при закрытии окна задач и обновляет сетку календаря."""
        if event.widget != self.task_win:
            return

        # Если приложение (или главное окно) само сейчас уничтожается —
        # обновлять календарь не нужно и небезопасно
        if self._closing or not self.winfo_exists():
            return
        if not hasattr(self, "calendar_view") or not self.calendar_view.winfo_exists():
            return

        logger.info("Окно задач закрыто, принудительно обновляем календарь")
        self.calendar_view.update_dates(self.month, self.year)
        self.update_upcoming_panel()

    def update_upcoming_panel(self):
        """Загружает и отрисовывает ближайшие задачи в нижней панели."""
        # Получаем сегодняшнюю дату в формате 'YYYY-MM-DD' — нужна для проверки просрочки
        today_str = datetime.now().strftime("%Y-%m-%d")

        # 1. Очищаем старые виджеты из панели перед перерисовкой
        for widget in self.upcoming_panel.winfo_children():
            destroy_widget(widget)

        # Перекидывает ползунок прокрутки на самый верх (в позицию 0.0),
        # чтобы после обновления список всегда открывался сверху, а не там,
        # где пользователь листал его в прошлый раз
        try:
            # Безопасно извлекаем холст через getattr, гасим предупреждение PyCharm!
            parent_canvas = getattr(self.upcoming_panel, "_parent_canvas", None)
            if parent_canvas:
                parent_canvas.yview_moveto(0.0)
        except Exception as scroll_err:
            logger.warning(f"Не удалось сбросить скролл панели (возможно, она еще не отрисовалась): {scroll_err}")

        # 2. Получает данные из базы с умной фильтрацией "Важно"
        upcoming_tasks = get_upcoming_tasks(limit=50, category_filter=self.current_filter)

        if not upcoming_tasks:
            # Если дел нет, пишет текст (разный для обычного и "важного" фильтра)
            empty_lbl = ctk.CTkLabel(
                self.upcoming_panel,
                text="🎉 Нет близких задач! Можно отдыхать!" if self.current_filter != "important" else "🔥 Нет важных задач! Отличная работа!",
                font=FONT_EMPTY_STATE,
                text_color=ICON_TEXT_COLOR
            )
            empty_lbl.pack(pady=20)
            return

        # 3. Отрисовывает задачи — одна строка на каждую ближайшую задачу
        for text, date_str, importance, task_category, task_time in upcoming_tasks:
            # Превращает '2026-05-15' в красивый формат '15.05.2026'
            try:
                date_obj = datetime.strptime(date_str, "%Y-%m-%d")
                formatted_date = date_obj.strftime("%d.%m.%Y")
            except ValueError as date_err:
                logger.warning(f"Нетипичный формат даты '{date_str}', оставляем как есть: {date_err}")
                formatted_date = date_str

            # Контейнер для одной строки задачи
            item_frame = ctk.CTkFrame(self.upcoming_panel, fg_color=FRAME_BG, height=35)
            item_frame.pack(fill="x", padx=10, pady=3)
            item_frame.pack_propagate(False)
            # Курсор-рука на всей строке — визуальный намёк, что она кликабельна
            # (дочерние CTkLabel без своего cursor наследуют этот же курсор от родителя)
            item_frame.configure(cursor="hand2")

            # --- КАТЕГОРИЯ ЗАДАЧИ (единая логика, utils/task_categories.py) ---
            badge_text, badge_color, icon_key = get_category_display(task_category)
            current_icon = self.icons[icon_key]
            date_color = "gray"

            # ВЫСШИЙ ПРИОРИТЕТ: Если дата задачи МЕНЬШЕ сегодняшней — она ПРОСРОЧЕНА!
            if date_str < today_str:
                current_icon = self.icons["attention"]
                badge_text = " ДОЛГ!"
                badge_color = COLOR_AMBER
                date_color = OVERDUE_DATE_COLOR

            # Плашка категории — иконка (PNG) + короткий текст (например, "ДОЛГ!", "Работа")
            badge = ctk.CTkLabel(
                item_frame,
                text=badge_text,
                image=current_icon,
                compound="left",
                font=FONT_CASE,
                text_color="white",
                fg_color=badge_color,
                corner_radius=6,
                width=90,
                height=22
            )
            badge.pack(side="left", padx=10, pady=6)

            # --- ИНДИКАТОР ПРИОРИТЕТА (круглые точки) ---
            # Зелёная точка — обычная задача, красная — важная
            dot_color = IMPORTANT_DOT_COLOR if importance == 1 else NORMAL_DOT_COLOR

            dot_frame = ctk.CTkFrame(
                item_frame,
                width=IMPORTANT_DOT_SIZE,
                height=IMPORTANT_DOT_SIZE,
                corner_radius=IMPORTANT_DOT_SIZE // 2,
                fg_color=dot_color,
                border_width=0
            )

            # Фиксирует размеры, чтобы менеджер геометрии не сжимал круг
            dot_frame.pack_propagate(False)
            dot_frame.pack(side="left", padx=(0, 5), pady=6)

            Tooltip(dot_frame, "Важная задача" if importance == 1 else "Обычная задача")

            # Дата задачи — красным/оранжевым, если просрочена (см. date_color выше)
            date_lbl = ctk.CTkLabel(
                item_frame, text=formatted_date,
                font=FONT_DATE, text_color=date_color
            )
            date_lbl.pack(side="left", padx=5)

            # --- ФОРМАТИРОВАНИЕ ВРЕМЕНИ ДЛЯ ГЛАВНОГО ЭКРАНА ---
            if task_time != "none":
                # С иконкой времени
                time_icon = self.icons.get("time")  # иконка из assets/icons/time.png
                text_lbl = ctk.CTkLabel(
                    item_frame,
                    text=f" {task_time} {text}",
                    image=time_icon,
                    compound="left",
                    font=FONT_TASKS
                )
            else:
                # Без времени
                text_lbl = ctk.CTkLabel(
                    item_frame,
                    text=f"— {text}",
                    font=FONT_TASKS
                )
            text_lbl.pack(side="left", padx=10)

            # --- КЛИК: ОТКРЫВАЕТ ОКНО ЗАДАЧ НА ЭТУ ДАТУ ---
            # Кликабельны все элементы строки: плашка категории, дата и текст задачи —
            # у всех одинаковый курсор-рука (см. item_frame выше), клик и подсказка
            # работают одинаково на любой из этих трёх зон
            for clickable_widget in (badge, date_lbl, text_lbl):
                clickable_widget.bind("<Button-1>", lambda e, d=date_str: self.open_task_window(d))
                Tooltip(clickable_widget, "Открыть задачу")

    def _update_clock(self):
        """Обновляет время на часах и проверяет будильник каждую минуту."""
        now = datetime.now()
        # Обновляет текст часов текущим временем компьютера
        current_time = now.strftime("%H:%M:%S")
        self.time_label.configure(text=current_time)

        try:
            self._alarm_poller.poll(now, self._trigger_alarm_alert)
        finally:
            if not self._closing:
                self.after(1000, self._update_clock)

    def _toggle_theme(self, selection):
        """Системная тема следует Windows; ручной выбор действует до перезапуска."""
        mode = THEME_MODES[selection]
        ctk.set_appearance_mode(mode)
        logger.info("Выбрана тема: %s", selection)

    def _on_search_type(self, event):  # noqa
        """Срабатывает при каждом изменении текста в поле поиска."""
        # Берёт текст, убирает пробелы по краям и переводит в нижний регистр
        query = self.search_entry.get().strip().lower()

        # --- ДИНАМИЧЕСКИЙ ПОКАЗ/СКРЫТИЕ КНОПКИ 'Х' ---
        if query:
            # Размещает иконку крестика идеально по центру правого края поля ввода
            self.clear_search_btn.place(relx=1.0, rely=0.5, x=-22, anchor="center")
        else:
            self.clear_search_btn.place_forget()

        # Если поле пустое или короче 2-х символов — закрывает окно результатов и выходит
        if not query or len(query) < 2:  # Начинает искать от 2-х символов
            if self.search_results_window and self.search_results_window.winfo_exists():
                self.search_results_window.destroy()
            return

        # Получает данные из функции поиска в database.py
        found_tasks = search_tasks(query)

        # Если окно результатов ещё не создано — создаёт его (Toplevel)
        if not self.search_results_window or not self.search_results_window.winfo_exists():
            self.search_results_window = ManagedToplevel(self)
            self.search_results_window.title("Результаты поиска")
            self.search_results_window.attributes("-topmost", True)
            self.search_results_window.configure(fg_color=self.cget("fg_color"))

            # Системная иконка (в заголовке) — с задержкой
            search_window = self.search_results_window
            search_window.after(250, lambda: set_window_icon(search_window, "oly_logo.ico"))  # noqa

            # Размещает окно результатов ровно под полем поиска
            x = self.search_entry.winfo_rootx()
            y = self.search_entry.winfo_rooty() + 35
            self.search_results_window.geometry(f"350x250+{x}+{y}")
            self.search_results_window.resizable(False, False)

            # Прокручиваемый фрейм внутри окна результатов
            self.search_scroll = ctk.CTkScrollableFrame(self.search_results_window, fg_color="transparent")
            self.search_scroll.pack(fill="both", expand=True, padx=5, pady=5)

        # Очищает старые результаты в окне перед отрисовкой новых
        for widget in self.search_scroll.winfo_children():
            destroy_widget(widget)

        if not found_tasks:
            # Контейнер для центрирования
            container = ctk.CTkFrame(self.search_scroll, fg_color="transparent")
            container.pack(expand=True, fill="both", pady=20)

            # Иконка
            icon_lbl = ctk.CTkLabel(container, image=self.search_icon, text="")
            icon_lbl.pack(pady=(0, 5))

            # Текст
            lbl = ctk.CTkLabel(
                container,
                text="Ничего не найдено",
                font=FONT_EMPTY_STATE,
                text_color=ICON_TEXT_COLOR
            )
            lbl.pack()
            return

        # Выводит найденные задачи списком кнопок
        for text, date_str, importance in found_tasks:
            # Форматирует дату из 'YYYY-MM-DD' в привычный вид 'DD.MM.YYYY'
            try:
                date_obj = datetime.strptime(date_str, "%Y-%m-%d")
                formatted_date = date_obj.strftime("%d.%m.%Y")
            except ValueError as date_err:
                logger.warning(f"Нетипичный формат даты '{date_str}', оставляем как есть: {date_err}")
                formatted_date = date_str

            item_btn = ctk.CTkButton(
                self.search_scroll,
                text=f"{formatted_date} — {text}",
                image=self.detective_icon,  # <-- иконка слева
                compound="left",  # <-- иконка слева от текста
                font=FONT_INFO,
                anchor="w",
                fg_color=FRAME_BG,
                text_color=INACTIVE_BUTTON_TEXT,
                hover_color=SEARCH_RESULT_HOVER_COLOR,
                command=lambda d=date_str: self._go_to_searched_date(d)
            )
            item_btn.pack(fill="x", pady=2, padx=2)

    def _go_to_searched_date(self, date_string):
        """Переключает календарь на дату найденной задачи и открывает окно дел."""
        try:
            date_obj = datetime.strptime(date_string, "%Y-%m-%d")
            # Меняет текущий месяц и год в главном окне на дату найденной задачи
            self.month = date_obj.month
            self.year = date_obj.year

            # Обновляет календарную сетку под новую дату
            self.month_label.configure(text=self._get_month_name())
            self.calendar_view.update_dates(self.month, self.year)

            # Закрывает окно поиска
            if self.search_results_window:
                self.search_results_window.destroy()

            # И сразу же открывает окно задач для этого дня
            self.open_task_window(date_string)
        except Exception as e:
            logger.error(f"Ошибка перехода по результату поиска: {e}")

    def _trigger_alarm_alert(self, task_text, importance, category):
        """Создаёт всплывающее окно-напоминание по центру экрана со звуковым сигналом."""
        # Звук запускается после успешного создания окна.
        # Создаёт компактное окно поверх всех остальных
        alert_win = ManagedToplevel(self)
        try:
            alert_win.title("Oly — Напоминание! ⏰")
            alert_win.attributes("-topmost", True)

            # Системная иконка (в заголовке)
            set_window_icon(alert_win, "oly_logo.ico")

            # Центрирует окно напоминания на экране
            screen_w = alert_win.winfo_screenwidth()
            screen_h = alert_win.winfo_screenheight()
            win_w, win_h = 350, 180
            x = (screen_w - win_w) // 2
            y = (screen_h - win_h) // 2
            alert_win.geometry(f"{win_w}x{win_h}+{x}+{y}")
            alert_win.resizable(False, False)

            # Выбирает цвет рамки в зависимости от важности задачи
            border_c = COLOR_RED if importance == 1 else ACCENT_COLOR

            main_frame = ctk.CTkFrame(alert_win, fg_color=FRAME_BG, border_width=2, border_color=border_c)
            main_frame.pack(fill="both", expand=True, padx=10, pady=10)

            # Текст заголовка
            title_lbl = ctk.CTkLabel(main_frame, text="⏰ Время пришло!", font=FONT_EMPTY_STATE, text_color=border_c)
            title_lbl.pack(pady=(10, 5))

            # Текст самой задачи
            task_lbl = ctk.CTkLabel(main_frame, text=task_text, font=FONT_TASKS, wraplength=300)
            task_lbl.pack(pady=10, padx=10)

            # НАСТРОЙКА КНОПКИ ОК ВНУТРИ АЛЕРТА
            def on_ok_click():
                alert_win.destroy()

            def on_destroy(event):
                if event.widget is alert_win:
                    self._alert_windows.discard(alert_win)
                    if not self._alert_windows:
                        self._stop_alarm_sound()

            alert_win.bind("<Destroy>", on_destroy, "+")

            # 👇 🌟 ИСПРАВЛЕНО: ПЕРЕХВАТ КЛИКА НА СИСТЕМНЫЙ КРЕСТИК ОКНА! 🌟
            # Если юзер закроет окно на крестик, программа вызовет функцию on_ok_click и звук на 100% замолкнет!
            alert_win.protocol("WM_DELETE_WINDOW", on_ok_click)

            ok_btn = ctk.CTkButton(
                main_frame,
                text="Хорошо",
                width=100,
                fg_color=BUTTON_HOVER,
                command=on_ok_click)
            ok_btn.pack(pady=(5, 10))

            self._alert_windows.add(alert_win)
            self._start_alarm_sound()
        except Exception:
            destroy_widget(alert_win)
            raise

    def _start_alarm_sound(self):
        if winsound is not None:
            try:
                sound_path = get_resource_path(os.path.join("assets", "sounds", "pyk-toon-n-n.wav"))
                winsound.PlaySound(sound_path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
                return
            except (RuntimeError, OSError):
                logger.exception("Не удалось воспроизвести звук напоминания")
        try:
            self.bell()
        except Exception:
            logger.exception("Не удалось подать резервный звуковой сигнал")

    def _stop_alarm_sound(self):
        if winsound is not None:
            try:
                winsound.PlaySound(None, 0)
            except (RuntimeError, OSError):
                logger.exception("Не удалось остановить звук напоминания")

    def destroy(self):
        self._closing = True
        self._stop_alarm_sound()
        super().destroy()


    def _change_upcoming_filter(self, filter_name):
        """Переключает текущий фильтр категорий и обновляет панель."""
        if self.current_filter == filter_name:
            return  # Если нажали на уже активный фильтр, ничего не делает

        self.current_filter = filter_name

        # Перекрашивает кнопки: активная — фиолетовая (как "Отмена"/"Добавить"
        # в окне задач), остальные — блёклые серые. У всех кнопок при наведении
        # используется один и тот же фиолетовый hover-цвет (задан ещё при создании
        # кнопок и не меняется здесь).
        for sys_name, btn in self.filter_buttons.items():
            if sys_name == filter_name:
                btn.configure(fg_color=BUTTON_FG, text_color="white")
            else:
                btn.configure(fg_color=INACTIVE_BUTTON_FG, text_color=INACTIVE_BUTTON_TEXT)

        # Принудительно обновляет список задач внизу с учётом нового фильтра
        self.update_upcoming_panel()

    def _clear_search_field(self):
        """Полностью очищает строку поиска и скрывает кнопку 'Х'."""
        self.search_entry.delete(0, 'end')      # Стирает текст
        self.clear_search_btn.place_forget()    # Прячет кнопку "Х"

        # Закрывает всплывающее окно результатов поиска
        if self.search_results_window and self.search_results_window.winfo_exists():
            self.search_results_window.destroy()
