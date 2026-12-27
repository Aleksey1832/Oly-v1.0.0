"""Calendar selection model; no GUI, locale or third-party dependency."""
from datetime import date


class DatePicker:
    """Track a selected day separately from the visible month."""
    def __init__(self, selected=None):
        self.selected = date.today() if selected is None else selected
        self.year, self.month = self.selected.year, self.selected.month

    def can_navigate(self, months):
        index = (self.year - 1) * 12 + self.month - 1 + months
        return 0 <= index < 9999 * 12

    def navigate(self, months):
        if not self.can_navigate(months):
            return False
        index = (self.year - 1) * 12 + self.month - 1 + months
        year, month = divmod(index, 12)
        self.year, self.month = year + 1, month + 1
        return True

    def select(self, day):
        self.selected = day
        self.year, self.month = day.year, day.month

    def weeks(self):
        """Six Monday-first weeks, including neighbouring-month dates."""
        first = date(self.year, self.month, 1)
        start = first.toordinal() - first.weekday()
        limit = date.max.toordinal()
        return tuple(
            tuple(date.fromordinal(n) if 1 <= n <= limit else None
                  for n in range(start + row * 7, start + row * 7 + 7))
            for row in range(6)
        )

    def get_date(self):
        return self.selected.isoformat()
