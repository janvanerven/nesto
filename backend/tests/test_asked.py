"""Changing something for a person who said yes: ``dry_run``, ``request_id`` and ``expect``.

Asked of the API itself, with an access token as Céleste has one. Without
the three, every route answers as it always did.
"""
import uuid
from datetime import timedelta

from sqlalchemy import func, select, update

from app.models.handled_request import HandledRequest
from app.models.task import Task
from app.services import asked
from tests.conftest import HOUSEHOLD_ID, bearer

H = f"/api/households/{HOUSEHOLD_ID}"


def new_id() -> str:
    return str(uuid.uuid4())


async def _count(db, model) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def test_without_the_three_a_route_answers_as_it_always_did(door, authentik, tokens_on):
    for who in (bearer(authentik.session()), bearer(authentik.writer())):
        made = await door.post(f"{H}/tasks", headers=who, json={"title": "Bins"})
        assert made.status_code == 201 and made.json()["title"] == "Bins" and "done" not in made.json()
        # The id a caller sends adds one thing, as it did
        again = {"id": new_id(), "title": "Glass"}
        assert (await door.post(f"{H}/tasks", headers=who, json=again)).status_code == 201
        assert (await door.post(f"{H}/tasks", headers=who, json=again)).json()["id"] == again["id"]
    assert len((await door.get(f"{H}/tasks", headers=bearer(authentik.session()))).json()) == 4


async def test_a_dry_run_changes_nothing(door, authentik, tokens_on, db_session):
    writer = bearer(authentik.writer())
    body = {"id": new_id(), "title": "Bins", "dry_run": True}
    first = await door.post(f"{H}/tasks", headers=writer, json=body)
    assert first.status_code == 200 and first.json()["dry_run"] is True
    assert (await door.post(f"{H}/tasks", headers=writer, json=body)).json() == first.json()
    assert await _count(db_session, Task) == 0 and await _count(db_session, HandledRequest) == 0
    # A dry run needs the group that may change: it is the start of a change
    assert (await door.post(f"{H}/tasks", headers=bearer(authentik.token()), json=body)).status_code == 403
    # And says what is alike already
    await door.post(f"{H}/tasks", headers=writer, json={"title": " bins"})
    assert len((await door.post(f"{H}/tasks", headers=writer, json=body)).json()["items"][0]["alike"]) == 1


async def test_the_three_are_held_to_their_shape(door, authentik, tokens_on):
    writer = bearer(authentik.writer())
    for wrong in ({"dry_run": "yes"}, {"request_id": "again"}, {"expect": ["a"]}, {"expect": {"a": 1}}):
        refused = await door.post(f"{H}/tasks", headers=writer, json={"id": new_id(), "title": "Bins", **wrong})
        assert refused.status_code == 422 and refused.json()["code"] == "invalid"
    # A new thing is named by the caller: the id is what a card and expect go by
    nameless = await door.post(f"{H}/tasks", headers=writer, json={"title": "Bins", "dry_run": True})
    assert nameless.status_code == 422 and "id of the new thing" in nameless.json()["detail"]


async def test_a_request_id_is_carried_out_once(door, authentik, tokens_on, db_session):
    writer = bearer(authentik.writer())
    body = {"id": new_id(), "title": "Bins", "request_id": new_id()}
    first = await door.post(f"{H}/tasks", headers=writer, json=body)
    assert first.status_code == 200 and first.json() == {"done": [body["id"]], "failed": [], "skipped": []}
    again = await door.post(f"{H}/tasks", headers=writer, json=body)
    assert again.json() == {**first.json(), "replayed": True}
    # The same id for something else: refused, and nothing is changed
    other = await door.post(f"{H}/tasks", headers=writer, json={**body, "title": "Glass"})
    assert other.status_code == 409 and other.json()["code"] == "conflict"
    elsewhere = await door.post(f"{H}/events", headers=writer, json={
        "id": new_id(), "title": "Dinner", "start_time": "2027-03-01T19:00:00", "end_time": "2027-03-01T21:00:00",
        "request_id": body["request_id"]})
    assert elsewhere.status_code == 409
    assert await _count(db_session, Task) == 1
    # Each caller has ids of their own: the person signed in is another caller than their token
    own = await door.post(f"{H}/tasks", headers=bearer(authentik.session()), json={**body, "id": new_id(), "title": "Glass"})
    assert own.status_code == 200 and "replayed" not in own.json()


async def test_a_new_request_for_what_is_there_skips_it(door, authentik, tokens_on, db_session):
    writer = bearer(authentik.writer())
    body = {"id": new_id(), "title": "Bins"}
    await door.post(f"{H}/tasks", headers=writer, json={**body, "request_id": new_id()})
    again = await door.post(f"{H}/tasks", headers=writer, json={**body, "request_id": new_id()})
    assert again.json() == {"done": [], "failed": [], "skipped": [{"id": body["id"], "reason": "exists"}]}
    assert await _count(db_session, Task) == 1


async def test_two_at_the_same_moment_cannot_both_run(door, authentik, tokens_on, db_session, monkeypatch):
    """The second finds no answer yet when it looks, and then can't write its own: the first one's comes back."""
    writer = bearer(authentik.writer())
    body = {"id": new_id(), "title": "Bins", "request_id": new_id()}
    first = await door.post(f"{H}/tasks", headers=writer, json=body)
    real, looked = asked._first_answer, []

    async def not_yet(*args):
        looked.append(1)
        return None if len(looked) == 1 else await real(*args)

    monkeypatch.setattr(asked, "_first_answer", not_yet)
    # As the other one saw it before the first had written: the reminder was not there either
    await db_session.execute(Task.__table__.delete())
    await db_session.commit()
    second = await door.post(f"{H}/tasks", headers=writer, json=body)
    assert second.status_code == 200 and second.json() == {**first.json(), "replayed": True}
    assert len(looked) == 2 and await _count(db_session, Task) == 0  # it made nothing


async def test_an_answer_is_kept_two_days(door, authentik, tokens_on, db_session):
    writer = bearer(authentik.writer())
    body = {"id": new_id(), "title": "Bins", "request_id": new_id()}
    await door.post(f"{H}/tasks", headers=writer, json=body)
    old = asked._now() - timedelta(hours=asked.KEEP_HOURS + 1)
    await db_session.execute(update(HandledRequest).values(created_at=old))
    await db_session.commit()
    # Stale: a new request, which finds the reminder there
    stale = await door.post(f"{H}/tasks", headers=writer, json=body)
    assert stale.json() == {"done": [], "failed": [], "skipped": [{"id": body["id"], "reason": "exists"}]}
    await db_session.execute(update(HandledRequest).values(created_at=old))
    await db_session.commit()
    await asked.forget_old(db_session)
    assert await _count(db_session, HandledRequest) == 0


async def test_what_changed_since_the_card_is_left_alone(door, authentik, tokens_on):
    writer, signed_in = bearer(authentik.writer()), bearer(authentik.session())
    list_id = (await door.post(f"{H}/lists", headers=signed_in, json={"name": "Shop"})).json()["id"]
    items = [{"id": new_id(), "name": "Eggs"}, {"id": new_id(), "name": "Flour"}]
    at = f"{H}/lists/{list_id}/items/bulk"
    preview = (await door.post(at, headers=writer, json={"items": items, "dry_run": True})).json()
    expect = {item["id"]: item["state"] for item in preview["items"]}
    # The list gets another name: not what the card said
    await door.patch(f"{H}/lists/{list_id}", headers=signed_in, json={"name": "Party"})
    left = await door.post(at, headers=writer, json={"items": items, "expect": expect, "request_id": new_id()})
    assert left.json() == {"done": [], "failed": [], "skipped": [{"id": i["id"], "reason": "changed"} for i in items]}
    assert (await door.get(f"{H}/lists/{list_id}/items", headers=writer)).json() == []
    # Back as it was: carried out
    await door.patch(f"{H}/lists/{list_id}", headers=signed_in, json={"name": "Shop"})
    done = await door.post(at, headers=writer, json={"items": items, "expect": expect, "request_id": new_id()})
    assert done.json() == {"done": [i["id"] for i in items], "failed": [], "skipped": []}
    # Gone: skipped when the card knew it, failed when nothing was expected
    await door.delete(f"{H}/lists/{list_id}", headers=signed_in)
    more = [{"id": new_id(), "name": "Milk"}]
    gone = await door.post(at, headers=writer, json={"items": more, "expect": {more[0]["id"]: "x"}})
    assert gone.json() == {"done": [], "failed": [], "skipped": [{"id": more[0]["id"], "reason": "gone"}]}
    lost = await door.post(at, headers=writer, json={"items": more, "request_id": new_id()})
    assert lost.json() == {"done": [], "failed": [{"id": more[0]["id"], "reason": "gone"}], "skipped": []}
    assert (await door.post(at, headers=writer, json={"items": more})).status_code == 404  # as it always answered


async def test_a_contact_that_was_edited_since_is_left_alone(door, authentik, tokens_on):
    writer, signed_in = bearer(authentik.writer()), bearer(authentik.session())
    person = (await door.post(f"{H}/contacts/people", headers=signed_in, json={"name": "Ria", "phone": "0612"})).json()
    at = f"{H}/contacts/people/{person['id']}"
    preview = (await door.patch(at, headers=writer, json={"phone": "0699", "dry_run": True})).json()
    [item] = preview["items"]
    assert item["id"] == person["id"] and item["changes"] == {"phone": {"from": "0612", "to": "0699"}}
    assert preview["undoable"] is False
    await door.patch(at, headers=signed_in, json={"phone": "0600"})
    left = await door.patch(at, headers=writer, json={"phone": "0699", "expect": {item["id"]: item["state"]}})
    assert left.json() == {"done": [], "failed": [], "skipped": [{"id": person["id"], "reason": "changed"}]}
    book = (await door.get(f"{H}/contacts", headers=writer)).json()
    assert [p["phone"] for p in book["people_without_address"]] == ["0600"]
    # Without the three: the person as always
    assert (await door.patch(at, headers=writer, json={"phone": "0611"})).json()["phone"] == "0611"
    missing = await door.patch(f"{H}/contacts/people/nobody", headers=writer, json={"phone": "1", "dry_run": True})
    assert missing.json()["failed"] == [{"id": "nobody", "reason": "gone"}] and missing.json()["items"] == []


async def test_an_error_is_an_answer_too(door, authentik, tokens_on, db_session):
    writer, signed_in = bearer(authentik.writer()), bearer(authentik.session())
    list_id = (await door.post(f"{H}/lists", headers=signed_in, json={"name": "Shop"})).json()["id"]
    await door.patch(f"{H}/lists/{list_id}", headers=signed_in, json={"status": "archived"})
    body = {"id": new_id(), "name": "Eggs", "request_id": new_id()}
    refused = await door.post(f"{H}/lists/{list_id}/items", headers=writer, json=body)
    assert refused.status_code == 409 and refused.json() == {"detail": "List is archived", "code": "conflict"}
    # The list is in use again, and the same request still gets its first answer
    await door.patch(f"{H}/lists/{list_id}", headers=signed_in, json={"status": "active"})
    again = await door.post(f"{H}/lists/{list_id}/items", headers=writer, json=body)
    assert again.status_code == 409 and again.json() == {"detail": "List is archived", "code": "conflict", "replayed": True}
    assert (await door.get(f"{H}/lists/{list_id}/items", headers=writer)).json() == []
