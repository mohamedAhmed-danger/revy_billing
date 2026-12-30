from calendar import monthrange
from datetime import date


def renewal(due_on: date, anchor_day: int) -> date:
    """Clamp the scheduled date without moving the contractual anchor."""
    year = due_on.year + (due_on.month == 12)
    month = due_on.month % 12 + 1
    return date(year, month, min(anchor_day, monthrange(year, month)[1]))
