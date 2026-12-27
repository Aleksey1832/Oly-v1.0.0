import os
import sys
import logging
from PIL import Image, ImageTk
import tkinter as tk
import customtkinter as ctk
import time
from weakref import ref
from utils.tk_lifecycle import destroy_widget
from ui.styles import (TOOLTIP_BG, TOOLTIP_BORDER, TOOLTIP_TEXT, FONT_TOOLTIP, DROPDOWN_BG, DROPDOWN_TEXT,
                       DROPDOWN_HOVER_SCROLL, DROPDOWN_BORDER, DROPDOWN_BORDER_NATIVE, ARROW_BUTTON_NORMAL,
                       ARROW_BUTTON_HOVER, FONT_DROPDOWN_ROW, DROPDOWN_HOVER_NATIVE, FONT_THEME_SWITCH, BUTTON_FG,
                       COLOR_TEXT_BRIGHT, COLOR_TEXT_DIM)


logger = logging.getLogger("Oly")


# def get_resource_path(relative_path):
#     """ Получает абсолютный путь к ресурсам (нужно для сборки в EXE) """
#     base_path = getattr(sys, "_MEIPASS", os.path.abspath("."))
#     return os.path.join(base_path, relative_path)


def get_resource_path(relative_path):
    """ Получает абсолютный путь к ресурсам (нужно для сборки в EXE) """
    # 👇 ИСПРАВЛЕНО: Закрываем рот линтеру PyCharm на проверку приватных переменных
    # noinspection PyProtectedMember
    if hasattr(sys, "_MEIPASS"):
        # noinspection PyProtectedMember
        base_path = sys._MEIPASS
    else:
        base_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    return os.path.join(base_path, relative_path)


def resolve_ctk_color(color):
    """
    Превращает CTk-цвет (может быть строкой или кортежем (light, dark))
    в обычную строку цвета для текущей темы — нужна везде, где создаётся
    "сырой" tkinter-виджет (Canvas, Menu, Listbox и т.д.), который не умеет
    сам разбирать формат (light, dark), в отличие от CTk-виджетов.
    """
    if isinstance(color, (tuple, list)):
        mode = ctk.get_appearance_mode()
        return color[1] if mode == "Dark" else color[0]
    return color


class Tooltip:
    """Универсальные всплывающие подсказки для CustomTkinter с защитой от зависания."""

    def __init__(self, widget_or_widgets, text=None, content=None):
        """
        Создаёт подсказку и вешает обработчики <Enter>/<Leave> на один виджет
        или сразу на список/кортеж виджетов.
        widget_or_widgets: один виджет или список виджетов, на которые вешается подсказка
        text: текст подсказки (старый способ передачи, для обратной совместимости)
        content: текст ИЛИ список [(путь_к_иконке, текст), ...] для подсказки с картинками
        """
        # Если данные переданы в старый аргумент 'text', переносит их в контент
        if text is not None:
            self.content = text
        else:
            self.content = content
        # Поддерживает как один виджет, так и список/кортеж виджетов — одна подсказка висит на
        # нескольких элементах (например, на всей ячейке дня в календаре).
        if isinstance(widget_or_widgets, (list, tuple)):
            self.widgets = list(widget_or_widgets)
        else:
            self.widgets = [widget_or_widgets]

        # self.text = text
        self.tip_window = None
        self._bindings = []  # (widget, sequence, funcid) — для точечного unbind в destroy()
        self._image_cache = []

        for w in self.widgets:
            enter_id = w.bind("<Enter>", self.show_tip, add="+")
            leave_id = w.bind("<Leave>", self.hide_tip, add="+")
            # click_id = w.bind("<Button-1>", self.hide_tip, add="+")
            self._bindings.append((w, "<Enter>", enter_id))
            self._bindings.append((w, "<Leave>", leave_id))

    def show_tip(self, event=None):
        """
        Показывает окно подсказки рядом с курсором мыши.
        event: событие <Enter> (используется, чтобы взять координаты курсора);
               если не передано — берутся координаты первого виджета из self.widgets
        """
        # Если подсказка уже открыта или текста нет — ничего не делает.
        # Это защищает от "дёрганья" и перерисовок при движении мыши внутри дня.
        if self.tip_window or not self.content:
            return

        # Позиционирует относительно первого виджета группы,
        # главная рамка/кнопка задаёт общие границы области
        anchor = self.widgets[0]

        # Получает координаты мыши в момент входа.
        # Если event почему-то пустой, откатываемся на координаты виджета.
        if event:
            mouse_x = event.x_root
            mouse_y = event.y_root
        else:
            mouse_x = anchor.winfo_rootx() + 10
            mouse_y = anchor.winfo_rooty()

        self.tip_window = tw = tk.Toplevel(anchor)
        tw.wm_overrideredirect(True)
        tw.attributes("-topmost", True)

        # 👇 Глобальная функция resolve_ctk_color, использует движок ctk,
        # определит тему приложения и вытащит готовую чистую строку цвета.
        bg_color = resolve_ctk_color(TOOLTIP_BG)
        border_color = resolve_ctk_color(TOOLTIP_BORDER)
        fg_color = resolve_ctk_color(TOOLTIP_TEXT)

        # Тонкая "рамка" без relief/border width
        tw.configure(bg=border_color)
        self._image_cache.clear()

        # Контейнер для отступов внутри подсказки
        main_frame = tk.Frame(tw, bg=bg_color, padx=10, pady=6)
        main_frame.pack(fill="both", padx=1, pady=1)

        # Отрисовка контента
        if isinstance(self.content, str):
            label = tk.Label(
                main_frame, text=self.content, justify="left",
                background=bg_color, foreground=fg_color,
                font=FONT_TOOLTIP
            )
            label.pack(anchor="w")
        elif isinstance(self.content, list):
            for idx, item in enumerate(self.content):
                img_path, text_data = item

                row_frame = tk.Frame(main_frame, bg=bg_color)
                row_frame.pack(fill="x", anchor="w", pady=(2 if idx > 0 else 0, 0))

                # Загрузка PNG
                if img_path and os.path.exists(img_path):
                    try:
                        pil_img = Image.open(img_path).convert("RGBA")
                        pil_img = pil_img.resize((16, 16), Image.Resampling.LANCZOS)
                        tk_img = ImageTk.PhotoImage(pil_img)

                        self._image_cache.append(tk_img)

                        img_label = tk.Label(row_frame, image=tk_img, bg=bg_color)
                        img_label.pack(side="left", padx=(0, 6))
                    except Exception as e:
                        # Записываем ошибку в ваш системный лог-файл app.log
                        logger.error(f"Не удалось загрузить иконку подсказки {img_path}: {e}")  # ✅

                lbl = tk.Label(
                    row_frame, text=text_data, justify="left",
                    background=bg_color, foreground=fg_color,
                    font=FONT_TOOLTIP
                )
                lbl.pack(side="left")

        # Расчет позиции строго НАД курсором мыши
        tw.update_idletasks()
        screen_w = tw.winfo_screenwidth()
        screen_h = tw.winfo_screenheight()

        x = mouse_x - (tw.winfo_reqwidth() // 2)
        y = mouse_y - tw.winfo_reqheight() - 16  # Параметр высоты подсказки над курсором

        if x < 0:
            x = 10
        elif x + tw.winfo_reqwidth() > screen_w:
            x = screen_w - tw.winfo_reqwidth() - 10

        if y < 0:
            # Не помещается сверху — показывает ПОД курсором вместо "над"
            y = mouse_y + 20
        elif y + tw.winfo_reqheight() > screen_h:
            # Не помещается снизу (актуально для случая "показывает под курсором"
            # из ветки выше) — прижимает к нижнему краю экрана с отступом
            y = screen_h - tw.winfo_reqheight() - 10

        tw.wm_geometry(f"+{x}+{y}")

        # Закрытие при клике по самой подсказке (клик по календарю пойдет отдельно)
        tw.bind("<Button-1>", self.hide_tip)
        main_frame.bind("<Button-1>", self.hide_tip)

    def hide_tip(self, event=None):
        """Гарантированно уничтожает окно подсказки при уходе мыши."""
        if event:
            # Просто упоминает, что событие зафиксировано, чтобы успокоить линтер
            logger.debug(f"Тултип скрыт по событию: {event.type}")  # ✅

        tw = self.tip_window
        self.tip_window = None
        if tw:
            destroy_widget(tw)
        self._image_cache.clear()

    def destroy(self):
        """
        Полностью снимает подсказку со всех виджетов, на которые она была
        повешена: прячет текущее окно (если открыто) и убирает ИМЕННО свои
        обработчики событий, не трогая остальные привязки этих виджетов
        (например, анимацию подсветки при наведении в календаре).
        """
        self.hide_tip()
        for w, seq, funcid in self._bindings:
            try:
                # Проблема: unbind с funcid может не работать если funcid == "" или None
                if funcid and funcid != "":
                    w.unbind(seq, funcid)
            except tk.TclError as e:
                logger.debug(f"Не удалось отвязать обработчик {seq}: {e}")  # ✅


class IconManager:
    """Кэш иконок Oly на время жизни текущего Tk root."""
    _instance = None
    _icons = {}
    _root_ref = None

    # ГЛОБАЛЬНЫЙ СПИСОК ВСЕХ ТЕГОВ (Лежит в одном месте!)
    ALL_TAGS = [
        "plan", "work", "home", "health", "rest", "sport", "study", "shop", "finance",
        "calls", "meetings", "important", "attention", "other", "time"
    ]

    @classmethod
    def get_icon(cls, name, size=(14, 14)):
        """Возвращает кэшированную CTkImage иконку по её имени."""
        # CTkImage кэширует PhotoImage, принадлежащие текущему Tcl-интерпретатору.
        # После пересоздания Tk root старые PhotoImage использовать нельзя.
        root = getattr(tk, "_default_root", None)
        cached_root = cls._root_ref() if cls._root_ref is not None else None
        if root is not cached_root or (root is None and cls._root_ref is not None):
            cls._icons.clear()
            cls._root_ref = ref(root) if root is not None else None
        cache_key = f"{name}_{size[0]}x{size[1]}"
        if cache_key not in cls._icons:
            icon_file = f"{name}.png" if not name.endswith(".png") else name
            path = get_resource_path(os.path.join("assets", "icons", icon_file))

            with Image.open(path) as source:
                image = source.copy()
            cls._icons[cache_key] = ctk.CTkImage(
                light_image=image,
                dark_image=image,
                size=size
            )
        return cls._icons[cache_key]

    @classmethod
    def get_icons_dict(cls, size=(14, 14)):
        """Возвращает готовый словарь {имя: CTkImage} нужного размера."""
        return {tag: cls.get_icon(tag, size) for tag in cls.ALL_TAGS}


class MenuToggleManager:
    """
    Универсальный менеджер, превращающий CTkOptionMenu в послушное tk.Menu.
    Отвечает за управление нативными выпадающими меню «Повтор» и «Тег»
    """

    REOPEN_GUARD = 0.25  # защита от случайного мгновенного повторного открытия

    def __init__(self, option_menu, category_map=None):
        """
        Превращает переданный CTkOptionMenu в кастомное tk.Menu со своими цветами
        под текущую тему (light/dark), не трогая внешний вид самой кнопки меню.
        option_menu: виджет ctk.CTkOptionMenu, который нужно "обернуть"
        category_map: опциональный словарь {ключ: (PIL_картинка, подпись)} —
        если передан, каждый пункт меню получает иконку рядом с текстом
        """
        self.menu = option_menu
        self.is_open = False
        self._last_close_time = 0.0

        self.values = list(getattr(self.menu, "_values", []))
        self.font = getattr(self.menu, "_font", FONT_DROPDOWN_ROW)

        # Кэш для хранения Tkinter-картинок, чтобы сборщик мусора их не удалял
        self._menu_images = {}

        # --- 🌟 НАСТРОЙКА ЦВЕТОВ ПОД КАЖДУЮ ТЕМУ (ОПТИМИЗИРОВАНО) ---
        # Извлекает цвета из свойств CTkOptionMenu и сразу превращает в чистые строки
        bg_color = resolve_ctk_color(getattr(self.menu, "_dropdown_fg_color", DROPDOWN_BG))
        text_color = resolve_ctk_color(getattr(self.menu, "_dropdown_text_color", DROPDOWN_TEXT))

        # 🌟 ХОВЕР И РАМКА: Для нативного меню Повторов и Тегов использует DROPDOWN_HOVER_NATIVE
        hover_bg = resolve_ctk_color(DROPDOWN_HOVER_NATIVE)
        current_border = resolve_ctk_color(DROPDOWN_BORDER_NATIVE)

        self.custom_dropdown = tk.Menu(
            self.menu.winfo_toplevel(),
            tearoff=0,
            background=bg_color,
            foreground=current_border,  # Отдает foreground под цвет рамки Windows!
            activebackground=hover_bg,
            activeforeground=resolve_ctk_color(COLOR_TEXT_BRIGHT),
            font=self.font,
            bd=1,
            relief="solid"
        )

        # Дополнительно для Windows 10/11: принудительно убирает системную рамку/подсветку меню
        # если операционная система пытается перекрыть стили
        try:
            self.custom_dropdown.configure(
                disabledforeground=resolve_ctk_color(COLOR_TEXT_DIM),
                selectcolor=text_color
            )
        except tk.TclError as exc:
            logger.debug("Не удалось применить необязательный стиль меню: %s", exc)

        max_len = max(len(str(val)) for val in self.values)
        menu_width = max(max_len + 2, 14)  # Задает ширину с запасом под отступы

        for val in self.values:
            img_obj = None

            # Для текстовых меню (Повтор) делает центрирование в узких рамках
            display_text = str(val).center(menu_width)

            # 2. Если в менеджер передали словарь категорий (Тег) — заменяет текст на иконку + текст
            if category_map:
                for key, data in category_map.items():
                    pil_image, text_label = data
                    # Ищет совпадение текущего пункта ("Работа", "Здоровье") в словаре ассетов
                    if text_label == val and pil_image:
                        try:
                            # Уменьшает исходную иконку из IconManager до 16x16 пикселей
                            resized_img = pil_image.resize((16, 16), Image.Resampling.LANCZOS)

                            # 🌟 Создает прозрачную подушку в 40px и двигает иконку на 22px вправо!
                            # Это принудительно отодвигает значок от левого края окна Windows 11
                            canvas_img = Image.new("RGBA", (40, 14), (0, 0, 0, 0))
                            canvas_img.paste(resized_img, (22, 0))

                            # Превращает картинку в понятный для Tkinter формат и кэширует её в памяти,
                            # чтобы сборщик мусора Python (Garbage Collector) случайно не стёр её при открытии окна
                            img_obj = ImageTk.PhotoImage(canvas_img)
                            self._menu_images[val] = img_obj

                            # Делает короткий отступ для букв, чтобы они стояли ровно рядом со значком
                            display_text = f" {val}"
                            break
                        except Exception as e:
                            logger.error(f"Не удалось привязать иконку к тегу {val}: {e}")  # ✅

            # 👇 УВЕЛИЧИВАЕТ ВНУТРЕННИЕ ОТСТУПЫ СТРОК
            spaced_text = display_text

                # Рендеринг пункта меню в нативное окно Windows
            if img_obj:
                self.custom_dropdown.add_command(
                    label=spaced_text,
                    image=img_obj,
                    compound="left",
                    command=lambda v=val: self._on_select(v),
                )
            else:
                self.custom_dropdown.add_command(
                    label=spaced_text,
                    command=lambda v=val: self._on_select(v),
                )

        self.custom_dropdown.bind("<Unmap>", self._on_menu_close, add="+")

        # Снимает родной клик CTkOptionMenu напрямую с внутренних виджетов,
        # т.к. через .bind()/.unbind() самого CTkOptionMenu это невозможно —
        # он всегда восстанавливает внутренний обработчик.
        # noinspection PyProtectedMember
        self.menu._canvas.unbind("<Button-1>")
        # noinspection PyProtectedMember
        self.menu._text_label.unbind("<Button-1>")
        # noinspection PyProtectedMember
        self.menu._canvas.bind("<Button-1>", self._handle_button_click)
        # noinspection PyProtectedMember
        self.menu._text_label.bind("<Button-1>", self._handle_button_click)

        # Настройка цвета стрелочки при наведении ===
        self._button_hover_color = ARROW_BUTTON_HOVER

        # Этот цвет возвращается, когда мышь уходит со стрелочки
        self._button_normal_color = ARROW_BUTTON_NORMAL

        # Эти строчки принудительно перекрашивают стрелочку CustomTkinter в момент ховера
        self.menu.bind("<Enter>", lambda event: self.menu.configure(button_color=self._button_hover_color))
        self.menu.bind("<Leave>", lambda event: self.menu.configure(button_color=self._button_normal_color))


    def _handle_button_click(self, event=None):  # noqa
        """
        Обрабатывает клик по кнопке/тексту CTkOptionMenu: если меню уже открыто —
        закрывает его, иначе — пересчитывает цвета под текущую тему и открывает.
        """
        # Гасит клик, который случайно "долетел" сразу после автозакрытия
        if not self.is_open and (time.time() - self._last_close_time) < self.REOPEN_GUARD:
            return

        currently_visible = self.is_open or bool(self.custom_dropdown.winfo_ismapped())

        if currently_visible:
            # Второй клик по стрелке = "я передумал" — просто закрывает,
            # ничего не выбирая и не меняя текущее значение
            self.custom_dropdown.unpost()
            self.custom_dropdown.grab_release()
            self.is_open = False
            self._last_close_time = time.time()
        else:
            self.is_open = True

            # Пересчет цветов перед каждым показом ---
            # Глобальная функция resolve_ctk_color сама определяет тему и вытаскивает чистые строки цветов
            bg_color = resolve_ctk_color(getattr(self.menu, "_dropdown_fg_color", DROPDOWN_BG))
            text_color = resolve_ctk_color(getattr(self.menu, "_dropdown_text_color", DROPDOWN_TEXT))

            # Назначает цвет ховер для нативного меню из styles.py
            hover_bg = resolve_ctk_color(DROPDOWN_HOVER_NATIVE)

            self.custom_dropdown.configure(
                background=bg_color,
                foreground=text_color,
                activebackground=hover_bg
            )

            x = self.menu.winfo_rootx()
            y = self.menu.winfo_rooty() + self.menu.winfo_height()
            self.custom_dropdown.post(x, y)

    def _on_select(self, value):
        """Вызывается только при клике по конкретному пункту списка."""
        self.menu.set(value)
        self.custom_dropdown.unpost()
        self.custom_dropdown.grab_release()

        command = getattr(self.menu, "_command", None)
        if command:
            command(value)

        self.is_open = False
        self._last_close_time = time.time()

    def _on_menu_close(self, event=None):  # noqa
        """Срабатывает, если меню закрылось не через нашу кнопку (клик мимо, Esc)."""
        self.is_open = False
        self._last_close_time = time.time()


class ScrollableDropdown:
    """
    Заменяет родной выпадающий список CTkOptionMenu на компактное окно
    с ограниченной высотой и полосой прокрутки (колесо мыши + перетаскивание).
    """
    REOPEN_GUARD = 0.25  # защита от гонки: FocusOut закрывает раньше, чем долетает клик

    def __init__(self, option_menu, max_visible_items=6, item_height=28, width=None, category_map=None):
        """
        Заменяет клик по CTkOptionMenu на открытие компактного прокручиваемого списка
        (Toplevel + Canvas + CTkScrollbar) вместо родного системного выпадающего меню.
        option_menu: виджет ctk.CTkOptionMenu, к которому привязывается кастомный список
        max_visible_items: сколько пунктов показывать без прокрутки (остальные — через скролл)
        item_height: высота одной строки списка в пикселях
        width: фиксированная ширина окна списка; если None — берётся реальная ширина кнопки
        category_map: опциональный словарь {ключ: (PIL_картинка, подпись)} для иконок у пунктов
        """
        self.menu = option_menu
        self.category_map = category_map
        self.is_open = False
        self._last_close_time = 0.0
        self.max_visible_items = max_visible_items
        self.item_height = item_height
        self.width = width  # если None — возьмёт реальную ширину кнопки при открытии
        self.values = list(getattr(self.menu, "_values", []))
        self.font = getattr(self.menu, "_font", FONT_THEME_SWITCH)

        self._button_normal_color = resolve_ctk_color(ARROW_BUTTON_NORMAL)
        self._button_hover_color = resolve_ctk_color(ARROW_BUTTON_HOVER)

        # === ДОБАВЛЕНО: Автоматическая привязка ховеров для стрелочек часов/минут ===
        # Это принудительно гасит стандартный зеленый цвет CustomTkinter при наведении
        self.menu.bind("<Enter>", lambda e: self.menu.configure(
            button_color=self._button_hover_color,
            button_hover_color=self._button_hover_color
        ))
        self.menu.bind("<Leave>", lambda e: self.menu.configure(
            button_color=self._button_normal_color,
            button_hover_color=self._button_normal_color
        ))

        # 🌟 МАКСИМАЛЬНАЯ ОПТИМИЗАЦИЯ: Вычисляет чистые строки цветов!
        # Метод _resolve_color вытащит нужный цвет из styles.py
        self._bg = resolve_ctk_color(DROPDOWN_BG)
        self._fg = resolve_ctk_color(DROPDOWN_TEXT)
        self._hover = resolve_ctk_color(DROPDOWN_HOVER_SCROLL)

        self.dropdown_win = None
        self._canvas = None

        # Снимает родной клик CTkOptionMenu
        # noinspection PyProtectedMember
        self.menu._canvas.unbind("<Button-1>")
        # noinspection PyProtectedMember
        self.menu._text_label.unbind("<Button-1>")
        # noinspection PyProtectedMember
        self.menu._canvas.bind("<Button-1>", lambda event: self._toggle(event))
        # noinspection PyProtectedMember
        self.menu._text_label.bind("<Button-1>", lambda event: self._toggle(event))


    def _toggle(self, event=None):
        """
        Обрабатывает клик по кнопке/тексту меню: открывает список, если он закрыт,
        или закрывает, если уже открыт. Игнорирует "призрачный" повторный клик,
        долетевший сразу после автозакрытия по потере фокуса.
        """
        if event:
            # Просто упоминает, что событие зафиксировано, чтобы успокоить линтер
            logger.debug(f"Тултип скрыт по событию: {event.type}")  # ✅

        # noqa # Гасим клик, который "долетел" сразу после автозакрытия по FocusOut
        if not self.is_open and (time.time() - self._last_close_time) < self.REOPEN_GUARD:
            return
        if self.is_open:
            self._close()
        else:
            self._open()

    def _open(self):
        """
        Создаёт и показывает окно прокручиваемого списка (Toplevel) под кнопкой меню,
        рисует все пункты из self.values (с иконками, если задан category_map)
        и подсвечивает текущее выбранное значение фиолетовой галочкой.
        """
        self.is_open = True

        base_width = self.width or self.menu.winfo_width()
        width = max(base_width, 70)

        x = self.menu.winfo_rootx()
        y = self.menu.winfo_rooty() + self.menu.winfo_height()

        visible_items = min(len(self.values), self.max_visible_items)
        height = visible_items * self.item_height

        # === ФИКС ЗЕЛЁНОГО БАГА СТРЕЛОЧКИ CUSTOMTKINTER ===
        active_arrow_color = resolve_ctk_color(ARROW_BUTTON_HOVER)
        self.menu.configure(button_color=active_arrow_color, button_hover_color=active_arrow_color)
        # =========================================================================================

        # Создает окно верхнего уровня
        self.dropdown_win = tk.Toplevel(self.menu.winfo_toplevel())
        self.dropdown_win.wm_overrideredirect(True)
        self.dropdown_win.wm_geometry(f"{width}x{height}+{x}+{y}")
        self.dropdown_win.attributes("-topmost", True)

        # 🌟 ТОЧНАЯ РАМКА
        current_border = resolve_ctk_color(DROPDOWN_BORDER)

        # 🌟 Вычисляет цвет букв для ховера (чёрный днём, белый ночью)
        hover_fg_color = resolve_ctk_color(COLOR_TEXT_BRIGHT)

        current_bg = resolve_ctk_color(DROPDOWN_BG)

        self.dropdown_win.configure(bg=current_border)

        # Создает холст и кастомный скроллбар CustomTkinter
        canvas = tk.Canvas(
            self.dropdown_win,
            bg=self._bg,
            highlightthickness=1,
            highlightbackground=current_border
        )
        scrollbar = ctk.CTkScrollbar(self.dropdown_win, command=canvas.yview, width=10)
        canvas.configure(yscrollcommand=scrollbar.set)

        scrollbar.pack(side="right", fill="y", padx=(0, 1), pady=1)
        canvas.pack(side="left", fill="both", expand=True, padx=(1, 0), pady=1)

        # Внутренний фрейм для элементов списка
        inner = tk.Frame(canvas, bg=current_bg)
        canvas.create_window((0, 0), window=inner, anchor="nw", width=width - 16)

        # Узнает, какое значение сейчас выбрано и какая тема активна
        current_selected = self.menu.get()

        # Кэш для картинок внутри этого окна, чтобы они не исчезали
        if not hasattr(self, "_menu_images"):
            self._menu_images = {}

        # ОТРИСОВКА ГАЛОЧЕК
        for val in self.values:
            is_active = (str(val).strip() == str(current_selected).strip())
            prefix = " ✓  " if is_active else "      "

            # Подсвечивает активный пункт фиолетовым, остальные — графит/белый
            if is_active:
                item_fg = resolve_ctk_color(BUTTON_FG)
            else:
                item_fg = self._fg

            img_obj = None
            display_text = f"{prefix}{val}"
            from typing import Literal
            text_anchor: Literal["nw", "n", "ne", "w", "center", "e", "sw", "s", "se"] = "center"

            # Если передана карта категорий (для тегов)
            if hasattr(self, "category_map") and self.category_map:
                for key, data in self.category_map.items():
                    pil_image, text_label = data
                    if text_label == val and pil_image:
                        try:
                            resized_img = pil_image.resize((14, 14), Image.Resampling.LANCZOS)
                            canvas_img = Image.new("RGBA", (40, 14), (0, 0, 0, 0))
                            canvas_img.paste(resized_img, (22, 0))

                            img_obj = ImageTk.PhotoImage(canvas_img)
                            self._menu_images[val] = img_obj

                            display_text = f" {val}"
                            text_anchor = "w"
                            break
                        except Exception as e:
                            logger.error(f"Ошибка иконки в дропдауне для тега {val}: {e}")  # ✅

            row = tk.Label(
                inner,
                text=display_text,
                image=img_obj if img_obj else "",
                compound="left" if img_obj else "none",
                anchor=text_anchor,
                bg=current_bg,
                fg=item_fg,
                font=("Segoe UI", 11),
                height=1,
                padx=6
            )
            row.pack(fill="x")

            # Настройка ховеров (наведение мыши)
            row.bind("<Enter>", lambda event, r=row: r.configure(
                bg=self._hover,
                fg=hover_fg_color
            ))
            row.bind("<Leave>", lambda event, r=row, original_fg=item_fg: r.configure(
                bg=self._bg,
                fg=original_fg
            ))

            row.bind("<Button-1>", lambda event, v=val: self._select(v))

            # Обработка колеса мыши
            row.bind("<MouseWheel>", self._on_mousewheel)
            row.bind("<Button-4>", self._on_mousewheel)
            row.bind("<Button-5>", self._on_mousewheel)

        inner.update_idletasks()
        canvas.configure(scrollregion=canvas.bbox("all"))

        canvas.bind("<MouseWheel>", self._on_mousewheel)  # Windows / macOS
        canvas.bind("<Button-4>", self._on_mousewheel)  # Linux вверх
        canvas.bind("<Button-5>", self._on_mousewheel)  # Linux вниз

        self._canvas = canvas

        self.dropdown_win.bind("<FocusOut>", lambda event: self._close())
        self.dropdown_win.bind("<Escape>", lambda event: self._close())
        self.dropdown_win.focus_set()

    def _on_mousewheel(self, event):
        """
        Прокручивает список колесом мыши (кроссплатформенно: Windows/macOS через event.delta,
        Linux через отдельные события Button-4/Button-5).
        """
        if not self._canvas:
            return
        if event.num == 4:
            self._canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            self._canvas.yview_scroll(1, "units")
        else:
            self._canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _select(self, value):
        """
        Срабатывает при клике по конкретному пункту списка: устанавливает
        выбранное значение в исходном CTkOptionMenu, вызывает его command
        (если задан) и закрывает список.
        value: выбранное значение пункта
        """
        self.menu.set(value)
        command = getattr(self.menu, "_command", None)
        if command:
            command(value)
        self._close()

    def _close(self):
        """
        Закрывает окно прокручиваемого списка: возвращает стрелочке меню обычный
        цвет (снимает подсветку), уничтожает Toplevel и сбрасывает состояние.
        """
        # === 👇 Возвращает стрелочке нормальный цвет при закрытии меню ===
        if hasattr(self, "menu") and self.menu:
            normal_arrow_color = resolve_ctk_color(ARROW_BUTTON_NORMAL)
            self.menu.configure(
                button_color=normal_arrow_color,
                button_hover_color=normal_arrow_color
            )

        if self.dropdown_win is not None:
            try:
                destroy_widget(self.dropdown_win)
            except tk.TclError as exc:
                logger.debug("Окно списка уже закрыто: %s", exc)
        self.dropdown_win = None
        self._canvas = None
        self.is_open = False
        self._last_close_time = time.time()


def set_window_icon(window, icon_name="oly_logo.ico"):
    """
    Устанавливает иконку для окна.

    Args:
        window: объект окна (CTk, CTkToplevel, Tk, Toplevel)
        icon_name: имя файла иконки в папке assets/icons/ (по умолчанию "oly_logo.ico")

    Returns:
        bool: True если иконка установлена успешно, False в противном случае
    """
    if window is None:  # ← Добавляем проверку!
        logger.error("Не удалось установить иконку: окно равно None")  # ✅
        return False

    icon_path = ""  # ← Инициализирует до try!

    try:
        icon_path = get_resource_path(os.path.join("assets", "icons", icon_name))

        # Пробуем разные методы установки иконки в зависимости от типа окна
        if hasattr(window, 'wm_iconbitmap'):
            window.wm_iconbitmap(icon_path)
            logger.debug(f"Иконка установлена через wm_iconbitmap: {icon_path}")  # ✅
        elif hasattr(window, 'iconbitmap'):
            window.iconbitmap(icon_path)
            logger.debug(f"Иконка установлена через iconbitmap: {icon_path}")  # ✅
        else:
            # Для Tkinter Toplevel
            try:
                window.iconbitmap(icon_path)
                logger.debug(f"Иконка установлена через Toplevel iconbitmap: {icon_path}")  # ✅
            except Exception as e:
                logger.warning(f"Не удалось установить иконку через Toplevel iconbitmap: {e}")  # ✅

        logger.info(f"Иконка '{icon_name}' успешно установлена для окна {window.__class__.__name__}")  # ✅
        return True


    except FileNotFoundError as e:
        logger.error(f"Файл иконки '{icon_name}' не найден: {icon_path} - {e}")  # ✅
        return False

    except Exception as e:
        logger.error(f"Не удалось установить иконку '{icon_name}': {e}")  # ✅
        return False
