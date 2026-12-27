from ui.styles import (
    COLOR_RED,
    DOT_IMPORTANT, DOT_NORMAL,
    CATEGORY_WORK, CATEGORY_HOME, CATEGORY_HEALTH, CATEGORY_REST,
    CATEGORY_SPORT, CATEGORY_STUDY, CATEGORY_SHOP, CATEGORY_FINANCE,
    CATEGORY_CALLS, CATEGORY_MEETINGS, CATEGORY_OTHER
)


"""
Единый источник правды для отображения категорий задач.
Цвета для каждой категории и индикаторов важности вынесены в ui.styles,
чтобы централизованно управлять цветовой схемой приложения.
"""

# ВАЖНО: используется и как отдельная категория (для обратной совместимости
# со старыми задачами, у которых category == "important"), и как то, во что
# подменяется отображение любой другой категории при importance == 1.
CATEGORY_DISPLAY = {
    "important": (" ВАЖНО", COLOR_RED, "important"),   # используем COLOR_RED
    "work":      (" РАБОТА", CATEGORY_WORK, "work"),
    "home":      (" ДОМ", CATEGORY_HOME, "home"),
    "health":    (" ЗДОРОВЬЕ", CATEGORY_HEALTH, "health"),
    "rest":      (" ОТДЫХ", CATEGORY_REST, "rest"),
    "sport":     (" СПОРТ", CATEGORY_SPORT, "sport"),
    "study":     (" УЧЕБА", CATEGORY_STUDY, "study"),
    "shop":      (" ПОКУПКИ", CATEGORY_SHOP, "shop"),
    "finance":   (" ФИНАНСЫ", CATEGORY_FINANCE, "finance"),
    "calls":     (" ЗВОНКИ", CATEGORY_CALLS, "calls"),
    "meetings":  (" ВСТРЕЧИ", CATEGORY_MEETINGS, "meetings"),
    "other":     (" ДРУГОЕ", CATEGORY_OTHER, "other"),
}

DEFAULT_CATEGORY = "other"

# Категории, которые main_window.py и task_window.py считают "пустыми"/неизвестными
# и сводят к DEFAULT_CATEGORY (в main_window.py дополнительно встречался "plan")
FALLBACK_VALUES = {None, "", "plan"}

# Цвет и размер индикатора важности (показывается у КАЖДОЙ задачи —
# красный для важных, зелёный для обычных; см. обсуждение в чате)
IMPORTANT_DOT_COLOR = DOT_IMPORTANT
NORMAL_DOT_COLOR = DOT_NORMAL
IMPORTANT_DOT_SIZE = 12


def get_category_display(task_category):
    """
    Возвращает (tag_text, tag_bg, icon_key) для отображения категории задачи.

    Важность (importance) сюда больше НЕ подмешивается — категория и важность
    теперь независимы: задача "Работа" остаётся синей "РАБОТОЙ" вне зависимости
    от того, важная она или нет. Для отображения важности используйте отдельный
    индикатор (см. IMPORTANT_DOT_COLOR) на основе поля importance.

    Категория "important" оставлена в словаре для обратной совместимости —
    старые задачи, сохранённые до введения отдельного флага важности, по-прежнему
    отобразятся красным тегом "ВАЖНО", даже если сам тег больше не выбираем в UI.
    """
    if task_category in FALLBACK_VALUES or task_category not in CATEGORY_DISPLAY:
        task_category = DEFAULT_CATEGORY

    return CATEGORY_DISPLAY[task_category]