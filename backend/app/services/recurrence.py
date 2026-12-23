"""The one recurrence engine for reminders, events, digests and the calendar feed.

A series is defined by its anchor (the first occurrence) plus a rule and an
interval. Occurrence ``n`` is always computed from the anchor, never from the
previous occurrence, so a short month cannot shift the rest of the series:

    monthly from 31 Jan  ->  31 Jan, 28 Feb, 31 Mar, 30 Apr, ...
    yearly  from 29 Feb  ->  29 Feb, 28 Feb, 28 Feb, 28 Feb, 29 Feb, ...

"Monthly" means the same day of the month, clamped to the month's last day.
frontend/src/utils/recurrence.ts implements the same rules and both are checked
against tests/recurrence_vectors.json.
"""

import calendar
from datetime import date, datetime, time, timedelta

RULES = ("daily", "weekly", "monthly", "yearly")

# Safety net only: expansion is bounded by the requested range.
_MAX_OCCURRENCES_PER_SERIES = 5000


def _add_months(anchor: date, months: int) -> date:
    index = anchor.year * 12 + (anchor.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(anchor.day, last_day))


def occurrence_date(anchor: date, rule: str, interval: int, n: int) -> date:
    """Date of the n-th occurrence (n=0 is the anchor itself)."""
    interval = max(1, interval or 1)
    if rule == "daily":
        return anchor + timedelta(days=n * interval)
    if rule == "weekly":
        return anchor + timedelta(weeks=n * interval)
    if rule == "monthly":
        return _add_months(anchor, n * interval)
    if rule == "yearly":
        return _add_months(anchor, n * interval * 12)
    raise ValueError(f"Unknown recurrence rule: {rule}")


def first_index_on_or_after(anchor: date, rule: str, interval: int, target: date) -> int:
    """Smallest n >= 0 whose occurrence falls on or after ``target``.

    Jumps close arithmetically, so a series that started years ago costs the
    same as one that started yesterday.
    """
    interval = max(1, interval or 1)
    if target <= anchor:
        return 0
    days = (target - anchor).days
    if rule == "daily":
        n = days // interval
    elif rule == "weekly":
        n = days // (7 * interval)
    elif rule == "monthly":
        n = ((target.year - anchor.year) * 12 + target.month - anchor.month) // interval
    elif rule == "yearly":
        n = (target.year - anchor.year) // interval
    else:
        raise ValueError(f"Unknown recurrence rule: {rule}")
    n = max(0, n - 1)
    while occurrence_date(anchor, rule, interval, n) < target:
        n += 1
    return n


def next_occurrence_after(anchor: date, rule: str, interval: int, after: date) -> date:
    """First occurrence strictly after ``after``."""
    n = first_index_on_or_after(anchor, rule, interval, after + timedelta(days=1))
    return occurrence_date(anchor, rule, interval, n)


def occurrence_dates_between(
    anchor: date,
    rule: str,
    interval: int,
    range_start: date,
    range_end: date,
    until: date | None = None,
) -> list[date]:
    """All occurrence dates within [range_start, range_end], honouring ``until``."""
    last = min(range_end, until) if until else range_end
    dates: list[date] = []
    n = first_index_on_or_after(anchor, rule, interval, range_start)
    while len(dates) < _MAX_OCCURRENCES_PER_SERIES:
        d = occurrence_date(anchor, rule, interval, n)
        if d > last:
            break
        dates.append(d)
        n += 1
    return dates


def expand_event_occurrences(events, range_start: datetime, range_end: datetime):
    """Expand events into (event, start, end) tuples overlapping the range.

    Event times are naive wall-clock times; every occurrence keeps the anchor's
    time of day.
    """
    occurrences = []

    for event in events:
        start: datetime = event.start_time
        end: datetime = event.end_time
        duration = end - start

        if not event.recurrence_rule or event.recurrence_rule not in RULES:
            if end >= range_start and start <= range_end:
                occurrences.append((event, start, end))
            continue

        until = event.recurrence_end
        if isinstance(until, datetime):
            until = until.date()
        excluded = event.excluded() if hasattr(event, "excluded") else set()
        # An occurrence that started before the range can still overlap it
        first_day = (range_start - duration).date()
        for day in occurrence_dates_between(
            start.date(), event.recurrence_rule, event.recurrence_interval or 1,
            first_day, range_end.date(), until,
        ):
            if day in excluded:
                continue
            occ_start = datetime.combine(day, start.time())
            occ_end = occ_start + duration
            if occ_end >= range_start and occ_start <= range_end:
                occurrences.append((event, occ_start, occ_end))

    occurrences.sort(key=lambda x: x[1])
    return occurrences


def rrule_for(anchor: date, rule: str, interval: int, until: date | None = None, all_day: bool = False) -> dict:
    """iCalendar RRULE that produces exactly the dates this engine does.

    Plain FREQ=MONTHLY skips months that lack the day (no 31 Feb) and plain
    FREQ=YEARLY skips non-leap years for 29 Feb. Listing the candidate days and
    taking the last one (BYSETPOS=-1) gives "clamp to the month's last day".
    """
    rrule: dict = {"freq": rule.upper()}
    if interval and interval > 1:
        rrule["interval"] = interval
    if rule == "monthly" and anchor.day > 28:
        rrule["bymonthday"] = list(range(28, anchor.day + 1))
        rrule["bysetpos"] = -1
    elif rule == "yearly" and anchor.month == 2 and anchor.day == 29:
        rrule["bymonth"] = 2
        rrule["bymonthday"] = [28, 29]
        rrule["bysetpos"] = -1
    if until:
        # UNTIL must have the same value type as DTSTART (RFC 5545 3.3.10)
        rrule["until"] = until if all_day else datetime.combine(until, time(23, 59, 59))
    return rrule
