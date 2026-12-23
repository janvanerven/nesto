from datetime import datetime, timezone
from typing import Annotated

from pydantic import PlainSerializer


def _utc_iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


# The database stores naive UTC for "when did this happen" columns (created_at,
# completed_at, ...). Serialise them with an explicit Z so clients cannot
# mistake them for local time. Not for event start/end times, which are
# deliberately naive wall-clock times.
UtcDatetime = Annotated[datetime, PlainSerializer(_utc_iso, return_type=str, when_used="json")]
