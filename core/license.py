"""
Модуль лицензирования Oly.
Хранит хеш PIN-кода (PBKDF2-HMAC-SHA256 + индивидуальная случайная соль).
Проверяет подпись серийного ключа (Ed25519).
Защита от подбора PIN-кода (блокировка после 5 попыток).
"""
import os
import json
import hashlib
import hmac
import secrets
import tempfile
from pathlib import Path
from typing import Optional, Tuple
from datetime import datetime, timedelta
import platform

from config import logger
from core.hardware import get_hardware_id
from core.activation import verify_serial


# Путь к папке с лицензией (кросс-платформенно)
def get_license_dir() -> Path:
    """Возвращает путь к папке с лицензией в зависимости от ОС."""
    system = platform.system()

    if system == "Windows":
        base = Path(os.environ.get("APPDATA") or os.path.expanduser("~/AppData/Roaming"))
    elif system == "Darwin":  # macOS
        base = Path(os.path.expanduser("~/Library/Application Support"))
    else:  # Linux и другие
        base = Path(os.path.expanduser("~/.config"))

    return base / "Oly"


LICENSE_DIR = get_license_dir()
LICENSE_FILE = LICENSE_DIR / "license.dat"
ATTEMPTS_FILE = LICENSE_DIR / "attempts.dat"
LICENSE_DIR.mkdir(parents=True, exist_ok=True)

# Настройки защиты
MAX_PIN_ATTEMPTS = 5
BLOCK_TIME_MINUTES = 15

# Формат PIN-хеша. Старые лицензии не мигрируются.
PIN_KDF = "pbkdf2-hmac-sha256"
PIN_ITERATIONS = 600_000
PIN_SALT_BYTES = 16
PIN_HASH_BYTES = 32


def _derive_pin_hash(pin_code: str, salt: bytes) -> str:
    """Вычисляет хеш PIN с индивидуальной солью."""
    return hashlib.pbkdf2_hmac(
        "sha256", pin_code.encode("utf-8"), salt, PIN_ITERATIONS,
        dklen=PIN_HASH_BYTES,
    ).hex()


class LicenseManager:
    """Менеджер лицензий с защитой от подбора PIN-кода."""

    def __init__(self):
        self.hw_id = get_hardware_id()
        self.hw_id_formatted = "-".join(self.hw_id[i:i + 4] for i in range(0, 16, 4))
        self._attempts_io_failed = False
        self._pin_hash = None
        self._pin_salt = None
        self._is_activated = False
        self._load_license()

    def _load_license(self):
        """Загружает лицензию из файла."""
        if LICENSE_FILE.exists():
            try:
                with open(LICENSE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    # Принимаем только утверждённый новый формат и фиксированное
                    # число итераций: файл не может увеличить стоимость проверки.
                    if (
                        data.get("pin_kdf") != PIN_KDF
                        or type(data.get("pin_iterations")) is not int
                        or data["pin_iterations"] != PIN_ITERATIONS
                    ):
                        raise ValueError("Неподдерживаемый формат PIN")
                    salt_hex = data.get("pin_salt")
                    pin_hash = data.get("pin_hash")
                    if (
                        not isinstance(salt_hex, str)
                        or len(salt_hex) != PIN_SALT_BYTES * 2
                        or not isinstance(pin_hash, str)
                        or len(pin_hash) != PIN_HASH_BYTES * 2
                    ):
                        raise ValueError("Некорректный формат PIN")
                    salt = bytes.fromhex(salt_hex)
                    if (
                        len(salt) != PIN_SALT_BYTES
                        or salt.hex() != salt_hex
                        or bytes.fromhex(pin_hash).hex() != pin_hash
                    ):
                        raise ValueError("Некорректный формат PIN")
                    if data.get("hw_id") != self.hw_id:
                        raise ValueError("Лицензия другого компьютера")
                    activated = data.get("activated")
                    if type(activated) is not bool:
                        raise ValueError("Некорректный статус активации")
                    if activated and not self.is_valid_serial_key(data.get("serial_key")):
                        raise ValueError("Некорректный серийный ключ лицензии")
                    self._pin_hash = pin_hash
                    self._pin_salt = salt
                    self._is_activated = activated
                    logger.info("Лицензия загружена")  # ✅
            except Exception:
                # Не выводим содержимое повреждённой лицензии в лог.
                logger.warning("Лицензия не загружена: старый или некорректный формат, требуется новая активация")
                self._pin_hash = None
                self._pin_salt = None
                self._is_activated = False
        else:
            logger.info("Первый запуск — лицензия будет создана")  # ✅
            self._pin_hash = None
            self._pin_salt = None
            self._is_activated = False

    def is_first_run(self) -> bool:
        """Требуется полная активация, если действующей лицензии нет."""
        return not LICENSE_FILE.exists() or self._pin_hash is None or not self._is_activated

    def is_activated(self) -> bool:
        """Проверяет, активировано ли приложение."""
        return self._is_activated

    @staticmethod
    def get_pin_status() -> Tuple[int, Optional[datetime]]:
        """Читает счётчик. Повреждение не сбрасывает защиту до нуля."""
        try:
            with ATTEMPTS_FILE.open("r", encoding="utf-8") as file:
                record = json.load(file)
        except FileNotFoundError:
            return 0, None
        except (OSError, ValueError):
            return LicenseManager._recover_attempts()

        try:
            attempts = record.get("attempts")
            if type(attempts) is not int or not 0 <= attempts <= MAX_PIN_ATTEMPTS:
                raise ValueError("Invalid attempt count")
            deadline = record.get("block_until")
            if attempts == MAX_PIN_ATTEMPTS:
                if not isinstance(deadline, str):
                    raise ValueError("Missing deadline")
                block_until = datetime.fromisoformat(deadline)
                if block_until.tzinfo is not None or block_until > datetime.now() + timedelta(minutes=BLOCK_TIME_MINUTES):
                    raise ValueError("Invalid deadline")
                return attempts, block_until
            if deadline is not None:
                raise ValueError("Unexpected deadline")
            return attempts, None
        except (ValueError, TypeError, AttributeError, OverflowError):
            return LicenseManager._recover_attempts()

    @staticmethod
    def _recover_attempts() -> Tuple[int, datetime]:
        """При повреждении создаёт ограниченный по времени защитный интервал."""
        deadline = datetime.now() + timedelta(minutes=BLOCK_TIME_MINUTES)
        logger.warning("Некорректный счётчик PIN: доступ временно заблокирован")
        LicenseManager._write_json(ATTEMPTS_FILE, {
            "attempts": MAX_PIN_ATTEMPTS,
            "block_until": deadline.isoformat(),
        })
        return MAX_PIN_ATTEMPTS, deadline

    def _record_attempt(self, success: bool) -> bool:
        if success:
            try:
                ATTEMPTS_FILE.unlink(missing_ok=True)
                return True
            except OSError:
                self._attempts_io_failed = True
                logger.warning("Не удалось сбросить счётчик PIN")
                return False

        attempts, deadline = self.get_pin_status()
        attempts = min(attempts + 1, MAX_PIN_ATTEMPTS)
        record = {"attempts": attempts}
        if attempts >= MAX_PIN_ATTEMPTS:
            record["block_until"] = (deadline or (
                datetime.now() + timedelta(minutes=BLOCK_TIME_MINUTES)
            )).isoformat()
        if not self._write_json(ATTEMPTS_FILE, record):
            self._attempts_io_failed = True
            return False
        return True

    def is_blocked(self) -> Tuple[bool, Optional[int]]:
        if self._attempts_io_failed:
            return True, BLOCK_TIME_MINUTES
        _, block_until = self.get_pin_status()
        if block_until is not None:
            now = datetime.now()
            if now < block_until:
                return True, max(1, int((block_until - now).total_seconds() / 60) + 1)
            try:
                ATTEMPTS_FILE.unlink(missing_ok=True)
            except OSError:
                self._attempts_io_failed = True
                logger.warning("Не удалось удалить истёкший счётчик PIN")
                return True, BLOCK_TIME_MINUTES
        return False, None

    @staticmethod
    def _write_json(path: Path, data: dict) -> bool:
        """Сохраняет JSON через атомарную замену в том же каталоге."""
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent,
                prefix=f".{path.stem}-", suffix=".tmp", delete=False,
            ) as file:
                temporary = Path(file.name)
                json.dump(data, file, ensure_ascii=False, indent=2)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, path)
            return True
        except (OSError, ValueError, TypeError):
            logger.error("Не удалось сохранить файл состояния")
            return False
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Не удалось удалить временный файл состояния")

    @staticmethod
    def _write_license(data: dict) -> bool:
        return LicenseManager._write_json(LICENSE_FILE, data)

    @staticmethod
    def _is_valid_pin(pin_code: str) -> bool:
        return isinstance(pin_code, str) and len(pin_code) == 4 and pin_code.isdigit()

    def _save_new_pin(self, pin_code: str, serial_key: Optional[str] = None) -> bool:
        """Создаёт новую запись PIN. Состояние меняется только после записи."""
        if self._is_activated or not self._is_valid_pin(pin_code):
            return False

        salt = secrets.token_bytes(PIN_SALT_BYTES)
        pin_hash = _derive_pin_hash(pin_code, salt)
        now = datetime.now().isoformat()
        activated = serial_key is not None
        license_data = {
            "pin_hash": pin_hash,
            "pin_kdf": PIN_KDF,
            "pin_salt": salt.hex(),
            "pin_iterations": PIN_ITERATIONS,
            "hw_id": self.hw_id,
            "created_at": now,
            "version": "1.0",
            "os": platform.system(),
            "hostname": platform.node(),
            "activated": activated,
            "serial_key": serial_key,
        }
        if activated:
            license_data["activated_at"] = now

        # При создании нового PIN нельзя подтверждать вход, если состояние
        # счётчика недоступно. Действующую активную лицензию этот путь не меняет.
        try:
            ATTEMPTS_FILE.unlink(missing_ok=True)
        except OSError:
            self._attempts_io_failed = True
            logger.warning("Не удалось очистить счётчик попыток перед созданием PIN")
            return False
        if not self._write_license(license_data):
            return False

        self._pin_hash = pin_hash
        self._pin_salt = salt
        self._is_activated = activated
        self._attempts_io_failed = False

        logger.info("Приложение активировано" if activated else "PIN-код создан")
        return True

    def create_pin(self, pin_code: str) -> bool:
        """Сохраняет PIN без активации. Для первого запуска UI использует activate_first_run."""
        return self._save_new_pin(pin_code)

    def is_valid_serial_key(self, serial_key: str) -> bool:
        """Проверяет подпись по открытому ключу; не изменяет состояние."""
        return verify_serial(self.hw_id[:16], serial_key)

    def activate_first_run(self, pin_code: str, serial_key: str) -> bool:
        """Проверяет PIN и ключ, затем сохраняет активную лицензию одной записью."""
        if not self._is_valid_pin(pin_code) or not self.is_valid_serial_key(serial_key):
            return False
        return self._save_new_pin(pin_code, serial_key.strip())

    def verify_pin(self, pin_code: str) -> bool:
        """
        Проверяет PIN-код с учётом блокировки.
        """
        # Проверяем блокировку
        blocked, minutes_left = self.is_blocked()
        if blocked:
            logger.warning(f"Попытка входа во время блокировки. Осталось {minutes_left} мин.")  # ✅
            return False

        if not self._pin_hash or self._pin_salt is None:
            return False

        if not isinstance(pin_code, str) or len(pin_code) != 4 or not pin_code.isdigit():
            self._record_attempt(False)
            return False

        pin_hash = _derive_pin_hash(pin_code, self._pin_salt)

        if hmac.compare_digest(pin_hash, self._pin_hash):
            return self._record_attempt(True)
        else:
            self._record_attempt(False)
            return False

    def activate(self, serial_key: str) -> bool:
        """Активирует ранее сохранённый PIN, если он ещё не активирован."""
        if not self.is_valid_serial_key(serial_key):
            return False
        if self._is_activated:
            # При повторном запросе не подтверждаем устаревшее состояние из памяти.
            self._load_license()
            return self._is_activated
        if self._pin_hash is None or self._pin_salt is None:
            return False
        try:
            data = json.loads(LICENSE_FILE.read_text(encoding="utf-8"))
            if (
                data.get("hw_id") != self.hw_id
                or data.get("pin_hash") != self._pin_hash
                or data.get("pin_salt") != self._pin_salt.hex()
                or data.get("pin_kdf") != PIN_KDF
                or type(data.get("pin_iterations")) is not int
                or data["pin_iterations"] != PIN_ITERATIONS
                or data.get("activated") is not False
            ):
                return False
        except (OSError, ValueError, TypeError, AttributeError):
            logger.warning("Не удалось загрузить PIN для активации")
            return False

        data.update(
            activated=True,
            serial_key=serial_key.strip(),
            activated_at=datetime.now().isoformat(),
        )
        if not self._write_license(data):
            return False
        self._is_activated = True
        logger.info("Приложение активировано")
        return True

    def get_hardware_id_display(self) -> str:
        """Возвращает HWID в формате XXXX-XXXX-XXXX-XXXX."""
        return self.hw_id_formatted

    def get_hardware_id_full(self) -> str:
        """Возвращает полный HWID (64 символа)."""
        return self.hw_id

    def get_pin_status_info(self) -> dict:
        """Возвращает информацию о статусе PIN-кода."""
        blocked, minutes_left = self.is_blocked()
        attempts, _ = self.get_pin_status()

        return {
            "exists": self._pin_hash is not None,
            "activated": self._is_activated,
            "attempts": attempts,
            "blocked": blocked,
            "minutes_left": minutes_left if blocked else 0
        }
