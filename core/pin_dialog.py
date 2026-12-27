"""
Диалог для создания, ввода PIN-кода и активации приложения.
"""

import os
import customtkinter as ctk
from tkinter import messagebox

from core.license import LicenseManager
from core.activation import SERIAL_LENGTH, has_serial_format
from config import logger
from ui.styles import BUTTON_FG, BUTTON_HOVER
from utils.tk_lifecycle import ManagedRoot

# Единый вертикальный отступ между полями — чтобы расстояния были одинаковыми везде
FIELD_PADY = (0, 15)


class PinDialog(ManagedRoot):
    """Окно для создания, ввода PIN-кода и активации приложения."""

    def __init__(self, license_manager: LicenseManager):
        # 🌟 Передает инициализацию без родителя, так как мы теперь главное окно
        super().__init__()

        # === ИНИЦИАЛИЗАЦИЯ СИСТЕМЫ БЕЗОПАСНОСТИ И ФЛАГОВ СОСТОЯНИЯ ===
        # 🌟 Сохраняет экземпляр менеджера лицензий для проверки PIN-кодов и серийных ключей
        self.license_manager = license_manager

        # 🌟 Запрашивает статус первого запуска: определяет, нужно ли выводить экран активации
        self.is_first_run = license_manager.is_first_run()

        # 🌟 Флаг успешной авторизации: переводится в True при верном PIN-коде/ключе
        self.result = False
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

        self.title("Oly — Защита" if not self.is_first_run else "Oly — Первый запуск")

        # 🌟 Оставляет окно поверх остальных, чтобы пользователь сразу его видел
        self.attributes("-topmost", True)

        # 🌟 Размеры
        window_width = 450
        window_height = 380 if self.is_first_run else 250

        # 🌟 Центрирование
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        x = (screen_width - window_width) // 2
        y = (screen_height - window_height) // 2
        self.geometry(f"{window_width}x{window_height}+{x}+{y}")
        self.resizable(False, False)

        # 🌟 Инициализирует и отрисовывает все графические элементы (кнопки, поля ввода, иконки)
        self._setup_ui()

    def _setup_ui(self):
        """Создаёт интерфейс диалога."""
        main_frame = ctk.CTkFrame(self, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=30, pady=25)

        # 🌟 === ВЫЗОВ УМНОГО ПОЧТАЛЬОНА ДЛЯ КРАСИВОЙ ИКОНКИ ===
        try:
            from utils.helpers import get_resource_path
            icon_path = get_resource_path(os.path.join("assets", "icons", "oly_logo.ico"))
            if os.path.exists(icon_path):
                self.iconbitmap(icon_path)
        except Exception as icon_err:
            logger.error(f"Не удалось применить иконку для PinDialog: {icon_err}")

        if self.is_first_run:
            # 🌟 --- ПЕРВЫЙ ЗАПУСК: создание PIN-кода и активация ---
            title = ctk.CTkLabel(
                main_frame,
                text="Добро пожаловать в Oly!",
                font=("Roboto", 20, "bold")
            )
            title.pack(pady=(0, 10))

            desc = ctk.CTkLabel(
                main_frame,
                text="Для защиты приложения создайте цифровой PIN-код.\nДемонстрационный ключ можно получить по инструкции README.",
                font=("Roboto", 12),
                justify="center"
            )
            desc.pack(pady=FIELD_PADY)

            # 🌟 Поле для PIN
            self.pin_entry = ctk.CTkEntry(
                main_frame,
                placeholder_text="Создайте 4-значный PIN-код",
                width=250,
                height=40,
                show="*"
            )
            self.pin_entry.pack(pady=FIELD_PADY)

            # 🌟 Поле для подтверждения
            self.confirm_entry = ctk.CTkEntry(
                main_frame,
                placeholder_text="Повторите PIN-код",
                width=250,
                height=40,
                show="*"
            )
            self.confirm_entry.pack(pady=FIELD_PADY)

            # 🌟 Поле для серийного ключа
            self.serial_entry = ctk.CTkEntry(
                main_frame,
                placeholder_text="Вставьте серийный ключ (86 символов)",
                width=250,
                height=40
            )
            self.serial_entry.pack(pady=FIELD_PADY)

            # 🌟 HWID для отправки
            hw_id = self.license_manager.get_hardware_id_display()
            hw_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
            hw_frame.pack(pady=FIELD_PADY)

            hw_label = ctk.CTkLabel(
                hw_frame,
                text=f"Ваш HWID: {hw_id}",
                font=("Roboto", 11),
                text_color="gray"
            )
            hw_label.pack(side="left")

            copy_btn = ctk.CTkButton(
                hw_frame,
                text="📋 Копировать",
                width=80,
                height=25,
                font=("Roboto", 11),
                fg_color="transparent",
                text_color=("gray40", "gray60"),
                hover_color=("gray90", "gray30"),
                command=self._copy_hwid
            )
            copy_btn.pack(side="left", padx=(10, 0))

            # 🌟 Кнопки — pady сверху отделяет их от полей выше тем же шагом, что и везде
            self._create_buttons(
                parent=main_frame,
                ok_text="Активировать",
                ok_command=self._on_activate_first_run,
                cancel_text="Выйти",
                cancel_command=self._on_cancel,
                top_pady=10
            )
            self.ok_btn.configure(state="disabled")  # Устанавливаем disabled после создания

            # 🌟 1. Привязка событий контроля ввода, перехват контроля ввода серийного ключа
            self.pin_entry.bind("<KeyRelease>", self._on_input_change)
            self.confirm_entry.bind("<KeyRelease>", self._on_input_change)
            self.serial_entry.bind("<KeyRelease>", self._on_input_change)

            # 🌟 2. Привязка запуска по кнопке Enter для экрана активации
            self.pin_entry.bind("<Return>", lambda e: self._trigger_ok_if_normal())
            self.confirm_entry.bind("<Return>", lambda e: self._trigger_ok_if_normal())
            self.serial_entry.bind("<Return>", lambda e: self._trigger_ok_if_normal())

            # 🌟 3. Перехват вставки для всех раскладок клавиатуры (рус/англ)
            self.serial_entry.bind("<<Paste>>", self._handle_paste)
            # self.serial_entry.bind("<Control-v>", self._handle_paste)
            # self.serial_entry.bind("<Control-V>", self._handle_paste)
            # self.serial_entry.bind("<Control-Key-Cyrillic_em>", self._handle_paste)


            # 🌟 4. ИСПРАВЛЕНО ДЛЯ РУССКОЙ РАСКЛАДКИ Windows. Ловит вообще любое нажатие клавиши с зажатым Ctrl.
            self.serial_entry.bind("<Control-KeyPress>", self._handle_control_press)

        else:
            # --- ОБЫЧНЫЙ ЗАПУСК: ввод PIN-кода ---
            title = ctk.CTkLabel(
                main_frame,
                text="Введите PIN-код",
                font=("Roboto", 18, "bold")
            )
            title.pack(pady=(0, 10))

            desc = ctk.CTkLabel(
                main_frame,
                text="Введите PIN-код для доступа к приложению.",
                font=("Roboto", 12)
            )
            desc.pack(pady=FIELD_PADY)

            # Проверяет блокировку
            blocked, minutes_left = self.license_manager.is_blocked()
            if blocked:
                warning = ctk.CTkLabel(
                    main_frame,
                    text=f"⚠️ Приложение заблокировано!\nДоступ будет разблокирован через {minutes_left} мин.",
                    font=("Roboto", 13, "bold"),
                    text_color="#E74C3C",
                    justify="center"
                )
                warning.pack(pady=FIELD_PADY)

            # Поле для PIN
            self.pin_entry = ctk.CTkEntry(
                main_frame,
                placeholder_text="Введите 4 цифры" if not blocked else "",
                width=200,
                height=40,
                show="*",
                state="disabled" if blocked else "normal"
            )
            self.pin_entry.pack(pady=FIELD_PADY)

            # Статус активации
            if not self.license_manager.is_activated():
                act_label = ctk.CTkLabel(
                    main_frame,
                    text="⚠️ Приложение не активировано!\nПолучите ключ активации у разработчика.",
                    font=("Roboto", 11),
                    text_color="#E67E22",
                    justify="center"
                )
                act_label.pack(pady=FIELD_PADY)

            # Кнопки — pady сверху отделяет их от полей выше тем же шагом, что и везде
            self._create_buttons(
                parent=main_frame,
                ok_text="Войти",
                ok_command=self._on_verify_pin,
                cancel_text="Выйти",
                cancel_command=self._on_cancel,
                top_pady=15
            )
            self.ok_btn.configure(state="disabled")

            self.pin_entry.bind("<KeyRelease>", self._on_pin_change)
            self.pin_entry.bind("<Return>", lambda e: self._on_verify_pin())

    def _create_buttons(self, parent, ok_text, ok_command, cancel_text, cancel_command, top_pady=0):
        """Создаёт кнопки OK и Отмена, top_pady — отступ сверху, отделяющий кнопки от полей выше."""
        btn_frame = ctk.CTkFrame(parent, fg_color="transparent")
        btn_frame.pack(pady=(top_pady, 0))

        self.ok_btn = ctk.CTkButton(
            btn_frame,
            text=ok_text,
            width=100,
            state="disabled",
            fg_color=BUTTON_FG,
            hover_color=BUTTON_HOVER,
            text_color="white",
            command=ok_command
        )
        self.ok_btn.pack(side="left", padx=5)

        self.cancel_btn = ctk.CTkButton(
            btn_frame,
            text=cancel_text,
            width=100,
            fg_color="transparent",
            hover_color="#FFEBEE",
            text_color="#E74C3C",
            command=cancel_command
        )
        self.cancel_btn.pack(side="left", padx=5)

    def _trigger_ok_if_normal(self):
        """Эмулирует клик по кнопке OK при нажатии Enter, если она активна."""
        if self.ok_btn.cget("state") == "normal":
            self.ok_btn.invoke()

    def _on_input_change(self, event=None):  # noqa
        """Проверяет заполненность полей при первом запуске."""
        pin = self.pin_entry.get()
        confirm = self.confirm_entry.get()
        serial = self.serial_entry.get()

        if (pin and confirm and len(pin) == 4 and pin.isdigit() and
            pin == confirm and has_serial_format(serial)):
            self.ok_btn.configure(state="normal")
        else:
            self.ok_btn.configure(state="disabled")

    def _on_pin_change(self, event=None):  # noqa
        """Ограничивает ввод только цифрами и 4 символами."""
        current = self.pin_entry.get()
        if len(current) > 4:
            self.pin_entry.delete(4, 'end')
        if current and not current.isdigit():
            self.pin_entry.delete(len(current) - 1, 'end')

        # Проверяет длину
        if len(self.pin_entry.get()) == 4:
            self.ok_btn.configure(state="normal")
        else:
            self.ok_btn.configure(state="disabled")

    def _handle_control_press(self, event):
        """
        Проверяет физический скан-код нажатой клавиши при зажатом Ctrl.
        Фильтр физических клавиш Windows
        """
        # Проверяет нажатие клавиши по скан-коду (86 для Windows) или имени символа ('v').
        if event.keycode == 86 or event.keysym.lower() == 'v':
            # Перенаправляет управление в метод обработки вставки из буфера обмена.
            return self._handle_paste(event)

        # Игнорирует остальные комбинации с Ctrl, разрешая стандартное поведение системы.
        return None

    def _handle_paste(self, event=None):  # noqa
        """Вставляет ключ целиком, не меняя регистр и символы '-' и '_'."""
        try:
            clipboard_text = self.clipboard_get().strip()
            if clipboard_text:
                self.serial_entry.delete(0, 'end')
                self.serial_entry.insert(0, clipboard_text)
                self._on_input_change()
        except Exception:
            logger.warning("Не удалось вставить серийный ключ из буфера")
        return "break"

    def _copy_hwid(self):
        """Копирует HWID в буфер обмена."""
        hw_id = self.license_manager.get_hardware_id_display()
        self.clipboard_clear()
        self.clipboard_append(hw_id)

        # Показывает уведомление. Явное указание родителя parent=self выводит окна поверх защиты!
        messagebox.showinfo("Успешно", f"HWID скопирован в буфер обмена:\n{hw_id}", parent=self)

    def _on_activate_first_run(self):
        """Активирует приложение после первого запуска."""
        pin = self.pin_entry.get()
        confirm = self.confirm_entry.get()
        serial = self.serial_entry.get().strip()

        # Проверяет PIN
        if len(pin) != 4 or not pin.isdigit():
            messagebox.showerror("Ошибка", "PIN-код должен состоять из 4 цифр", parent=self)
            return

        if pin != confirm:
            messagebox.showerror("Ошибка", "PIN-коды не совпадают", parent=self)
            return

        # Проверяет серийный ключ
        if not has_serial_format(serial):
            messagebox.showerror("Ошибка", f"Серийный ключ должен содержать {SERIAL_LENGTH} символов формата Base64URL", parent=self)
            return

        # Проверяем ключ до сохранения PIN. При ошибке состояние не меняется.
        serial_key = serial
        if not self.license_manager.is_valid_serial_key(serial_key):
            messagebox.showerror(
                "Ошибка",
                "Неверный серийный ключ!\nПожалуйста, проверьте и попробуйте снова.", parent=self
            )
            self.serial_entry.delete(0, 'end')
            self._on_input_change()
            return

        # PIN и активная лицензия сохраняются одной операцией.
        if not self.license_manager.activate_first_run(pin, serial_key):
            messagebox.showerror("Ошибка", "Не удалось сохранить лицензию. Попробуйте снова.", parent=self)
            return

        self.result = True
        self.quit()

    def _on_verify_pin(self):
        """Проверяет PIN-код."""
        pin = self.pin_entry.get()

        if len(pin) != 4 or not pin.isdigit():
            messagebox.showerror("Ошибка", "PIN-код должен состоять из 4 цифр", parent=self)
            return

        if self.license_manager.verify_pin(pin):
            # Проверяет активацию
            if not self.license_manager.is_activated():
                messagebox.showwarning(
                    "Требуется активация",
                    "Приложение не активировано!\n"
                    "Получите ключ активации у разработчика.\n\n"
                    f"Ваш HWID: {self.license_manager.get_hardware_id_display()}\n"
                    "Передайте HWID разработчику.",
                    parent=self
                )
                return

            self.result = True
            self.quit()
        else:
            attempts, _ = self.license_manager.get_pin_status()
            remaining = max(0, 5 - attempts)
            messagebox.showerror(
                "Ошибка",
                f"Неверный PIN-код!\n"
                f"Осталось попыток: {remaining}",
                parent=self
            )
            self.pin_entry.delete(0, 'end')
            self.pin_entry.focus()

            # Проверяет блокировку
            blocked, minutes_left = self.license_manager.is_blocked()
            if blocked:
                messagebox.showwarning(
                    "Доступ заблокирован",
                    f"Приложение заблокировано на {minutes_left} минут!\n"
                    "Пожалуйста, подождите и попробуйте снова.",
                    parent=self
                )
                self.ok_btn.configure(state="disabled")

    def _on_cancel(self):
        """Закрывает приложение."""
        self.result = False
        self.quit()
