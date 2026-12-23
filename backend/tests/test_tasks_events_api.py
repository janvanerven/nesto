"""Task and event CRUD through the API: clearing fields and null handling."""

from tests.conftest import HOUSEHOLD_ID, USER_ID

TASKS = f"/api/households/{HOUSEHOLD_ID}/tasks"
EVENTS = f"/api/households/{HOUSEHOLD_ID}/events"


async def _task(client, **extra):
    r = await client.post(TASKS, json={"title": "Bins", **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def _event(client, **extra):
    body = {"title": "Dinner", "start_time": "2027-03-01T18:00:00", "end_time": "2027-03-01T19:00:00", **extra}
    r = await client.post(EVENTS, json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def test_task_explicit_null_clears_nullable_fields(client):
    task = await _task(
        client, description="note", assigned_to=USER_ID, due_date="2027-01-31", recurrence_rule="monthly"
    )
    r = await client.patch(
        f"{TASKS}/{task['id']}",
        json={"description": None, "assigned_to": None, "due_date": None, "recurrence_rule": None},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["description"] is None
    assert body["assigned_to"] is None
    assert body["due_date"] is None
    assert body["recurrence_rule"] is None


async def test_task_explicit_null_on_required_fields_is_ignored(client):
    task = await _task(client, priority=2)
    r = await client.patch(
        f"{TASKS}/{task['id']}",
        json={"title": None, "priority": None, "status": None, "recurrence_interval": None},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["title"] == "Bins"
    assert body["priority"] == 2
    assert body["status"] == "pending"
    assert body["recurrence_interval"] == 1


async def test_task_omitted_fields_are_kept(client):
    task = await _task(client, description="note", due_date="2027-01-31")
    r = await client.patch(f"{TASKS}/{task['id']}", json={"title": "Bins out"})
    assert r.status_code == 200
    assert r.json()["description"] == "note"
    assert r.json()["due_date"] == "2027-01-31"


async def test_event_explicit_null_clears_and_ignores(client):
    event = await _event(client, description="bring wine", assigned_to=USER_ID, recurrence_rule="weekly")
    r = await client.patch(
        f"{EVENTS}/{event['id']}",
        json={"description": None, "assigned_to": None, "recurrence_rule": None, "title": None, "all_day": None},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["description"] is None
    assert body["assigned_to"] is None
    assert body["recurrence_rule"] is None
    assert body["title"] == "Dinner"
    assert body["all_day"] is False
