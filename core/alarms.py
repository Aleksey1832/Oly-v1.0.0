"""Оповещения в рамках текущего сеанса приложения."""
from datetime import timedelta
from config import logger
from core.database import get_due_alarms


class AlarmPoller:
    def __init__(self):
        self._last_minute = None
        self._last_scan = None
        self._pending_start = None
        self._delivered = set()

    def poll(self, now, notify):
        minute = now.replace(second=0, microsecond=0)
        # Проверяем текущую минуту повторно с интервалом 10 с: задача может
        # быть добавлена после первого запроса. При смене минуты — сразу.
        if (self._last_minute == minute and self._last_scan is not None
                and timedelta(0) <= now - self._last_scan < timedelta(seconds=10)):
            return
        start = minute
        if self._last_minute is not None and self._last_minute < minute:
            # Включаем последнюю проверенную минуту, чтобы не потерять
            # добавление задачи в её последние секунды.
            start = self._last_minute
        if self._pending_start is not None:
            start = min(start, self._pending_start)
        self._pending_start = start
        rows = get_due_alarms(start, minute)
        if rows is None:
            return  # Ошибка чтения: повторим на следующем тике.
        for task_id, text, importance, category, date, time in rows:
            key = (task_id, date, time)
            if key not in self._delivered:
                try:
                    notify(text, importance, category)
                except Exception:
                    logger.exception("Не удалось показать напоминание")
                    return  # Не считаем его доставленным.
                self._delivered.add(key)
        self._last_minute = minute
        self._last_scan = now
        self._pending_start = None
