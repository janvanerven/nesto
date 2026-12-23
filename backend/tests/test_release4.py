"""Inbox, search, event location and removing one occurrence of a series."""

from datetime import datetime

from app.models.notification import Notification
from app.services import push_service
from app.services.recurrence import expand_event_occurrences
from tests.conftest import HOUSEHOLD_ID, OTHER_HOUSEHOLD_ID, USER_ID

H = f"/api/households/{HOUSEHOLD_ID}"


# --- inbox ----------------------------------------------------------------

async def test_a_push_is_kept_in_the_inbox_even_without_push_set_up(client, db_session):
    await push_service.send_push_to_user(db_session, USER_ID, "Bins due", "Take the bins out", "/tasks")
    await db_session.commit()
    inbox = (await client.get("/api/auth/me/notifications")).json()
    assert inbox["unread"] == 1
    assert inbox["items"][0]["title"] == "Bins due"
    assert inbox["items"][0]["url"] == "/tasks"
    assert inbox["items"][0]["created_at"].endswith("Z")

    r = await client.post("/api/auth/me/notifications/read", json={})
    assert r.status_code == 204
    inbox = (await client.get("/api/auth/me/notifications")).json()
    assert inbox["unread"] == 0 and inbox["items"][0]["read_at"]


async def test_inbox_is_private_and_bounded(client, db_session):
    db_session.add(Notification(id="n-other", user_id="someone-else", title="Not yours"))
    for i in range(push_service.INBOX_KEEP + 5):
        await push_service.send_push_to_user(db_session, USER_ID, f"n{i}", "", "/")
    await db_session.commit()
    inbox = (await client.get("/api/auth/me/notifications")).json()
    assert all(i["title"] != "Not yours" for i in inbox["items"])
    assert inbox["unread"] == push_service.INBOX_KEEP


async def test_mark_some_read(client, db_session):
    for t in ("a", "b"):
        await push_service.send_push_to_user(db_session, USER_ID, t, "", "/")
    await db_session.commit()
    items = (await client.get("/api/auth/me/notifications")).json()["items"]
    await client.post("/api/auth/me/notifications/read", json={"ids": [items[0]["id"]]})
    assert (await client.get("/api/auth/me/notifications")).json()["unread"] == 1


# --- search ---------------------------------------------------------------

async def test_search_finds_across_kinds(client):
    await client.post(f"{H}/tasks", json={"title": "Book dentist"})
    await client.post(f"{H}/events", json={
        "title": "Checkup", "location": "Dentist on Main St",
        "start_time": "2099-01-05T10:00:00", "end_time": "2099-01-05T11:00:00"})
    lst = (await client.post(f"{H}/lists", json={"name": "Pharmacy"})).json()
    await client.post(f"{H}/lists/{lst['id']}/items", json={"name": "Dental floss"})
    await client.post(f"{H}/notices", json={"content": "Dentist moved to Friday"})
    await client.post(f"{H}/contacts/people", json={"name": "Dr. Dent", "phone": "0612345678"})

    hits = (await client.get(f"{H}/search", params={"q": "dent"})).json()
    kinds = {h["kind"] for h in hits}
    assert kinds == {"reminder", "event", "item", "note", "person"}
    item = next(h for h in hits if h["kind"] == "item")
    assert item["url"] == f"/lists/{lst['id']}" and "Pharmacy" in item["subtitle"]
    assert next(h for h in hits if h["kind"] == "event")["url"] == "/calendar?date=2099-01-05"


async def test_search_treats_wildcards_literally_and_is_scoped(client, db_session):
    from app.models.task import Task
    db_session.add(Task(id="t-other", household_id=OTHER_HOUSEHOLD_ID, created_by=USER_ID, title="Secret plan"))
    await db_session.commit()
    await client.post(f"{H}/tasks", json={"title": "100% cotton sheets"})
    await client.post(f"{H}/tasks", json={"title": "Something else"})
    assert [h["title"] for h in (await client.get(f"{H}/search", params={"q": "0%"})).json()] == ["100% cotton sheets"]
    assert (await client.get(f"{H}/search", params={"q": "Secret"})).json() == []
    assert (await client.get(f"{H}/search", params={"q": "a"})).status_code == 422
    assert (await client.get(f"/api/households/{OTHER_HOUSEHOLD_ID}/search", params={"q": "Secret"})).status_code == 404


# --- events ---------------------------------------------------------------

async def test_event_location_round_trip_and_clear(client):
    e = (await client.post(f"{H}/events", json={
        "title": "Dinner", "location": "Luigi's",
        "start_time": "2099-01-05T19:00:00", "end_time": "2099-01-05T21:00:00"})).json()
    assert e["location"] == "Luigi's" and e["excluded_dates"] == []
    e = (await client.patch(f"{H}/events/{e['id']}", json={"location": None})).json()
    assert e["location"] is None


async def test_exclude_one_occurrence(client):
    e = (await client.post(f"{H}/events", json={
        "title": "Swimming", "recurrence_rule": "weekly",
        "start_time": "2099-01-05T17:00:00", "end_time": "2099-01-05T18:00:00"})).json()
    r = await client.post(f"{H}/events/{e['id']}/exclude", json={"date": "2099-01-12"})
    assert r.status_code == 200 and r.json()["excluded_dates"] == ["2099-01-12"]
    # asking twice changes nothing (offline replay)
    r = await client.post(f"{H}/events/{e['id']}/exclude", json={"date": "2099-01-12"})
    assert r.json()["excluded_dates"] == ["2099-01-12"]
    listed = (await client.get(f"{H}/events", params={"start": "2099-01-01", "end": "2099-01-31"})).json()
    assert listed[0]["excluded_dates"] == ["2099-01-12"]

    once = (await client.post(f"{H}/events", json={
        "title": "Once", "start_time": "2099-01-05T17:00:00", "end_time": "2099-01-05T18:00:00"})).json()
    assert (await client.post(f"{H}/events/{once['id']}/exclude", json={"date": "2099-01-05"})).status_code == 409


async def test_excluded_occurrence_is_skipped_everywhere(client, db_session):
    from sqlalchemy import select
    from app.models.event import Event

    e = (await client.post(f"{H}/events", json={
        "title": "Swimming", "recurrence_rule": "weekly", "location": "Pool",
        "start_time": "2099-01-05T17:00:00", "end_time": "2099-01-05T18:00:00"})).json()
    await client.post(f"{H}/events/{e['id']}/exclude", json={"date": "2099-01-12"})
    event = (await db_session.execute(select(Event).where(Event.id == e["id"]))).scalar_one()
    await db_session.refresh(event)

    days = [s.date().isoformat() for _, s, _ in
            expand_event_occurrences([event], datetime(2099, 1, 1), datetime(2099, 1, 31))]
    assert days == ["2099-01-05", "2099-01-19", "2099-01-26"]

    from app.services.feed_service import _event_to_vevent
    ical = _event_to_vevent(event).to_ical().decode()
    assert "EXDATE" in ical and "20990112T170000" in ical and "LOCATION:Pool" in ical
