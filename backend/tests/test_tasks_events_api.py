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


async def _complete(client, task_id):
    r = await client.patch(f"{TASKS}/{task_id}", json={"status": "done"})
    assert r.status_code == 200, r.text
    return r.json()


async def _rewind_last_completed(db_session, task_id):
    """Pretend the previous completion happened a while ago (not a double tap)."""
    from datetime import datetime, timedelta, timezone
    from app.models.task import Task

    task = await db_session.get(Task, task_id)
    task.last_completed_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)
    await db_session.commit()


async def test_monthly_reminder_on_the_31st_does_not_drift(client, db_session):
    task = await _task(client, due_date="2099-01-31", recurrence_rule="monthly")
    seen = []
    for _ in range(4):
        body = await _complete(client, task["id"])
        assert body["status"] == "pending"
        seen.append(body["due_date"])
        await _rewind_last_completed(db_session, task["id"])
    assert seen == ["2099-02-28", "2099-03-31", "2099-04-30", "2099-05-31"]


async def test_yearly_reminder_on_29_feb_returns_in_leap_years(client, db_session):
    task = await _task(client, due_date="2096-02-29", recurrence_rule="yearly")
    seen = []
    for _ in range(4):
        seen.append((await _complete(client, task["id"]))["due_date"])
        await _rewind_last_completed(db_session, task["id"])
    assert seen == ["2097-02-28", "2098-02-28", "2099-02-28", "2100-02-28"]  # 2100 is not a leap year
    seen = [(await _complete(client, task["id"]))["due_date"]]
    assert seen == ["2101-02-28"]


async def test_completing_overdue_recurring_reminder_lands_in_the_future(client):
    from datetime import date, timedelta

    start = date.today() - timedelta(days=10)
    task = await _task(client, due_date=start.isoformat(), recurrence_rule="daily")
    body = await _complete(client, task["id"])
    assert body["due_date"] == (date.today() + timedelta(days=1)).isoformat()


async def test_double_tap_does_not_skip_an_occurrence(client):
    task = await _task(client, due_date="2099-01-05", recurrence_rule="weekly")
    first = await _complete(client, task["id"])
    second = await _complete(client, task["id"])
    assert first["due_date"] == second["due_date"] == "2099-01-12"
    assert second["status"] == "pending"


async def test_changing_due_date_restarts_the_series(client, db_session):
    task = await _task(client, due_date="2099-01-31", recurrence_rule="monthly")
    await client.patch(f"{TASKS}/{task['id']}", json={"due_date": "2099-03-15"})
    assert (await _complete(client, task["id"]))["due_date"] == "2099-04-15"


async def test_recurrence_end_completes_the_reminder(client):
    task = await _task(client, due_date="2099-01-05", recurrence_rule="weekly", recurrence_end="2099-01-08")
    body = await _complete(client, task["id"])
    assert body["status"] == "done"
    assert body["completed_at"] is not None


# --- reopen / undo --------------------------------------------------------

async def test_reopen_a_finished_reminder(client):
    task = await _task(client)
    done = await _complete(client, task["id"])
    assert done["status"] == "done" and done["completed_at"]
    r = await client.post(f"/api/households/{HOUSEHOLD_ID}/tasks/{task['id']}/reopen")
    assert r.status_code == 200
    assert r.json()["status"] == "pending" and r.json()["completed_at"] is None


async def test_undo_restores_the_ticked_occurrence_and_keeps_the_series(client, db_session):
    task = await _task(client, due_date="2099-01-31", recurrence_rule="monthly")
    advanced = await _complete(client, task["id"])
    assert advanced["due_date"] == "2099-02-28" and advanced["previous_due_date"] == "2099-01-31"

    undone = (await client.post(f"/api/households/{HOUSEHOLD_ID}/tasks/{task['id']}/reopen")).json()
    assert undone["due_date"] == "2099-01-31"
    assert undone["previous_due_date"] is None and undone["last_completed_at"] is None

    # still the 31st-of-the-month series: Jan -> Feb (28) -> Mar (31), and no double-tap block
    assert (await _complete(client, task["id"]))["due_date"] == "2099-02-28"
    await _rewind_last_completed(db_session, task["id"])
    assert (await _complete(client, task["id"]))["due_date"] == "2099-03-31"


async def test_nothing_to_undo(client):
    task = await _task(client)
    r = await client.post(f"/api/households/{HOUSEHOLD_ID}/tasks/{task['id']}/reopen")
    assert r.status_code == 409
    r = await client.post(f"/api/households/{HOUSEHOLD_ID}/tasks/nope/reopen")
    assert r.status_code == 404


async def test_editing_the_due_date_forgets_the_undo(client):
    task = await _task(client, due_date="2099-01-31", recurrence_rule="monthly")
    await _complete(client, task["id"])
    r = await client.patch(f"/api/households/{HOUSEHOLD_ID}/tasks/{task['id']}", json={"due_date": "2099-06-15"})
    assert r.json()["previous_due_date"] is None
