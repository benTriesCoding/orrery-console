"""Region-local periods as UTC instants (requirements 7.1 date ranges, D-018).

The API receives periods in the region's own calendar ("today", "this week", or
date_from/date_to as YYYY-MM-DD) and turns them into a half-open UTC range
[start, end) before calling the provider, so providers never do timezone maths.

- today: local midnight to the next local midnight;
- week:  the current week, starting on the region's first_day_of_week (0 = Monday);
- month: the first of this month to the first of next month;
- date_from..date_to: both days included.
"""

from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

MAX_RANGE_DAYS = 366


class PeriodName(StrEnum):
    TODAY = "today"
    WEEK = "week"
    MONTH = "month"


def local_midnight(day: date, timezone: str) -> datetime:
    """The UTC instant of 00:00 on `day` in `timezone`."""
    return datetime.combine(day, time(0), tzinfo=ZoneInfo(timezone)).astimezone(UTC)


def named_period(
    name: PeriodName, now: datetime, timezone: str, first_day_of_week: int
) -> tuple[datetime, datetime]:
    """[start, end) of today / this week / this month in the region, as UTC."""
    today = now.astimezone(ZoneInfo(timezone)).date()
    if name == PeriodName.TODAY:
        first, last = today, today + timedelta(days=1)
    elif name == PeriodName.WEEK:
        first = today - timedelta(days=(today.weekday() - first_day_of_week) % 7)
        last = first + timedelta(days=7)
    else:
        first = today.replace(day=1)
        last = (first + timedelta(days=32)).replace(day=1)
    return local_midnight(first, timezone), local_midnight(last, timezone)


def date_range(date_from: date, date_to: date, timezone: str) -> tuple[datetime, datetime]:
    """[start, end) covering date_from to date_to, both days included, as UTC."""
    if date_to < date_from:
        raise ValueError("date_to is before date_from")
    if (date_to - date_from).days >= MAX_RANGE_DAYS:
        raise ValueError(f"a date range covers at most {MAX_RANGE_DAYS} days")
    return local_midnight(date_from, timezone), local_midnight(
        date_to + timedelta(days=1), timezone
    )
