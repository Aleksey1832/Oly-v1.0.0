import sqlite3
from config import DB_PATH, logger
from datetime import datetime, timedelta
from calendar import monthrange
from contextlib import contextmanager, closing


@contextmanager
def _connection():
    """Каждое соединение включает внешние ключи; транзакция и закрытие гарантированы."""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:
            yield conn


def init_db():
    """Инициализация и добавление недостающих колонок в одной транзакции."""
    try:
        with _connection() as conn:
            conn.execute("BEGIN")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_text TEXT NOT NULL, task_date TEXT NOT NULL,
                    importance INTEGER DEFAULT 0, status INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    repeat_type TEXT DEFAULT 'none', task_category TEXT DEFAULT 'none',
                    task_time TEXT DEFAULT 'none'
                )
            """)
            columns = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
            if not {"id", "task_text", "task_date", "importance", "status"} <= columns:
                raise sqlite3.DatabaseError("Несовместимая схема tasks")
            # Только фиксированные SQL-запросы, не пользовательские имена.
            for name, sql in (
                ("repeat_type", "ALTER TABLE tasks ADD COLUMN repeat_type TEXT DEFAULT 'none'"),
                ("task_category", "ALTER TABLE tasks ADD COLUMN task_category TEXT DEFAULT 'none'"),
                ("task_time", "ALTER TABLE tasks ADD COLUMN task_time TEXT DEFAULT 'none'"),
            ):
                if name not in columns:
                    conn.execute(sql)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS subtasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id INTEGER NOT NULL, subtask_text TEXT NOT NULL,
                    status INTEGER DEFAULT 0,
                    FOREIGN KEY (task_id) REFERENCES tasks (id) ON DELETE CASCADE
                )
            """)
            subcolumns = {row[1] for row in conn.execute("PRAGMA table_info(subtasks)")}
            if not {"id", "task_id", "subtask_text", "status"} <= subcolumns:
                raise sqlite3.DatabaseError("Несовместимая схема subtasks")
            links = conn.execute("PRAGMA foreign_key_list(subtasks)").fetchall()
            if not any(row[2:5] == ("tasks", "task_id", "id") and row[6] == "CASCADE" for row in links):
                raise sqlite3.DatabaseError("В схеме subtasks отсутствует каскадное удаление")
            # Удаляем только осиротевшие записи, оставленные прежним дефектом F01.
            removed = conn.execute(
                "DELETE FROM subtasks WHERE NOT EXISTS "
                "(SELECT 1 FROM tasks WHERE tasks.id = subtasks.task_id)"
            ).rowcount
        if removed:
            logger.warning("Удалено подзадач без родительской задачи: %s", removed)
        return True
    except sqlite3.Error:
        logger.exception("Ошибка при инициализации БД")
        return False


def add_task(text, date, importance=0, repeat_type='none', task_category='none', task_time='none'):
    """
    Добавляет новую задачу в базу данных с учетом цикличности, категории и времени.
    repeat_type: 'none', 'daily', 'weekly', 'monthly'
    task_category: 'none', 'work', 'home', 'rest'
    task_time: строка формата 'HH:MM' или 'none'
    """
    try:
        with _connection() as conn:
            cursor = conn.cursor()

            # Добавляет repeat_type, task_category, task_time в запрос INSERT
            cursor.execute(
                """INSERT INTO tasks (task_text, task_date, importance, repeat_type, task_category, task_time)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (text, date, importance, repeat_type, task_category, task_time)
            )
            if cursor.rowcount != 1:
                return False
            logger.info(
                f"Сохранена задача -> Текст: {text}, Дата: {date}, Время: {task_time}, "
                f"Важность: {importance}, Повтор: {repeat_type}, Категория: {task_category}"
            )
            return True
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка сохранения задачи: {e}")  # ✅
        return False


def get_tasks_by_date(date_string):
    """Возвращает список задач на указанную дату с учетом времени."""
    try:
        with _connection() as conn:
            cursor = conn.cursor()
            # Сортируем: сначала важные (1), потом обычные (0)
            cursor.execute("""
                           SELECT id, task_text, importance, status, repeat_type, task_category, task_time
                           FROM tasks
                           WHERE task_date = ?
                           ORDER BY CASE WHEN task_time = 'none' THEN 1 ELSE 0 END, task_time ASC, importance DESC
                           """, (date_string,))
            tasks = cursor.fetchall()
            return tasks
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка получения задач: {e}")  # ✅
        return []


def get_completed_tasks():
    """Вся история по дате задачи (от старых к новым), затем по ID."""
    try:
        with _connection() as conn:
            return conn.execute("""
                SELECT id, task_text, task_date
                FROM tasks
                WHERE status = 1
                ORDER BY task_date ASC, id ASC
                """).fetchall()
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка получения истории задач: {e}")
        return []


def delete_task(task_id):
    """Полное удаление задачи из базы по ID."""
    try:
        with _connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            if cursor.rowcount != 1:
                return False
            return True
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка удаления задачи: {e}")  # ✅
        return False

def update_task_status(task_id, new_status):
    """Изменяет статус задачи (0 - активно, 1 - выполнено)."""
    try:
        with _connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE tasks SET status = ? WHERE id = ?", (new_status, task_id))
            if cursor.rowcount != 1:
                return False
            return True
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка обновления статуса: {e}")  # ✅
        return False


def get_task_counts_for_month(year, month):
    """Возвращает детальную статистику по дням месяца."""
    try:
        with _connection() as conn:
            cursor = conn.cursor()

            date_pattern = f"{year}-{month:02d}-%"
            # Берем только невыполненные задачи
            cursor.execute("""
                           SELECT task_date, importance
                           FROM tasks
                           WHERE task_date LIKE ?
                             AND status = 0
                           """, (date_pattern,))

            rows = cursor.fetchall()

            counts = {}
            for date_str, importance in rows:
                day = int(date_str.split("-")[2])  # Берем именно число дня

                if day not in counts:
                    counts[day] = {"normal": 0, "urgent": 0}

                if importance == 1:
                    counts[day]["urgent"] += 1
                else:
                    counts[day]["normal"] += 1

            return counts
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка подсчета: {e}")  # ✅
        return {}


def get_upcoming_tasks(limit=10, category_filter="all"):
    """
    Возвращает список ближайших задач с возможностью фильтрации по категории.
    Сортировка: сначала самые близкие по дате, затем по важности.
    """
    try:
        with _connection() as conn:
            cursor = conn.cursor()

            if category_filter == "all":
                cursor.execute("""
                               SELECT task_text, task_date, importance, task_category, task_time
                               FROM tasks
                               WHERE status = 0
                               ORDER BY task_date ASC, task_time ASC
                               LIMIT ?
                               """, (limit,))
            elif category_filter == "important":
                # "Важно" — теперь независимый флаг, а не категория: показываем
                # ВАЖНЫЕ задачи ЛЮБОЙ категории (работа, дом, финансы и т.д.)
                cursor.execute("""
                               SELECT task_text, task_date, importance, task_category, task_time
                               FROM tasks
                               WHERE status = 0 AND importance = 1
                               ORDER BY task_date ASC, task_time ASC
                               LIMIT ?
                               """, (limit,))
            else:
                cursor.execute("""
                               SELECT task_text, task_date, importance, task_category, task_time
                               FROM tasks
                               WHERE status = 0 AND task_category = ?
                               ORDER BY task_date ASC, task_time ASC
                               LIMIT ?
                               """, (category_filter, limit))

            tasks = cursor.fetchall()
            return tasks
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка получения ближайших задач: {e}")  # ✅
        return []

def add_subtask(task_id, text):
    """
    Добавляет новую подзадачу (шаг), привязанную к главной задаче.
    task_id: ID главной задачи из таблицы tasks
    text: текст подзадачи
    """
    try:
        with _connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO subtasks (task_id, subtask_text, status) VALUES (?, ?, 0)",
                (task_id, text)
            )
            if cursor.rowcount != 1:
                return False
            logger.info(f"Подзадача успешно добавлена к задаче ID {task_id}")  # ✅
            return True
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка при добавлении подзадачи: {e}")  # ✅
        return False


def get_subtasks_by_task_id(task_id):
    """
    Возвращает все подзадачи для конкретной главной задачи.
    Сортировка: сначала невыполненные, потом выполненные.
    """
    try:
        with _connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, subtask_text, status FROM subtasks WHERE task_id = ? ORDER BY status ASC",
                (task_id,)
            )
            subtasks = cursor.fetchall()
            return subtasks
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка получения подзадач: {e}")  # ✅
        return []


def update_subtask_status(subtask_id, new_status):
    """
    Изменяет статус подзадачи;
    new_status: 0 - активна, 1 - выполнена
    """
    try:
        with _connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE subtasks SET status = ? WHERE id = ?",
                (new_status, subtask_id)
            )
            if cursor.rowcount != 1:
                return False
            logger.info(f"Статус подзадачи ID {subtask_id} изменен на {new_status}")  # ✅
            return True
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка обновления статуса подзадачи: {e}")  # ✅
        return False


def update_subtask_text(subtask_id, new_text):
    """
    Обновляет текст подзадачи по её ID.
    subtask_id: ID подзадачи из таблицы subtasks
    new_text: новый текст подзадачи
    """
    try:
        with _connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE subtasks SET subtask_text = ? WHERE id = ?",
                (new_text, subtask_id)
            )
            if cursor.rowcount != 1:
                return False
            logger.info(f"Текст подзадачи ID {subtask_id} обновлён")  # ✅
            return True
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка обновления текста подзадачи: {e}")  # ✅
        return False


def delete_subtask(subtask_id):
    """
    Полностью удаляет подзадачу из базы по её ID.
    subtask_id: ID подзадачи из таблицы subtasks
    """
    try:
        with _connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM subtasks WHERE id = ?", (subtask_id,))
            if cursor.rowcount != 1:
                return False
            logger.info(f"Подзадача ID {subtask_id} удалена")  # ✅
            return True
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка удаления подзадачи: {e}")  # ✅
        return False

def search_tasks(search_query):
    """Ищет активные задачи по ключевому слову в тексте, без учёта регистра (включая кириллицу)."""
    try:
        with _connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT task_text, task_date, importance
                FROM tasks
                WHERE status = 0
                ORDER BY task_date ASC
            """)
            all_active_tasks = cursor.fetchall()

            # Фильтрует в Python — str.lower() здесь корректно работает и с кириллицей
            query_lower = search_query.lower()
            results = [row for row in all_active_tasks if query_lower in row[0].lower()]
            return results
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка при поиске задач: {e}")  # ✅
        return []


def get_due_alarms(start, end):
    """Интервал минут включительно; None означает ошибку БД, а не пустой список."""
    try:
        with _connection() as conn:
            return conn.execute("""
                SELECT id, task_text, importance, task_category, task_date, task_time
                FROM tasks
                WHERE status = 0 AND task_time != 'none'
                  AND task_date BETWEEN ? AND ?
                  AND task_date || ' ' || task_time BETWEEN ? AND ?
                ORDER BY task_date, task_time, id
            """, (start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"),
                  start.strftime("%Y-%m-%d %H:%M"), end.strftime("%Y-%m-%d %H:%M"))).fetchall()
    except sqlite3.Error:
        logger.exception("Ошибка при проверке будильника")
        return None


def check_alarm_tasks():
    """Совместимость: задачи в текущую минуту."""
    now = datetime.now()
    rows = get_due_alarms(now, now)
    return [row[:4] for row in rows] if rows is not None else []


def update_task_text(task_id, new_text):
    """Обновляет текст задачи по её ID."""
    try:
        with _connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE tasks SET task_text = ? WHERE id = ?", (new_text, task_id))
            if cursor.rowcount != 1:
                return False
            return True
    except (sqlite3.Error, ValueError, TypeError) as e:
        logger.error(f"Ошибка обновления текста задачи: {e}")  # ✅
        return False


def update_task_date(task_id, new_date):
    """Перенос существующей задачи."""
    try:
        datetime.strptime(new_date, "%Y-%m-%d")
        with _connection() as conn:
            return conn.execute("UPDATE tasks SET task_date = ? WHERE id = ?",
                                (new_date, task_id)).rowcount == 1
    except (sqlite3.Error, ValueError, TypeError):
        logger.exception("Ошибка переноса задачи")
        return False


def complete_task(task_id):
    """Завершение и создание следующего повтора — одна транзакция."""
    try:
        with _connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("""
                SELECT task_text, task_date, importance, repeat_type, task_category, task_time
                FROM tasks WHERE id = ? AND status = 0
            """, (task_id,)).fetchone()
            if row is None:
                return False
            text, date, importance, repeat, category, time = row
            if repeat != "none":
                current = datetime.strptime(date, "%Y-%m-%d")
                if repeat == "daily":
                    following = current + timedelta(days=1)
                elif repeat == "weekly":
                    following = current + timedelta(days=7)
                elif repeat == "monthly":
                    year, month = current.year + (current.month == 12), current.month % 12 + 1
                    following = current.replace(year=year, month=month,
                                                day=min(current.day, monthrange(year, month)[1]))
                else:
                    raise ValueError("Неизвестный тип повтора")
                inserted = conn.execute("""
                    INSERT INTO tasks (task_text, task_date, importance, repeat_type, task_category, task_time)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (text, following.strftime("%Y-%m-%d"), importance, repeat, category, time))
                if inserted.rowcount != 1:
                    raise sqlite3.DatabaseError("Повтор не создан")
            if conn.execute("UPDATE tasks SET status = 1 WHERE id = ? AND status = 0",
                            (task_id,)).rowcount != 1:
                raise sqlite3.DatabaseError("Задача не завершена")
        return True
    except (sqlite3.Error, ValueError, TypeError, OverflowError):
        logger.exception("Не удалось завершить задачу")
        return False
