"""
Модуль для получения уникального идентификатора компьютера.
Собирает несколько характеристик: MachineGuid, CPU, диск.
Поддерживает Windows, macOS, Linux.
"""
import subprocess
import hashlib
import platform
import uuid
import os
from pathlib import Path
from typing import Optional
from config import logger


def _powershell_command(expression: str):
    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    executable = system_root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return [str(executable), "-NoProfile", "-NonInteractive", "-Command", expression]


def _run_readonly_command(arguments):
    return subprocess.check_output(
        arguments, shell=False, text=True, timeout=5, stderr=subprocess.DEVNULL
    )


class HardwareCollector:
    """Сборщик аппаратных характеристик."""

    @staticmethod
    def get_windows_guid() -> Optional[str]:
        """Windows: MachineGuid из реестра."""
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                 r"SOFTWARE\Microsoft\Cryptography")
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
            winreg.CloseKey(key)
            return value
        except Exception as e:
            logger.debug(f"Не удалось получить MachineGuid: {e}")  # ✅
            return None

    @staticmethod
    def get_mac_serial() -> Optional[str]:
        """macOS: Серийный номер через system_profiler."""
        try:
            output = _run_readonly_command(["/usr/sbin/system_profiler", "SPHardwareDataType"])
            for line in output.split('\n'):
                if "Serial Number" in line:
                    serial = line.split(':')[-1].strip()
                    if serial:
                        return serial
        except Exception as e:
            logger.debug(f"Не удалось получить серийный номер macOS: {e}")  # ✅
        return None

    @staticmethod
    def get_linux_machine_id() -> Optional[str]:
        """Linux: machine-id из /etc/machine-id."""
        try:
            with open("/etc/machine-id", "r") as f:
                return f.read().strip()
        except Exception as e:
            logger.debug(f"Не удалось получить machine-id: {e}")  # ✅
        return None

    @staticmethod
    def get_cpu_id() -> Optional[str]:
        """Получает ID процессора (кросс-платформенно)."""
        system = platform.system()
        try:
            if system == "Windows":
                # Замена wmic на PowerShell
                output = _run_readonly_command(_powershell_command("(Get-WmiObject Win32_Processor).ProcessorId"))
                cpu_id = output.strip()
                if cpu_id:
                    return cpu_id
            elif system == "Darwin":
                cpu_name = _run_readonly_command(["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"]).strip()
                if cpu_name:
                    return hashlib.sha256(cpu_name.encode()).hexdigest()[:16]
            elif system == "Linux":
                with open("/proc/cpuinfo", "r") as f:
                    for line in f:
                        if line.startswith("processor"):
                            return hashlib.sha256(line.encode()).hexdigest()[:16]
        except Exception as e:
            logger.debug(f"Не удалось получить CPU ID: {e}")  # ✅
        return None

    @staticmethod
    def get_disk_serial() -> Optional[str]:
        """Получает серийный номер диска (кросс-платформенно)."""
        system = platform.system()
        try:
            if system == "Windows":
                # Замена wmic на PowerShell
                output = _run_readonly_command(_powershell_command("(Get-WmiObject Win32_DiskDrive).SerialNumber"))
                lines = output.strip().split('\n')
                for line in lines:
                    serial = line.strip()
                    if serial:
                        return serial
            elif system == "Darwin":
                output = _run_readonly_command(["/usr/sbin/diskutil", "info", "/"])
                for line in output.split('\n'):
                    if "Volume UUID" in line:
                        uuid_val = line.split(':')[-1].strip()
                        if uuid_val:
                            return uuid_val
            elif system == "Linux":
                executable = "/usr/bin/lsblk" if Path("/usr/bin/lsblk").is_file() else "/bin/lsblk"
                output = _run_readonly_command([executable, "-o", "UUID", "-n", "/dev/sda"]).strip()
                if output:
                    return output
        except Exception as e:
            logger.debug(f"Не удалось получить серийный номер диска: {e}")  # ✅
        return None

    @staticmethod
    def get_hostname() -> str:
        """Получает имя компьютера."""
        try:
            import socket
            return socket.gethostname()
        except Exception as e:
            logger.debug(f"Не удалось получить имя компьютера: {e}")  # ✅
            return "unknown"

    @classmethod
    def collect_all(cls) -> dict:
        """
        Собирает все возможные идентификаторы.
        Возвращает словарь с данными.
        """
        system = platform.system()
        result = {
            "system": system,
            "hostname": cls.get_hostname(),
            "cpu_id": cls.get_cpu_id(),
            "disk_serial": cls.get_disk_serial(),
        }

        # Платформозависимые идентификаторы
        if system == "Windows":
            result["machine_guid"] = cls.get_windows_guid()
        elif system == "Darwin":
            result["mac_serial"] = cls.get_mac_serial()
        elif system == "Linux":
            result["machine_id"] = cls.get_linux_machine_id()

        return result


def get_hardware_id() -> str:
    """
    Возвращает уникальный ID для привязки лицензии.
    Комбинирует все доступные идентификаторы и хэширует их.
    """
    data = HardwareCollector.collect_all()

    # Собираем строку из всех доступных идентификаторов
    parts = []
    for key, value in data.items():
        if value:
            parts.append(f"{key}:{value}")

    # Если ничего не собрали — используем UUID4 как запасной вариант
    if not parts:
        parts.append(f"fallback:{str(uuid.uuid4())}")

    # Собираем финальную строку
    combined = "|".join(parts)

    # Хэшируем для получения стабильного ID
    hash_obj = hashlib.sha256(combined.encode())
    return hash_obj.hexdigest()


def get_hardware_id_formatted() -> str:
    """
    Возвращает HWID в читаемом формате: XXXX-XXXX-XXXX-XXXX
    """
    hw_id = get_hardware_id()
    return f"{hw_id[:4]}-{hw_id[4:8]}-{hw_id[8:12]}-{hw_id[12:16]}"


def get_hardware_id_full() -> str:
    """Возвращает полный HWID (64 символа)."""
    return get_hardware_id()


def get_hardware_info() -> dict:
    """Возвращает информацию об оборудовании для отладки."""
    return HardwareCollector.collect_all()
