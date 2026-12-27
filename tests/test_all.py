"""Базовый набор OlyLab: 11 групп проверок без рабочих данных.

Запускать только через run_baseline.py --run из каталога tests.
Прямой запуск и импорт вне подтверждённой временной среды запрещены.
Функциональные модули приложения не изменяются.
"""
from pathlib import Path
import os
import sys


def refuse(message):
    print(message, file=sys.stderr)
    raise SystemExit(2)


def require_sandbox():
    """Проверка до любых импортов приложения: fail closed."""
    root = Path(__file__).resolve().parent
    if (
        __name__ != "__main__"
        or not sys.flags.isolated
        or Path.cwd().resolve() != root
        or not root.name.startswith("oly-baseline-")
        or root.parent.name != "test_output"
        or root.parent.parent.name != "tests"
        or not (root / ".oly-test-sandbox").is_file()
        or not os.environ.get("APPDATA")
        or Path(os.environ["APPDATA"]).resolve() != root / "appdata"
    ):
        refuse("REFUSED: запуск только через run_baseline.py --run из tests.")

    # Эти модули должен предварительно загрузить и проверить run_baseline.py.
    for name in ("config", "core.database", "core.license", "core.activation"):
        module = sys.modules.get(name)
        expected = root.joinpath(*name.split(".")).with_suffix(".py")
        if module is None or not getattr(module, "__file__", None):
            refuse("REFUSED: предварительная проверка среды не выполнена.")
        if Path(module.__file__).resolve() != expected.resolve():
            refuse("REFUSED: обнаружен модуль вне тестовой копии.")
    return root


ROOT = require_sandbox()
HEADLESS = sys.argv[1:] == ["--headless"]
LICENSE_ROOT = (ROOT / "appdata/Oly" if sys.platform == "win32" else
                ROOT / "home/Library/Application Support/Oly" if sys.platform == "darwin" else
                ROOT / "home/.config/Oly")

import hashlib
import json
import platform
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import datetime
from unittest.mock import patch

import customtkinter as ctk
from utils.tk_lifecycle import ManagedRoot
import config
from core import database as db
from core import license as lic
from core import hardware as hw
from core.activation import verify_serial
from activation_fixture import fixture_key as sign_fixture
from core.pin_dialog import PinDialog
from ui.calendar_widget import CalendarWidget
from utils.helpers import IconManager, resolve_ctk_color
from utils.task_categories import (
    CATEGORY_DISPLAY, DEFAULT_CATEGORY, get_category_display,
    IMPORTANT_DOT_COLOR, NORMAL_DOT_COLOR,
)

# Повторная проверка путей: даже при изменении запускающего скрипта.
for actual, expected in (
    (config.BASE_DIR, ROOT),
    (config.DATA_DIR, ROOT / "data"),
    (config.DB_PATH, ROOT / "data/tasks.db"),
    (db.DB_PATH, ROOT / "data/tasks.db"),
    (config.LOGS_DIR, ROOT / "logs"),
    (config.ASSETS_DIR, ROOT / "assets"),
    (lic.get_license_dir(), LICENSE_ROOT),
    (lic.LICENSE_FILE, LICENSE_ROOT / "license.dat"),
    (lic.ATTEMPTS_FILE, LICENSE_ROOT / "attempts.dat"),
):
    if Path(actual).resolve() != expected.resolve():
        refuse("REFUSED: путь данных не соответствует тестовой копии.")

passed_tests = 0
failed_tests = 0
warning_tests = 0
info_tests = 0
group_failures = 0
TEST_DATE = "2026-09-15"
TEST_HWID = hashlib.sha256(b"OlyLab synthetic hardware").hexdigest()
TEST_HWID_DISPLAY = "-".join(TEST_HWID[i:i + 4] for i in range(0, 16, 4))
TEST_PIN = "1234"  # Только тестовый PIN, никогда не используется вне песочницы.


def print_test_result(name, result, details=""):
    global passed_tests, failed_tests, warning_tests, info_tests
    if result == "PASS":
        passed_tests += 1
    elif result == "FAIL":
        failed_tests += 1
    elif result == "WARN":
        warning_tests += 1
    elif result == "INFO":
        info_tests += 1
    else:
        raise ValueError(f"Unknown test result: {result}")
    print(f"[{result}] {name}" + (f": {details}" if details else ""))


def check(name, condition, details=""):
    ok = bool(condition)
    print_test_result(name, "PASS" if ok else "FAIL", details)
    return ok


def require(name, condition, details=""):
    """Прервать зависимые проверки группы, если предусловие не выполнено."""
    if not check(name, condition, details):
        raise PrerequisiteFailed(name)


class PrerequisiteFailed(Exception):
    pass


def find_task(task_id, date=TEST_DATE):
    return next((row for row in db.get_tasks_by_date(date) if row[0] == task_id), None)


def find_subtask(task_id, sub_id):
    return next((row for row in db.get_subtasks_by_task_id(task_id) if row[0] == sub_id), None)


def test_database():
    require("Инициализация БД вернула успех", db.init_db() is True)
    require("Создан файл БД", Path(db.DB_PATH).is_file())
    with closing(sqlite3.connect(db.DB_PATH)) as conn:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
    require("Инициализация таблиц", {"tasks", "subtasks"} <= tables)

    # 2. Добавление и чтение конкретной задачи.
    text = "Тестовая задача"
    require("Добавление задачи", db.add_task(text, TEST_DATE, 1, "daily", "work", "14:30"))
    rows = db.get_tasks_by_date(TEST_DATE)
    require("Получение задачи по дате",
            len(rows) == 1 and rows[0][1:] == (text, 1, 0, "daily", "work", "14:30"))
    task_id = rows[0][0]
    new_text = "Обновлённая тестовая задача"

    check("Обновление текста задачи", db.update_task_text(task_id, new_text))
    updated = find_task(task_id)
    check("Проверка обновления текста", updated is not None and updated[1] == new_text)
    check("Статистика по месяцу", db.get_task_counts_for_month(2026, 9) ==
          {15: {"normal": 0, "urgent": 1}})
    check("Ближайшие задачи", db.get_upcoming_tasks(limit=10) ==
          [(new_text, TEST_DATE, 1, "work", "14:30")])

    # 3. Подзадачи: проверяем не только True от SQL-команды.
    require("Добавление подзадачи", db.add_subtask(task_id, "Тестовая подзадача 1"))
    require("Добавление второй подзадачи", db.add_subtask(task_id, "Тестовая подзадача 2"))
    subtasks = db.get_subtasks_by_task_id(task_id)
    require("Получение двух подзадач", len(subtasks) == 2 and
            {(r[1], r[2]) for r in subtasks} ==
            {("Тестовая подзадача 1", 0), ("Тестовая подзадача 2", 0)})
    sub_id = next(r[0] for r in subtasks if r[1] == "Тестовая подзадача 1")
    check("Обновление статуса подзадачи", db.update_subtask_status(sub_id, 1))
    row = find_subtask(task_id, sub_id)
    check("Статус подзадачи сохранён", row is not None and row[2] == 1)
    check("Обновление текста подзадачи", db.update_subtask_text(sub_id, "Обновлённая подзадача"))
    row = find_subtask(task_id, sub_id)
    check("Текст подзадачи сохранён", row is not None and row[1] == "Обновлённая подзадача")
    check("Удаление подзадачи", db.delete_subtask(sub_id))
    check("Подзадача удалена", find_subtask(task_id, sub_id) is None)

    check("Поиск задач (кириллица, регистр)", db.search_tasks("ТЕСТОВАЯ") ==
          [(new_text, TEST_DATE, 1)])
    # Фиксируем время только для проверки запроса, реальное системное время не меняется.
    with patch.object(db, "datetime") as clock:
        clock.now.return_value = datetime(2026, 9, 15, 14, 30)
        check("Будильник при совпадении даты и минуты", db.check_alarm_tasks() ==
              [(task_id, new_text, 1, "work")])

    check("Обновление статуса задачи", db.update_task_status(task_id, 1))
    row = find_task(task_id)
    check("Статус задачи сохранён", row is not None and row[3] == 1)
    check("Удаление задачи", db.delete_task(task_id))
    check("Задача удалена", find_task(task_id) is None)
    # Ожидание соответствует ON DELETE CASCADE в схеме приложения.
    check("Подзадачи удалённой задачи отсутствуют", db.get_subtasks_by_task_id(task_id) == [])


def test_hardware():
    first = hw.get_hardware_id()
    check("Полный HWID: 64 шестнадцатеричных символа",
          isinstance(first, str) and re.fullmatch(r"[0-9a-f]{64}", first) is not None)
    expected = "-".join(first[i:i + 4] for i in range(0, 16, 4))
    check("Форматированный HWID", hw.get_hardware_id_formatted() == expected)
    check("Стабильность HWID", hw.get_hardware_id() == first)
    check("Полный HWID согласован", hw.get_hardware_id_full() == first)
    info = hw.get_hardware_info()
    require("Информация об оборудовании", isinstance(info, dict))
    check("Поддержка текущей ОС", info.get("system") == platform.system() and
          platform.system() in ("Windows", "Darwin", "Linux"))
    # Не выводим реальные идентификаторы компьютера в протокол.
    for component in ("cpu_id", "disk_serial", "hostname"):
        print_test_result(f"Компонент: {component}", "PASS" if info.get(component) else "WARN",
                          "получен" if info.get(component) else "не получен")


@contextmanager
def license_case(name):
    """Отдельное состояние для каждой группы/ветви, фиктивный HWID."""
    folder = LICENSE_ROOT / name
    folder.mkdir(exist_ok=False)
    with patch.multiple(
        lic,
        LICENSE_DIR=folder,
        LICENSE_FILE=folder / "license.dat",
        ATTEMPTS_FILE=folder / "attempts.dat",
        get_hardware_id=lambda: TEST_HWID,
    ):
        yield


def fixture_key():
    return sign_fixture(TEST_HWID[:16])


def test_license():
    with license_case("license_case"):
        lm = lic.LicenseManager()
        check("HWID для отображения", lm.get_hardware_id_display() == TEST_HWID_DISPLAY)
        check("Полный HWID", lm.get_hardware_id_full() == TEST_HWID)
        check("Первый запуск", lm.is_first_run() is True)
        check("Начальное состояние активации", lm.is_activated() is False)
        check("Некорректный PIN отклонён", lm.create_pin("12") is False)
        require("Создание PIN-кода", lm.create_pin(TEST_PIN))
        check("PIN сохранён, но активация ещё требуется", lm.is_first_run() and lic.LICENSE_FILE.is_file())
        require("Сохранена лицензия", lic.LICENSE_FILE.is_file())
        record = json.loads(lic.LICENSE_FILE.read_text(encoding="utf-8"))
        require("Новый формат PIN-хеша", record.get("pin_kdf") == "pbkdf2-hmac-sha256" and
                record.get("pin_iterations") == 600_000)
        salt_hex = record.get("pin_salt")
        require("Соль: 16 случайных байт в hex-формате",
                isinstance(salt_hex, str) and re.fullmatch(r"[0-9a-f]{32}", salt_hex) is not None)
        expected_hash = hashlib.pbkdf2_hmac(
            "sha256", TEST_PIN.encode("utf-8"), bytes.fromhex(salt_hex), 600_000, dklen=32
        ).hex()
        check("PIN хранится как хеш", record.get("pin_hash") == expected_hash and
              TEST_PIN not in record.values())
        key = fixture_key()
        check("Генерация ключа", re.fullmatch(r"[A-Za-z0-9_-]{86}", key) is not None)
        check("Неправильный ключ отклонён", lm.activate("XXXX-XXXX-XXXX-XXXX") is False
              and not lm.is_activated())
        check("Активация ещё требуется после повторной загрузки", lic.LicenseManager().is_first_run())
        check("Активация с правильным ключом", lm.activate(key) is True and lm.is_activated())
        saved = json.loads(lic.LICENSE_FILE.read_text(encoding="utf-8"))
        check("Ключ и полный HWID сохранены", saved.get("serial_key") == key and
              saved.get("hw_id") == TEST_HWID and saved.get("activated") is True)
        lm = lic.LicenseManager()
        check("Активация сохранена после повторной загрузки", lm.is_activated() and not lm.is_first_run())
        check("Правильный PIN", lm.verify_pin(TEST_PIN) is True)
        for _ in range(lic.MAX_PIN_ATTEMPTS - 1):
            if lm.verify_pin("0000"):
                raise AssertionError("Неправильный PIN принят")
        check("До порога блокировки доступ не заблокирован", lm.is_blocked() == (False, None))
        check("Неправильный PIN отклонён", lm.verify_pin("0000") is False)
        blocked, minutes = lm.is_blocked()
        check("Блокировка после пяти неудачных попыток",
              blocked is True and isinstance(minutes, int) and
              0 < minutes <= lic.BLOCK_TIME_MINUTES)
        check("Правильный PIN при блокировке отклоняется", lm.verify_pin(TEST_PIN) is False)
        status = lm.get_pin_status_info()
        check("Статус PIN соответствует состоянию",
              status.get("exists") is True and status.get("activated") is True and
              status.get("attempts") == lic.MAX_PIN_ATTEMPTS and status.get("blocked") is True)


    # Независимые фикстуры: одинаковый PIN должен иметь разные соли/хеши.
    with license_case("pin_salt_a"):
        require("Первый PIN для проверки соли", lic.LicenseManager().create_pin(TEST_PIN))
        a = json.loads(lic.LICENSE_FILE.read_text(encoding="utf-8"))
    with license_case("pin_salt_b"):
        require("Второй PIN для проверки соли", lic.LicenseManager().create_pin(TEST_PIN))
        b = json.loads(lic.LICENSE_FILE.read_text(encoding="utf-8"))
        check("Одинаковые PIN имеют разные соли и хеши",
              a.get("pin_salt") != b.get("pin_salt") and
              a.get("pin_hash") != b.get("pin_hash"))
        check("PIN доступен после повторной загрузки", lic.LicenseManager().verify_pin(TEST_PIN))

    with license_case("pin_legacy"):
        legacy = {"pin_hash": hashlib.sha256(b"legacy-test").hexdigest(), "activated": True}
        lic.LICENSE_FILE.write_text(json.dumps(legacy), encoding="utf-8")
        lm = lic.LicenseManager()
        check("Старая лицензия не принимается", lm.is_first_run() and not lm.is_activated() and
              not lm.verify_pin(TEST_PIN))

    with license_case("pin_malformed"):
        require("Подготовка повреждённой лицензии", lic.LicenseManager().create_pin(TEST_PIN))
        original = json.loads(lic.LICENSE_FILE.read_text(encoding="utf-8"))
        for field, value in (("pin_salt", "bad"), ("pin_hash", "bad"),
                             ("pin_iterations", 10**12), ("pin_kdf", "sha256")):
            damaged = dict(original, **{field: value})
            lic.LICENSE_FILE.write_text(json.dumps(damaged), encoding="utf-8")
            lm = lic.LicenseManager()
            check(f"Некорректный {field} отклонён", lm.is_first_run() and
                  not lm.is_activated() and not lm.verify_pin(TEST_PIN))


    with license_case("activation_first"):
        key = fixture_key()
        lm = lic.LicenseManager()
        check("Активация без PIN не создаёт лицензию", not lm.activate(key) and
              not lic.LICENSE_FILE.exists() and not lm.is_activated())
        check("Неверный ключ не сохраняет PIN", not lm.activate_first_run(TEST_PIN, "XXXX-XXXX-XXXX-XXXX")
              and not lic.LICENSE_FILE.exists() and lm.is_first_run())
        check("Неверный PIN не сохраняет лицензию", not lm.activate_first_run("12", key)
              and not lic.LICENSE_FILE.exists())
        lm = lic.LicenseManager()
        check("После ошибки и перезапуска доступна активация", lm.is_first_run())
        require("Повторная попытка активации успешна", lm.activate_first_run(TEST_PIN, key))
        check("Первая активация сохранена целиком", lic.LICENSE_FILE.is_file() and
              lm.is_activated() and not lm.is_first_run())
        reloaded = lic.LicenseManager()
        check("Первичная лицензия работает после перезапуска",
              reloaded.is_activated() and not reloaded.is_first_run() and reloaded.verify_pin(TEST_PIN))
        original = json.loads(lic.LICENSE_FILE.read_text(encoding="utf-8"))
        for field, value in (("hw_id", TEST_HWID[:-1] + ("0" if TEST_HWID[-1] != "0" else "1")),
                             ("serial_key", "XXXX-XXXX-XXXX-XXXX"),
                             ("serial_key", None), ("activated", "true")):
            damaged = dict(original, **{field: value})
            lic.LICENSE_FILE.write_text(json.dumps(damaged), encoding="utf-8")
            invalid = lic.LicenseManager()
            check(f"Некорректная лицензия ({field}) отклоняется",
                  not invalid.is_activated() and invalid.is_first_run() and not invalid.verify_pin(TEST_PIN))
        check("Повторная активация не доверяет устаревшему статусу в памяти",
              not lm.activate(key) and not lm.is_activated())
        lic.LICENSE_FILE.write_text(json.dumps(original), encoding="utf-8")
        with patch.object(lic, "get_hardware_id", return_value="0" * 64):
            foreign = lic.LicenseManager()
            check("Лицензия при изменении HWID отклонена", foreign.is_first_run() and not foreign.is_activated())

    with license_case("activation_write_failure"):
        lm = lic.LicenseManager()
        with patch.object(lic.os, "replace", side_effect=OSError("test write failure")):
            check("Ошибка записи: первичная активация отклонена",
                  not lm.activate_first_run(TEST_PIN, fixture_key()) and
                  lm.is_first_run() and not lic.LICENSE_FILE.exists())
        check("После ошибки нет временных файлов", not list(lic.LICENSE_DIR.glob(".license-*.tmp")))
        require("PIN сохранён для проверки повторной записи", lm.create_pin(TEST_PIN))
        previous = lic.LICENSE_FILE.read_bytes()
        with patch.object(lic.os, "replace", side_effect=OSError("test write failure")):
            check("Ошибка записи: прежняя запись сохранена",
                  not lm.activate(fixture_key()) and not lm.is_activated() and
                  lic.LICENSE_FILE.read_bytes() == previous)
        check("После неудачной замены нет временных файлов", not list(lic.LICENSE_DIR.glob(".license-*.tmp")))
        check("Активация после устранения ошибки записи", lm.activate(fixture_key()) and
              lic.LicenseManager().is_activated())


def test_helpers():
    old_mode = ctk.get_appearance_mode()
    try:
        for mode, expected in (("Light", "#FFFFFF"), ("Dark", "#000000")):
            ctk.set_appearance_mode(mode)
            check(f"resolve_ctk_color ({mode})",
                  resolve_ctk_color(("#FFFFFF", "#000000")) == expected)
    finally:
        ctk.set_appearance_mode(old_mode)
    for size in ((14, 14), (16, 16)):
        icons = IconManager.get_icons_dict(size=size)
        check(f"IconManager {size}", set(icons) == set(IconManager.ALL_TAGS) and
              all(icon.cget("size") == size for icon in icons.values()))
        check(f"Необходимые иконки {size}",
              {"plan", "work", "home", "important", "time"} <= set(icons))


def test_categories():
    categories = {
        "important": ("ВАЖНО", "important"), "work": ("РАБОТА", "work"),
        "home": ("ДОМ", "home"), "health": ("ЗДОРОВЬЕ", "health"),
        "rest": ("ОТДЫХ", "rest"), "sport": ("СПОРТ", "sport"),
        "study": ("УЧЁБА", "study"), "shop": ("ПОКУПКИ", "shop"),
        "finance": ("ФИНАНСЫ", "finance"), "calls": ("ЗВОНКИ", "calls"),
        "meetings": ("ВСТРЕЧИ", "meetings"), "other": ("ДРУГОЕ", "other"),
    }
    for name, (text, icon) in categories.items():
        actual = get_category_display(name)
        check(f"Категория: {name}",
              actual[0].strip().replace("Ё", "Е") == text.replace("Ё", "Е") and
              bool(actual[1]) and actual[2] == icon)
    expected = CATEGORY_DISPLAY[DEFAULT_CATEGORY]
    check("Несуществующая категория", get_category_display("nonexistent") == expected)
    check("Пустая категория", get_category_display("") == expected)
    check("Индикаторы важности",
          bool(IMPORTANT_DOT_COLOR) and bool(NORMAL_DOT_COLOR) and
          IMPORTANT_DOT_COLOR != NORMAL_DOT_COLOR)


def test_critical_zones():
    required_files = (
        "main.py", "config.py", "core/database.py", "core/hardware.py",
        "core/license.py", "core/pin_dialog.py", "ui/main_window.py",
        "ui/calendar_widget.py", "ui/styles.py", "ui/task_window.py",
        "utils/helpers.py", "utils/task_categories.py",
    )
    assets = (
        "assets/icons/oly_logo.ico", "assets/icons/plan.png", "assets/icons/work.png",
        "assets/icons/important.png", "assets/icons/time.png",
        "assets/fonts/fontawesome-webfont.ttf", "assets/sounds/pyk-toon-n-n.wav",
    )
    for relative in required_files + assets:
        check(f"Файл: {relative}", (ROOT / relative).is_file())
    check("EULA", (ROOT / "licenses/EULA.txt").is_file())
    check("Папка логов", Path(config.LOGS_DIR).is_dir())
    check("Файл БД", Path(config.DB_PATH).is_file() and Path(config.DB_PATH).stat().st_size > 0)
    check("AUTO_LOCK_TIME: положительное значение", config.AUTO_LOCK_TIME > 0)
    check("BASE_DIR", Path(config.BASE_DIR).resolve() == ROOT)
    check("DATA_DIR", Path(config.DATA_DIR).resolve() == ROOT / "data")
    check("ASSETS_DIR", Path(config.ASSETS_DIR).resolve() == ROOT / "assets")


def test_secrets():
    # Временный тестовый ключ и синтетический HWID.
    check("Персональные модули не скопированы и не загружены",
          not (ROOT / "core/secrets.py").exists() and
          not (ROOT / "_ADMIN_STUFF").exists() and "core.secrets" not in sys.modules)
    check("Подпись соответствует тестовому HWID",
          verify_serial(TEST_HWID_DISPLAY, fixture_key()))
    logs = sorted(Path(config.LOGS_DIR).glob("app.log*"))
    require("Доступен тестовый лог", bool(logs))
    for file in logs:
        content = file.read_text(encoding="utf-8")
        check(f"Синтетический ключ отсутствует в {file.name}", fixture_key() not in content)
    source = (ROOT / "core/license.py").read_text(encoding="utf-8")
    check("Приложение не импортирует персональные секреты", "core.secrets" not in source)
    print_test_result("Рабочие секреты", "INFO", "не загружались; проверка реальных секретов выполняется отдельно")


def test_cross_platform():
    system = platform.system()
    check("Текущая ОС входит в заявленный список", system in ("Windows", "Darwin", "Linux"), system)
    check("Абсолютный путь к проекту", Path(config.BASE_DIR).is_absolute())
    check("HWID на текущей ОС", re.fullmatch(r"[0-9a-f]{64}", hw.get_hardware_id()) is not None)
    check("Путь к лицензии", lic.get_license_dir().resolve() == LICENSE_ROOT)
    print_test_result("Другие ОС", "INFO", "этот запуск проверяет только текущую ОС")


def callback_errors(window):
    """Регистрируем Python-исключения Tk; Tcl stderr остаётся видимым."""
    errors = []

    def report(exc_type, exc_value, _traceback):
        errors.append(f"{exc_type.__name__}: {exc_value}")

    window.report_callback_exception = report
    return errors


def test_ui_components():
    root = ManagedRoot()
    errors = callback_errors(root)
    try:
        root.withdraw()
        calendar = CalendarWidget(root, 9, 2026)
        calendar.pack()
        calendar.update_dates(9, 2026)
        root.update()
        check("CalendarWidget создан", calendar.winfo_exists())
        check("Сетка календаря содержит 42 ячейки", len(calendar.day_frames) == 42)
        check("Отображён выбранный месяц", calendar.month == 9 and calendar.year == 2026)
        check("Календарь содержит 15 сентября",
              any(item.get("real_date") == TEST_DATE for item in calendar.day_frames))
    finally:
        root.destroy()
    check("Python-колбэки календаря без ошибок", not errors, "; ".join(errors))


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def replace_entry(entry, value):
    entry.delete(0, "end")
    entry.insert(0, value)


def test_pin_dialog():
    # PinDialog сам является CTk-корнем. Не создаём дополнительный root.
    with license_case("pin_first"):
        dialog = PinDialog(lic.LicenseManager())
        errors = callback_errors(dialog)
        try:
            dialog.withdraw()
            require("Диалог первого запуска создан", dialog.winfo_exists() and dialog.is_first_run)
            check("Заголовок первого запуска", dialog.title() == "Oly — Первый запуск")
            require("Поля первого запуска", all(hasattr(dialog, name) for name in
                   ("pin_entry", "confirm_entry", "serial_entry", "ok_btn", "cancel_btn")))
            check("HWID отображается", any(
                isinstance(w, ctk.CTkLabel) and TEST_HWID_DISPLAY in str(w.cget("text"))
                for w in descendants(dialog)))
            check("Кнопка копирования", any(
                isinstance(w, ctk.CTkButton) and "Копировать" in str(w.cget("text"))
                for w in descendants(dialog)))
            check("Кнопка OK изначально disabled", dialog.ok_btn.cget("state") == "disabled")
            replace_entry(dialog.pin_entry, TEST_PIN)
            replace_entry(dialog.confirm_entry, TEST_PIN)
            dialog._on_input_change()
            check("Только PIN без ключа: OK disabled", dialog.ok_btn.cget("state") == "disabled")
            replace_entry(dialog.serial_entry, "ABC")
            dialog._on_input_change()
            check("Неполный ключ: OK disabled", dialog.ok_btn.cget("state") == "disabled")
            replace_entry(dialog.serial_entry, fixture_key())
            dialog._on_input_change()
            check("Все поля заполнены: OK normal", dialog.ok_btn.cget("state") == "normal")
            replace_entry(dialog.confirm_entry, "5678")
            dialog._on_input_change()
            check("Разные PIN: OK disabled", dialog.ok_btn.cget("state") == "disabled")
            replace_entry(dialog.confirm_entry, TEST_PIN)
            with patch.object(dialog, "clipboard_get", return_value="  " + fixture_key() + "\n"):
                dialog._handle_paste()
            check("Вставка сохраняет регистр и все символы", dialog.serial_entry.get() == fixture_key())
            check("После вставки: OK normal", dialog.ok_btn.cget("state") == "normal")
            # Проверка реального обработчика GUI без модальных окон.
            replace_entry(dialog.serial_entry, "A" * 86)
            with patch("core.pin_dialog.messagebox.showerror") as error:
                dialog._on_activate_first_run()
                check("GUI: неверный ключ отклонён до записи PIN",
                      error.called and not dialog.result and not lic.LICENSE_FILE.exists())
                check("GUI: после ошибки ключ очищен, OK disabled",
                      dialog.serial_entry.get() == "" and dialog.ok_btn.cget("state") == "disabled")
            replace_entry(dialog.serial_entry, fixture_key())
            with patch("core.pin_dialog.messagebox.showerror") as error:
                dialog._on_activate_first_run()
                check("GUI: повторная активация успешна", not error.called and dialog.result and
                      lic.LicenseManager().is_activated())
            dialog.update()
        finally:
            dialog.destroy()
        check("Python-колбэки первого запуска без ошибок", not errors, "; ".join(errors))

    with license_case("pin_repeat"):
        lm = lic.LicenseManager()
        require("Подготовка повторного запуска", lm.create_pin(TEST_PIN) and lm.activate(fixture_key()))
        dialog = PinDialog(lic.LicenseManager())
        errors = callback_errors(dialog)
        try:
            dialog.withdraw()
            require("Диалог повторного запуска создан", dialog.winfo_exists() and not dialog.is_first_run)
            check("Заголовок повторного запуска", dialog.title() == "Oly — Защита")
            require("Элементы повторного запуска", all(hasattr(dialog, name) for name in
                   ("pin_entry", "ok_btn", "cancel_btn")))
            check("Кнопка OK изначально disabled", dialog.ok_btn.cget("state") == "disabled")
            replace_entry(dialog.pin_entry, "1")
            dialog._on_pin_change()
            check("Одна цифра: OK disabled", dialog.ok_btn.cget("state") == "disabled")
            replace_entry(dialog.pin_entry, TEST_PIN)
            dialog._on_pin_change()
            check("Четыре цифры: OK normal", dialog.ok_btn.cget("state") == "normal")
            dialog.update()
        finally:
            dialog.destroy()
        check("Python-колбэки повторного запуска без ошибок", not errors, "; ".join(errors))


def test_performance():
    date = "2026-09-16"
    # Состояние изолировано, а дата не пересекается с функциональной группой.
    existing = {row[0] for row in db.get_tasks_by_date(date)}
    inserted = 0
    start = time.perf_counter()
    for i in range(100):
        if db.add_task(f"Тест производительности {i}", date):
            inserted += 1
    elapsed = time.perf_counter() - start
    try:
        created = [row for row in db.get_tasks_by_date(date) if row[0] not in existing]
        ok = check("Добавлены все 100 задач", inserted == 100 and len(created) == 100 and
                   {row[1] for row in created} == {f"Тест производительности {i}" for i in range(100)})
        if ok:
            print_test_result("Скорость БД (100 задач)", "PASS" if elapsed < 1 else "WARN",
                              f"{elapsed:.3f} с (прежний ориентир 1 с)")
        else:
            print_test_result("Скорость БД", "INFO", "не оценивается при неполном наборе записей")
    finally:
        for row in db.get_tasks_by_date(date):
            if row[0] not in existing:
                db.delete_task(row[0])
    check("Очистка после теста производительности",
          {row[0] for row in db.get_tasks_by_date(date)} == existing)


def main():
    global group_failures
    groups = (
        ("База данных", test_database),
        ("HWID и оборудование", test_hardware),
        ("Лицензирование", test_license),
        ("Вспомогательные функции", test_helpers),
        ("Категории", test_categories),
        ("Критические участки", test_critical_zones),
        ("Секреты", test_secrets),
        ("Кроссплатформенность", test_cross_platform),
        ("PIN-диалог", test_pin_dialog),
        ("UI-компоненты", test_ui_components),
        ("Производительность", test_performance),
    )
    print(f"OLY v1.0 BASELINE | {datetime.now().isoformat(timespec='seconds')}")
    print(f"OS: {platform.system()} {platform.release()} | Python: {sys.version.split()[0]}")
    skipped_groups = 0
    for number, (title, function) in enumerate(groups, 1):
        print(f"\n=== {number}/{len(groups)}. {title} ===", flush=True)
        if HEADLESS and function in (test_pin_dialog, test_ui_components):
            skipped_groups += 1
            print_test_result(title, "INFO", "GUI пропущен в headless-режиме")
            continue
        failures_before = failed_tests
        try:
            function()
        except PrerequisiteFailed as exc:
            print_test_result("Зависимые проверки группы пропущены", "INFO", str(exc))
        except Exception as exc:
            print_test_result("Необработанное исключение группы", "FAIL",
                              f"{type(exc).__name__}: {exc}")
        if failed_tests > failures_before:
            group_failures += 1
    print("\n=== ИТОГИ ===")
    print(f"Группы без зарегистрированных FAIL: {len(groups) - skipped_groups - group_failures}/{len(groups)}")
    print(f"Пропущено групп: {skipped_groups}")
    print(f"PASS: {passed_tests}")
    print(f"FAIL: {failed_tests}")
    print(f"WARN: {warning_tests}")
    print(f"INFO: {info_tests}")
    print(f"ВСЕГО PASS/FAIL/WARN: {passed_tests + failed_tests + warning_tests}")
    if failed_tests:
        print("BASELINE: FAILED — см. список ошибок.")
        return 1
    if warning_tests:
        print("BASELINE: PASSED WITH WARNINGS — требуется анализ.")
    else:
        print("BASELINE: PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
