import json
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from dateutil.rrule import rrulestr
from icalendar import vRecur

from app.services.recurrence import (
    expand_event_occurrences,
    first_index_on_or_after,
    next_occurrence_after,
    occurrence_date,
    occurrence_dates_between,
    rrule_for,
)

CASES = json.loads((Path(__file__).parent / "recurrence_vectors.json").read_text())["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_shared_vectors(case):
    anchor = date.fromisoformat(case["anchor"])
    got = [occurrence_date(anchor, case["rule"], case["interval"], n).isoformat() for n in range(len(case["expect"]))]
    assert got == case["expect"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_feed_rrule_matches_engine(case):
    """A calendar app subscribed to the feed must show the dates Nesto shows."""
    anchor = date.fromisoformat(case["anchor"])
    rule = vRecur(rrule_for(anchor, case["rule"], case["interval"])).to_ical().decode()
    expanded = rrulestr(rule, dtstart=datetime.combine(anchor, datetime.min.time()))
    got = [d.date().isoformat() for d in expanded[: len(case["expect"])]]
    assert got == case["expect"]


def test_first_index_jumps_for_old_series():
    anchor = date(2015, 1, 1)
    n = first_index_on_or_after(anchor, "daily", 1, date(2026, 12, 21))
    assert occurrence_date(anchor, "daily", 1, n) == date(2026, 12, 21)
    assert first_index_on_or_after(anchor, "daily", 1, date(2010, 1, 1)) == 0


@pytest.mark.parametrize("rule,interval", [("daily", 1), ("daily", 3), ("weekly", 2), ("monthly", 1), ("monthly", 5), ("yearly", 1)])
def test_first_index_is_minimal(rule, interval):
    anchor = date(2024, 1, 31)
    for offset in range(0, 900, 7):
        target = date.fromordinal(anchor.toordinal() + offset)
        n = first_index_on_or_after(anchor, rule, interval, target)
        assert occurrence_date(anchor, rule, interval, n) >= target
        if n > 0:
            assert occurrence_date(anchor, rule, interval, n - 1) < target


def test_next_occurrence_is_strictly_after():
    anchor = date(2027, 1, 31)
    assert next_occurrence_after(anchor, "monthly", 1, date(2027, 1, 31)) == date(2027, 2, 28)
    assert next_occurrence_after(anchor, "monthly", 1, date(2027, 2, 28)) == date(2027, 3, 31)
    # skipping ahead when several occurrences were missed
    assert next_occurrence_after(date(2026, 12, 20), "daily", 1, date(2026, 12, 22)) == date(2026, 12, 23)


def test_dates_between_honours_until():
    got = occurrence_dates_between(date(2027, 1, 1), "weekly", 1, date(2027, 1, 1), date(2027, 3, 1), until=date(2027, 1, 20))
    assert got == [date(2027, 1, 1), date(2027, 1, 8), date(2027, 1, 15)]


def _event(start, end, rule=None, interval=1, until=None):
    return SimpleNamespace(
        start_time=datetime.fromisoformat(start), end_time=datetime.fromisoformat(end),
        recurrence_rule=rule, recurrence_interval=interval, recurrence_end=until,
    )


def test_expand_daily_event_started_years_ago():
    """Used to vanish after 1000 iterations (about 2.7 years)."""
    event = _event("2020-01-01T08:00:00", "2020-01-01T08:30:00", "daily")
    got = expand_event_occurrences([event], datetime(2026, 12, 21), datetime(2026, 12, 23, 23, 59, 59))
    assert [o[1] for o in got] == [datetime(2026, 12, 21, 8), datetime(2026, 12, 22, 8), datetime(2026, 12, 23, 8)]


def test_expand_monthly_keeps_time_and_duration():
    event = _event("2027-01-31T18:00:00", "2027-01-31T19:30:00", "monthly")
    got = expand_event_occurrences([event], datetime(2027, 2, 1), datetime(2027, 4, 30, 23, 59, 59))
    assert [(o[1], o[2]) for o in got] == [
        (datetime(2027, 2, 28, 18), datetime(2027, 2, 28, 19, 30)),
        (datetime(2027, 3, 31, 18), datetime(2027, 3, 31, 19, 30)),
        (datetime(2027, 4, 30, 18), datetime(2027, 4, 30, 19, 30)),
    ]


def test_expand_includes_occurrence_that_started_before_range():
    event = _event("2027-01-01T23:00:00", "2027-01-02T01:00:00", "weekly")
    got = expand_event_occurrences([event], datetime(2027, 1, 9, 0, 30), datetime(2027, 1, 9, 23, 59))
    assert [o[1] for o in got] == [datetime(2027, 1, 8, 23)]


def test_expand_non_recurring_and_until():
    once = _event("2027-01-05T10:00:00", "2027-01-05T11:00:00")
    bounded = _event("2027-01-01T10:00:00", "2027-01-01T11:00:00", "daily", until=date(2027, 1, 3))
    got = expand_event_occurrences([once, bounded], datetime(2027, 1, 1), datetime(2027, 1, 31))
    assert [o[1].day for o in got] == [1, 2, 3, 5]
