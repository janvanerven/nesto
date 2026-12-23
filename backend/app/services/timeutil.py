"""Household-local time.

Event start/end times and task due dates are stored as wall-clock values in the
household's time zone, so "now", "today" and "in an hour" have to be worked out
in that zone rather than in the server's (UTC in the container).
"""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc


def is_valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return False
    return True


def get_zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return ZoneInfo("UTC")


def utc_now() -> datetime:
    return datetime.now(UTC)


def local_now(tz_name: str | None, now: datetime | None = None) -> datetime:
    """Current wall-clock time in the given zone, as a naive datetime."""
    return (now or utc_now()).astimezone(get_zone(tz_name)).replace(tzinfo=None)


def local_today(tz_name: str | None, now: datetime | None = None) -> date:
    return local_now(tz_name, now).date()
