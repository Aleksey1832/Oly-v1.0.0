"""
config.py — центральный конфигурационный файл приложения Oly.

Здесь определяются:
- базовые пути приложения (папка данных, папка assets, путь к файлу базы данных SQLite);
- вспомогательные настройки (например, время автоблокировки);
- папка и настройка логирования (все события приложения пишутся и в файл, и в консоль).

Этот файл не содержит логики самого приложения — только пути и глобальную
настройку, которые импортируются во всех остальных модулях (main_window.py,
task_window.py, database.py и т.д.).

В разработке данные остаются в папке проекта. В сборке EXE пользовательские
данные и логи хранятся в каталоге профиля пользователя, а не в Program Files.
Ресурсы assets читаются из каталога сборки.
"""

import os
import sys
import logging
from logging.handlers import RotatingFileHandler


def _get_bundle_dir() -> str:
    """
    Возвращает папку, где физически лежат ресурсы, вшитые в сборку (assets/).
    В onefile-режиме это временная папка распаковки — именно туда Nuitka/PyInstaller
    кладут файлы, подключённые через --include-data-dir / --add-data.
    """
    return os.path.dirname(os.path.abspath(__file__))


def _is_bundled() -> bool:
    return bool(getattr(sys, "frozen", False) or "__compiled__" in globals())


def _get_persistent_dir() -> str:
    """Разработка: каталог проекта. Сборка: данные текущего пользователя."""
    if not _is_bundled():
        return os.path.dirname(os.path.abspath(__file__))
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~/AppData/Roaming")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(os.path.abspath(base), "Oly")


# --- БАЗОВЫЕ ПУТИ ПРИЛОЖЕНИЯ ---
BASE_DIR = _get_bundle_dir()                                  # Для чтения вшитых ресурсов
ASSETS_DIR = os.path.join(BASE_DIR, "assets")                 # Папка с иконками, шрифтами и прочими ресурсами

PERSISTENT_DIR = _get_persistent_dir()                        # Для хранения пользовательских данных
DATA_DIR = PERSISTENT_DIR if _is_bundled() else os.path.join(PERSISTENT_DIR, "data")

# Создаёт папку данных, если её ещё нет (например, при первом запуске приложения)
os.makedirs(DATA_DIR, exist_ok=True)

DB_PATH = os.path.join(DATA_DIR, "tasks.db")  # Полный путь к файлу базы данных SQLite

# --- НАСТРОЙКИ ВРЕМЕНИ ---
AUTO_LOCK_TIME = 300000  # 5 минут в миллисекундах (для будущего функционала, если понадобится)


# --- НАСТРОЙКА ЛОГИРОВАНИЯ ---
LOGS_DIR = os.path.join(PERSISTENT_DIR, "logs")  # Папка, куда складываются лог-файлы приложения

# Создаёт папку для логов, если её ещё нет
os.makedirs(LOGS_DIR, exist_ok=True)

# Настраивает глобальный логгер: пишет события и в файл app.log, и в консоль
logging.basicConfig(
    level=logging.WARNING,                                               # Минимальный уровень: WARNING и выше
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',       # Формат строки лога: время — имя — уровень — сообщение
    handlers=[
        RotatingFileHandler(                           # Пишет в файл logs/app.log
            os.path.join(LOGS_DIR, "app.log"),
            maxBytes=5 * 1024 * 1024,                  # 5 МБ
            backupCount=3,                             # Хранить 3 файла: app.log, app.log.1, app.log.2
            encoding='utf-8'
        ),
        logging.StreamHandler()  # Дублирует вывод в консоль (например, в консоль PyCharm)
    ]
)

# Единый логгер, который импортируется и используется во всех остальных файлах приложения
logger = logging.getLogger("Oly")
