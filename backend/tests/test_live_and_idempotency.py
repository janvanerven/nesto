"""Retry-safe creates (for offline replay) and the live update stream."""

import asyncio
import json
import uuid

import pytest

from app.services import live
from tests.conftest import HOUSEHOLD_ID, OTHER_HOUSEHOLD_ID, USER_ID

H = f"/api/households/{HOUSEHOLD_ID}"


# --- client-chosen ids ----------------------------------------------------

async def test_task_create_with_client_id_is_idempotent(client):
    task_id = str(uuid.uuid4())
    first = await client.post(f"{H}/tasks", json={"id": task_id, "title": "Bins"})
    again = await client.post(f"{H}/tasks", json={"id": task_id, "title": "Bins"})
    assert first.status_code == 201 and again.status_code == 201
    assert first.json()["id"] == again.json()["id"] == task_id
    assert len((await client.get(f"{H}/tasks")).json()) == 1


async def test_item_create_with_client_id_is_idempotent(client):
    list_id = (await client.post(f"{H}/lists", json={"name": "Shop"})).json()["id"]
    item_id = str(uuid.uuid4())
    for _ in range(3):
        r = await client.post(f"{H}/lists/{list_id}/items", json={"id": item_id, "name": "Milk"})
        assert r.status_code == 201 and r.json()["id"] == item_id
    assert len((await client.get(f"{H}/lists/{list_id}/items")).json()) == 1
    # a queued tick for the item that was added offline now finds it
    r = await client.patch(f"{H}/lists/{list_id}/items/{item_id}", json={"checked": True})
    assert r.json()["checked"] is True


@pytest.mark.parametrize("path,body", [
    ("/events", {"title": "Dentist", "start_time": "2099-01-05T10:00:00", "end_time": "2099-01-05T11:00:00"}),
    ("/notices", {"content": "Back at six"}),
    ("/lists", {"name": "Weekend"}),
])
async def test_other_creates_are_idempotent_too(client, path, body):
    new_id = str(uuid.uuid4())
    for _ in range(2):
        r = await client.post(f"{H}{path}", json={"id": new_id, **body})
        assert r.status_code == 201 and r.json()["id"] == new_id
    # Events are listed for a period. (Without one this used to count the single key of the error.)
    listed = await client.get(f"{H}{path}", params={"start": "2099-01-01", "end": "2099-12-31"} if path == "/events" else None)
    assert listed.status_code == 200 and len(listed.json()) == 1


async def test_client_id_must_look_like_a_uuid(client):
    r = await client.post(f"{H}/tasks", json={"id": "../../etc", "title": "x"})
    assert r.status_code == 422


async def test_client_id_cannot_collide_across_households(client, db_session):
    from app.models.task import Task

    other_id = str(uuid.uuid4())
    db_session.add(Task(id=other_id, household_id=OTHER_HOUSEHOLD_ID, created_by=USER_ID, title="Theirs"))
    await db_session.commit()
    r = await client.post(f"{H}/tasks", json={"id": other_id, "title": "Mine"})
    assert r.status_code == 409
    assert "Theirs" not in r.text


async def test_bulk_add_still_works(client):
    list_id = (await client.post(f"{H}/lists", json={"name": "Shop"})).json()["id"]
    r = await client.post(f"{H}/lists/{list_id}/items/bulk", json={"items": [{"name": "Eggs"}, {"name": "Flour"}]})
    assert r.status_code in (200, 201) and len(r.json()) == 2


async def test_task_response_carries_the_series_anchor(client):
    r = await client.post(f"{H}/tasks", json={"title": "Rent", "due_date": "2099-01-31", "recurrence_rule": "monthly"})
    assert r.json()["recurrence_anchor"] == "2099-01-31"


# --- live updates ---------------------------------------------------------

@pytest.mark.parametrize("method,path,expected", [
    ("POST", "/api/households/h1/tasks", ("h1", "tasks")),
    ("PATCH", "/api/households/h1/lists/l1/items/i1", ("h1", "lists")),
    ("DELETE", "/api/households/h1/contacts/people/p1", ("h1", "contacts")),
    ("POST", "/api/households/h1/birthdays", ("h1", "contacts")),
    ("PATCH", "/api/households/h1", ("h1", "households")),
    ("DELETE", "/api/households/h1/members/u2", ("h1", "households")),
    ("PUT", "/api/households/h1/assistant/settings", ("h1", "ai-settings")),
    ("GET", "/api/households/h1/tasks", None),
    ("POST", "/api/households/join", None),
    ("POST", "/api/auth/me/sekura", None),
])
def test_topic_for(method, path, expected):
    assert live.topic_for(method, path) == expected


async def _next_data(gen):
    while True:
        chunk = await asyncio.wait_for(gen.__anext__(), timeout=2)
        if chunk.startswith("data: "):
            return json.loads(chunk[len("data: "):])


async def test_writes_reach_subscribers_of_that_household_only(client):
    mine = live.stream(HOUSEHOLD_ID)
    other = live.stream(OTHER_HOUSEHOLD_ID)
    assert (await mine.__anext__()).startswith("retry:")
    assert (await other.__anext__()).startswith("retry:")

    await client.post(f"{H}/tasks", json={"title": "Bins"})
    await client.post(f"{H}/notices", json={"content": "Hi"})
    assert await _next_data(mine) == {"topics": ["notices", "tasks"]}   # burst collapsed into one message

    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(other.__anext__(), timeout=0.2)
    await mine.aclose()
    await other.aclose()
    assert live.subscriber_count(HOUSEHOLD_ID) == 0


async def test_failed_writes_are_not_announced(client):
    gen = live.stream(HOUSEHOLD_ID)
    await gen.__anext__()
    r = await client.post(f"{H}/tasks", json={"title": ""})
    assert r.status_code == 422
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(gen.__anext__(), timeout=0.2)
    await gen.aclose()


async def test_stream_is_members_only(client):
    r = await client.get(f"/api/households/{OTHER_HOUSEHOLD_ID}/stream")
    assert r.status_code == 404
