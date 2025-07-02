"""Calendar helpers."""

import calendar
from datetime import date, timedelta


def month_start(d: date) -> date:
    return d.replace(day=1)


def month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def add_months(d: date, months: int) -> date:
    index = d.year * 12 + (d.month - 1) + months
    year, month = divmod(index, 12)
    day = min(d.day, calendar.monthrange(year, month + 1)[1])
    return date(year, month + 1, day)


def previous_month(d: date) -> date:
    return add_months(month_start(d), -1)


def month_range(d: date) -> tuple[date, date]:
    return month_start(d), month_end(d)


def days_between(a: date, b: date) -> int:
    return abs((b - a).days)


def last_n_days(today: date, n: int) -> tuple[date, date]:
    return today - timedelta(days=n - 1), today
