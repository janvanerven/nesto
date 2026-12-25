"""Reminders and digests run in the household's time zone and never double-send."""

import uuid
from datetime import date, datetime, timezone

import pytest

from app.config import settings
from app.models.contact import Person
from app.models.event import Event
from app.models.household import Household
from app.models.task import Task
from app.models.user import User
from app.services import digest_service, mailer, reminder_service
from tests.conftest import HOUSEHOLD_ID, USER_ID


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


@pytest.fixture
def outbox(monkeypatch):
    """Capture emails and pushes instead of sending them."""
    sent = {"email": [], "push": []}

    async def fake_email(to, subject, text, html=None):
        sent["email"].append({"to": to, "subject": subject, "text": text, "html": html})

    async def fake_push(db, user_id, title, body, url, priority="normal", **what_it_is):
        sent["push"].append({"user_id": user_id, "title": title, "url": url})
        return 1

    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(mailer, "send_email", fake_email)
    monkeypatch.setattr(reminder_service, "send_push_to_user", fake_push)
    return sent


async def _set_zone(db, zone):
    household = await db.get(Household, HOUSEHOLD_ID)
    household.timezone = zone
    await db.commit()


def _event(start, end, **extra):
    return Event(
        id=str(uuid.uuid4()), household_id=HOUSEHOLD_ID, created_by=USER_ID, title="Dinner",
        start_time=datetime.fromisoformat(start), end_time=datetime.fromisoformat(end), **extra,
    )


def _task(due, **extra):
    return Task(
        id=str(uuid.uuid4()), household_id=HOUSEHOLD_ID, created_by=USER_ID, title="Bins",
        due_date=date.fromisoformat(due), **extra,
    )


# --- event reminders ------------------------------------------------------

async def test_event_reminder_uses_household_wall_clock(db_session, outbox):
    """A 10:00 Amsterdam event in summer is 08:00 UTC; remind at ~09:00 local = 07:00 UTC."""
    await _set_zone(db_session, "Europe/Amsterdam")
    db_session.add(_event("2027-07-05T10:00:00", "2027-07-05T11:00:00"))
    await db_session.commit()

    assert await reminder_service.run_event_reminders(db_session, utc(2027, 7, 5, 9, 0)) == 0  # old (wrong) time
    assert await reminder_service.run_event_reminders(db_session, utc(2027, 7, 5, 6, 0)) == 0  # two hours ahead
    assert await reminder_service.run_event_reminders(db_session, utc(2027, 7, 5, 7, 0)) == 1
    assert outbox["email"][0]["subject"] == "Starting soon: Dinner"
    assert "starts at 10:00" in outbox["email"][0]["text"]
    assert outbox["push"][0]["url"] == "/calendar"


async def test_event_reminder_is_sent_once(db_session, outbox):
    await _set_zone(db_session, "Europe/Amsterdam")
    db_session.add(_event("2027-07-05T10:00:00", "2027-07-05T11:00:00"))
    await db_session.commit()
    await reminder_service.run_event_reminders(db_session, utc(2027, 7, 5, 7, 0))
    await reminder_service.run_event_reminders(db_session, utc(2027, 7, 5, 7, 14))
    assert len(outbox["email"]) == 1


async def test_recurring_event_gets_a_reminder_for_every_occurrence(db_session, outbox):
    await _set_zone(db_session, "Europe/Amsterdam")
    db_session.add(_event("2027-01-04T18:00:00", "2027-01-04T19:00:00", recurrence_rule="weekly"))
    await db_session.commit()

    # Three weeks later (winter: 18:00 local = 17:00 UTC), and again the week after
    assert await reminder_service.run_event_reminders(db_session, utc(2027, 1, 25, 16, 0)) == 1
    assert await reminder_service.run_event_reminders(db_session, utc(2027, 2, 1, 16, 0)) == 1
    # A day the series does not fall on
    assert await reminder_service.run_event_reminders(db_session, utc(2027, 1, 26, 16, 0)) == 0


async def test_all_day_events_get_no_hour_before_reminder(db_session, outbox):
    await _set_zone(db_session, "Europe/Amsterdam")
    db_session.add(_event("2027-07-05T00:00:00", "2027-07-05T23:59:59", all_day=True))
    await db_session.commit()
    assert await reminder_service.run_event_reminders(db_session, utc(2027, 7, 4, 21, 0)) == 0
    assert outbox["push"] == []


# --- task reminders -------------------------------------------------------

async def test_task_reminder_waits_for_local_morning(db_session, outbox):
    await _set_zone(db_session, "Europe/Amsterdam")
    db_session.add(_task("2027-07-05"))
    await db_session.commit()

    # 00:15 UTC is 02:15 in Amsterdam: too early
    assert await reminder_service.run_task_reminders(db_session, utc(2027, 7, 5, 0, 15)) == 0
    # 05:00 UTC is 07:00 in Amsterdam
    assert await reminder_service.run_task_reminders(db_session, utc(2027, 7, 5, 5, 0)) == 1
    assert await reminder_service.run_task_reminders(db_session, utc(2027, 7, 5, 5, 15)) == 0
    assert outbox["email"][0]["subject"] == "Reminder: Bins"


async def test_task_reminder_uses_local_date_west_of_utc(db_session, outbox):
    """At 03:00 UTC on the 5th it is still the 4th in Los Angeles."""
    await _set_zone(db_session, "America/Los_Angeles")
    db_session.add(_task("2027-07-05"))
    await db_session.commit()
    assert await reminder_service.run_task_reminders(db_session, utc(2027, 7, 5, 3, 0)) == 0
    assert await reminder_service.run_task_reminders(db_session, utc(2027, 7, 5, 15, 0)) == 1


async def test_task_reminder_respects_user_preference(db_session, outbox):
    user = await db_session.get(User, USER_ID)
    user.reminders_tasks = False
    db_session.add(_task("2027-07-05"))
    await db_session.commit()
    assert await reminder_service.run_task_reminders(db_session, utc(2027, 7, 5, 12, 0)) == 0
    assert outbox == {"email": [], "push": []}


# --- digests --------------------------------------------------------------

async def _opt_in(db, daily=True, weekly=False):
    user = await db.get(User, USER_ID)
    user.email_digest_daily = daily
    user.email_digest_weekly = weekly
    await db.commit()


async def test_daily_digest_sent_once_at_local_hour_and_survives_restart(db_session, outbox, monkeypatch):
    monkeypatch.setattr(settings, "digest_daily_hour", 7)
    await _set_zone(db_session, "Europe/Amsterdam")
    await _opt_in(db_session)
    db_session.add(_task("2027-07-05"))
    await db_session.commit()

    assert await digest_service.run_due_digests(db_session, utc(2027, 7, 5, 4, 30)) == 0  # 06:30 local
    assert await digest_service.run_due_digests(db_session, utc(2027, 7, 5, 5, 1)) == 1   # 07:01 local
    # Nothing in memory says "sent": a later run (think: after a restart) still does not repeat it
    assert await digest_service.run_due_digests(db_session, utc(2027, 7, 5, 5, 30)) == 0
    assert await digest_service.run_due_digests(db_session, utc(2027, 7, 5, 18, 0)) == 0
    assert len(outbox["email"]) == 1
    assert "Monday, Jul 05" in outbox["email"][0]["subject"]


async def test_daily_digest_catches_up_after_downtime(db_session, outbox, monkeypatch):
    monkeypatch.setattr(settings, "digest_daily_hour", 7)
    await _set_zone(db_session, "Europe/Amsterdam")
    await _opt_in(db_session)
    db_session.add(_task("2027-07-05"))
    await db_session.commit()
    # App was down during the 07:00 hour; first run is at 09:40 local
    assert await digest_service.run_due_digests(db_session, utc(2027, 7, 5, 7, 40)) == 1


async def test_empty_daily_digest_is_not_sent(db_session, outbox):
    await _opt_in(db_session)
    assert await digest_service.run_due_digests(db_session, utc(2027, 7, 5, 12, 0)) == 0
    assert outbox["email"] == []


async def test_digest_content(db_session, outbox, monkeypatch):
    monkeypatch.setattr(settings, "digest_daily_hour", 7)
    await _opt_in(db_session)
    db_session.add_all([
        _event("2027-02-28T00:00:00", "2027-02-28T23:59:59", all_day=True),
        _event("2027-01-31T18:00:00", "2027-01-31T19:00:00", recurrence_rule="monthly"),
        _task("2027-02-28"),
        Task(id="t-late", household_id=HOUSEHOLD_ID, created_by=USER_ID, title="Tax <return>", due_date=date(2027, 2, 20)),
        Person(id="p1", household_id=HOUSEHOLD_ID, name="Leap Lucy", birth_month=2, birth_day=29, birth_year=2000, created_by=USER_ID),
    ])
    await db_session.commit()

    assert await digest_service.run_due_digests(db_session, utc(2027, 2, 28, 9, 0)) == 1
    html = outbox["email"][0]["html"]
    assert "All day" in html and "00:00 – 23:59" not in html
    assert "18:00 – 19:00" in html                      # monthly event from the 31st lands on 28 Feb
    assert "Overdue" in html and "Tax &lt;return&gt;" in html
    assert "Leap Lucy turns 27" in html                 # 29 Feb birthday celebrated on 28 Feb


async def test_weekly_digest_only_on_sunday(db_session, outbox, monkeypatch):
    monkeypatch.setattr(settings, "digest_weekly_hour", 18)
    await _opt_in(db_session, daily=False, weekly=True)
    db_session.add(_task("2027-07-07"))
    await db_session.commit()
    assert await digest_service.run_due_digests(db_session, utc(2027, 7, 3, 19, 0)) == 0  # Saturday
    assert await digest_service.run_due_digests(db_session, utc(2027, 7, 4, 17, 0)) == 0  # Sunday, too early
    assert await digest_service.run_due_digests(db_session, utc(2027, 7, 4, 18, 5)) == 1
    assert await digest_service.run_due_digests(db_session, utc(2027, 7, 4, 20, 0)) == 0


# --- households -----------------------------------------------------------

async def test_household_timezone_roundtrip(client):
    r = await client.get("/api/households")
    assert r.json()[0]["timezone"] == "UTC"
    r = await client.patch(f"/api/households/{HOUSEHOLD_ID}", json={"timezone": "Europe/Amsterdam"})
    assert r.status_code == 200 and r.json()["timezone"] == "Europe/Amsterdam"
    assert r.json()["name"] == "Test Home"  # name untouched
    r = await client.patch(f"/api/households/{HOUSEHOLD_ID}", json={"timezone": "Mars/Olympus"})
    assert r.status_code == 422


async def test_one_household_per_user(client):
    r = await client.post("/api/households", json={"name": "Second home"})
    assert r.status_code == 409
    assert "already belong" in r.json()["detail"]
    assert len((await client.get("/api/households")).json()) == 1


async def test_cannot_join_a_second_household(client, db_session):
    from datetime import timedelta
    from app.models.household import HouseholdInvite
    from tests.conftest import OTHER_HOUSEHOLD_ID

    db_session.add(HouseholdInvite(
        id="invite-1", household_id=OTHER_HOUSEHOLD_ID, created_by=USER_ID,
        expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=1),
    ))
    await db_session.commit()
    r = await client.post("/api/households/join", json={"code": "invite-1"})
    assert r.status_code == 409
    # the invite is still usable by someone else
    assert await db_session.get(HouseholdInvite, "invite-1") is not None


async def test_timestamps_are_explicit_utc(client):
    r = await client.post(f"/api/households/{HOUSEHOLD_ID}/notices", json={"content": "Hi"})
    assert r.json()["created_at"].endswith("Z")
    r = await client.post(
        f"/api/households/{HOUSEHOLD_ID}/events",
        json={"title": "Dinner", "start_time": "2027-03-01T18:00:00", "end_time": "2027-03-01T19:00:00"},
    )
    body = r.json()
    assert body["start_time"] == "2027-03-01T18:00:00"  # wall-clock, deliberately no offset
    assert body["created_at"].endswith("Z")
