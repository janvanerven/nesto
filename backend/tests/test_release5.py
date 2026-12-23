"""Chores (rotation, history), meal planner, shared expenses."""

import uuid

import pytest
from sqlalchemy import delete

from app.models.household import HouseholdMember
from app.models.user import User
from app.services.expense_service import settle_up, split_equally
from tests.conftest import HOUSEHOLD_ID, OTHER_HOUSEHOLD_ID, USER_ID

H = f"/api/households/{HOUSEHOLD_ID}"
BOB, CAROL = "user-bob", "user-carol"


@pytest.fixture
async def housemates(db_session):
    for uid, name in ((BOB, "Bob"), (CAROL, "Carol")):
        db_session.add(User(id=uid, email=f"{name.lower()}@example.com", display_name=name, first_name=name))
        db_session.add(HouseholdMember(household_id=HOUSEHOLD_ID, user_id=uid, role="member"))
    await db_session.commit()


# --- chores ---------------------------------------------------------------

async def test_rotation_passes_the_turn_and_undo_gives_it_back(client, housemates):
    t = (await client.post(f"{H}/tasks", json={
        "title": "Bins", "due_date": "2099-01-05", "recurrence_rule": "weekly",
        "rotation": [USER_ID, BOB, CAROL]})).json()
    assert t["rotation"] == [USER_ID, BOB, CAROL] and t["assigned_to"] == USER_ID

    t = (await client.patch(f"{H}/tasks/{t['id']}", json={"status": "done"})).json()
    assert (t["assigned_to"], t["due_date"], t["status"]) == (BOB, "2099-01-12", "pending")

    t = (await client.post(f"{H}/tasks/{t['id']}/reopen")).json()
    assert (t["assigned_to"], t["due_date"]) == (USER_ID, "2099-01-05")
    assert (await client.get(f"{H}/tasks/stats")).json()["recent"] == []


async def test_rotation_wraps_and_skips_people_who_left(client, db_session, housemates):
    t = (await client.post(f"{H}/tasks", json={
        "title": "Bins", "due_date": "2099-01-05", "recurrence_rule": "daily",
        "assigned_to": CAROL, "rotation": [USER_ID, BOB, CAROL]})).json()
    await db_session.execute(delete(HouseholdMember).where(HouseholdMember.user_id == USER_ID))
    db_session.add(HouseholdMember(household_id=HOUSEHOLD_ID, user_id=USER_ID, role="owner"))  # still a member
    await db_session.execute(delete(HouseholdMember).where(HouseholdMember.user_id == BOB))
    await db_session.commit()
    # Carol -> (wraps) me; then me -> Bob has left -> Carol
    from app.services import task_service
    task_service._DOUBLE_TAP_WINDOW = task_service.timedelta(seconds=0)
    try:
        t = (await client.patch(f"{H}/tasks/{t['id']}", json={"status": "done"})).json()
        assert t["assigned_to"] == USER_ID
        t = (await client.patch(f"{H}/tasks/{t['id']}", json={"status": "done"})).json()
        assert t["assigned_to"] == CAROL
    finally:
        task_service._DOUBLE_TAP_WINDOW = task_service.timedelta(seconds=5)


async def test_rotation_rules(client, housemates):
    r = await client.post(f"{H}/tasks", json={
        "title": "x", "due_date": "2099-01-05", "recurrence_rule": "weekly", "rotation": [USER_ID, "stranger"]})
    assert r.status_code == 400
    # only repeating reminders rotate; one person is not a rotation
    one_off = (await client.post(f"{H}/tasks", json={"title": "x", "rotation": [USER_ID, BOB]})).json()
    assert one_off["rotation"] == []
    solo = (await client.post(f"{H}/tasks", json={
        "title": "x", "due_date": "2099-01-05", "recurrence_rule": "weekly", "rotation": [BOB, BOB]})).json()
    assert solo["rotation"] == []
    # turning repeat off clears the rotation
    t = (await client.post(f"{H}/tasks", json={
        "title": "x", "due_date": "2099-01-05", "recurrence_rule": "weekly", "rotation": [USER_ID, BOB]})).json()
    t = (await client.patch(f"{H}/tasks/{t['id']}", json={"recurrence_rule": None})).json()
    assert t["rotation"] == []


async def test_completion_stats_count_once_per_real_completion(client, housemates):
    a = (await client.post(f"{H}/tasks", json={"title": "One-off"})).json()
    b = (await client.post(f"{H}/tasks", json={"title": "Daily", "due_date": "2099-01-05", "recurrence_rule": "daily"})).json()
    await client.patch(f"{H}/tasks/{a['id']}", json={"status": "done"})
    await client.patch(f"{H}/tasks/{a['id']}", json={"status": "done"})   # already done
    await client.patch(f"{H}/tasks/{b['id']}", json={"status": "done"})
    await client.patch(f"{H}/tasks/{b['id']}", json={"status": "done"})   # double tap, ignored
    stats = (await client.get(f"{H}/tasks/stats")).json()
    assert stats["members"] == [{"user_id": USER_ID, "completed": 2}]
    assert [r["title"] for r in stats["recent"]] == ["Daily", "One-off"] or len(stats["recent"]) == 2
    assert (await client.get(f"/api/households/{OTHER_HOUSEHOLD_ID}/tasks/stats")).status_code == 404


# --- meals ----------------------------------------------------------------

async def test_meals_crud_and_range(client):
    new_id = str(uuid.uuid4())
    for _ in range(2):   # safe to repeat (offline replay)
        r = await client.post(f"{H}/meals", json={"id": new_id, "day": "2099-01-05", "title": " Lasagne ",
                                                 "recipe_url": "https://example.com/lasagne"})
        assert r.status_code == 201
    await client.post(f"{H}/meals", json={"day": "2099-01-20", "title": "Soup", "slot": "lunch"})
    week = (await client.get(f"{H}/meals", params={"start": "2099-01-05", "end": "2099-01-11"})).json()
    assert [(m["title"], m["slot"]) for m in week] == [("Lasagne", "dinner")]

    m = (await client.patch(f"{H}/meals/{new_id}", json={"day": "2099-01-06", "recipe_url": None})).json()
    assert m["day"] == "2099-01-06" and m["recipe_url"] is None and m["title"] == "Lasagne"
    assert (await client.delete(f"{H}/meals/{new_id}")).status_code == 204
    assert (await client.delete(f"{H}/meals/{new_id}")).status_code == 404


async def test_meal_validation_and_scope(client):
    assert (await client.post(f"{H}/meals", json={"day": "2099-01-05", "title": "x", "recipe_url": "javascript:alert(1)"})).status_code == 422
    assert (await client.post(f"{H}/meals", json={"day": "2099-01-05", "title": "x", "slot": "brunch"})).status_code == 422
    assert (await client.get(f"/api/households/{OTHER_HOUSEHOLD_ID}/meals", params={"start": "2099-01-01", "end": "2099-01-31"})).status_code == 404


# --- expenses -------------------------------------------------------------

def test_split_equally_never_loses_a_cent():
    shares = split_equally(1000, ["c", "a", "b"])
    assert shares == {"a": 334, "b": 333, "c": 333} and sum(shares.values()) == 1000
    assert split_equally(1, ["a", "b"]) == {"a": 1, "b": 0}


def test_settle_up_brings_everyone_to_zero():
    balances = {"a": 5000, "b": -1500, "c": -3500, "d": 0}
    payments = settle_up(balances)
    assert payments == [
        {"from_user": "c", "to_user": "a", "amount_cents": 3500},
        {"from_user": "b", "to_user": "a", "amount_cents": 1500},
    ]
    for p in payments:
        balances[p["from_user"]] += p["amount_cents"]
        balances[p["to_user"]] -= p["amount_cents"]
    assert set(balances.values()) == {0}


async def test_expenses_balances_and_settling(client, housemates):
    r = await client.post(f"{H}/expenses", json={
        "description": "Groceries", "amount_cents": 9000, "paid_by": USER_ID, "day": "2099-01-05"})
    assert r.status_code == 201 and sorted(s["share_cents"] for s in r.json()["shares"]) == [3000, 3000, 3000]
    await client.post(f"{H}/expenses", json={
        "description": "Cinema", "amount_cents": 2400, "paid_by": BOB, "day": "2099-01-06",
        "split_between": [BOB, CAROL]})

    o = (await client.get(f"{H}/expenses")).json()
    assert o["currency"] == "EUR"
    assert {b["user_id"]: b["balance_cents"] for b in o["balances"]} == {USER_ID: 6000, BOB: -1800, CAROL: -4200}
    assert sum(b["balance_cents"] for b in o["balances"]) == 0
    assert o["settle"] == [
        {"from_user": CAROL, "to_user": USER_ID, "amount_cents": 4200},
        {"from_user": BOB, "to_user": USER_ID, "amount_cents": 1800},
    ]

    # Carol pays me back
    r = await client.post(f"{H}/expenses", json={
        "kind": "settlement", "description": "Payback", "amount_cents": 4200,
        "paid_by": CAROL, "to_user": USER_ID, "day": "2099-01-07"})
    assert r.status_code == 201
    o = (await client.get(f"{H}/expenses")).json()
    assert {b["user_id"]: b["balance_cents"] for b in o["balances"]} == {USER_ID: 1800, BOB: -1800, CAROL: 0}
    assert [e["description"] for e in o["expenses"]] == ["Payback", "Cinema", "Groceries"]


async def test_exact_shares_edit_delete(client, housemates):
    body = {"description": "Gift", "amount_cents": 5000, "paid_by": USER_ID, "day": "2099-01-05",
            "shares": [{"user_id": USER_ID, "share_cents": 1000}, {"user_id": BOB, "share_cents": 4000}]}
    e = (await client.post(f"{H}/expenses", json=body)).json()
    assert {s["user_id"]: s["share_cents"] for s in e["shares"]} == {USER_ID: 1000, BOB: 4000}

    bad = dict(body, shares=[{"user_id": BOB, "share_cents": 4999}])
    assert (await client.post(f"{H}/expenses", json=bad)).status_code == 400

    body["amount_cents"] = 6000
    body["shares"] = None
    body["split_between"] = [BOB, CAROL]
    e2 = (await client.put(f"{H}/expenses/{e['id']}", json=body)).json()
    assert {s["user_id"]: s["share_cents"] for s in e2["shares"]} == {BOB: 3000, CAROL: 3000}
    assert (await client.delete(f"{H}/expenses/{e['id']}")).status_code == 204
    assert (await client.get(f"{H}/expenses")).json()["expenses"] == []


async def test_expense_rules(client, housemates):
    base = {"description": "x", "amount_cents": 100, "paid_by": USER_ID, "day": "2099-01-05"}
    assert (await client.post(f"{H}/expenses", json=dict(base, amount_cents=0))).status_code == 422
    assert (await client.post(f"{H}/expenses", json=dict(base, paid_by="stranger"))).status_code == 400
    assert (await client.post(f"{H}/expenses", json=dict(base, split_between=["stranger"]))).status_code == 400
    assert (await client.post(f"{H}/expenses", json=dict(base, kind="settlement", to_user=USER_ID))).status_code == 400
    assert (await client.post(f"{H}/expenses", json=dict(base, kind="settlement"))).status_code == 400
    assert (await client.get(f"/api/households/{OTHER_HOUSEHOLD_ID}/expenses")).status_code == 404
    # retry-safe
    new_id = str(uuid.uuid4())
    for _ in range(2):
        assert (await client.post(f"{H}/expenses", json=dict(base, id=new_id))).status_code == 201
    assert len((await client.get(f"{H}/expenses")).json()["expenses"]) == 1


async def test_export_and_currency(client, housemates):
    await client.post(f"{H}/expenses", json={
        "description": "=SUM(A1)", "amount_cents": 1050, "paid_by": USER_ID, "day": "2099-01-05"})
    csv_text = (await client.get(f"{H}/expenses/export.csv")).text
    lines = csv_text.strip().splitlines()
    assert lines[0] == "date,type,description,amount,paid_by,split"
    assert "'=SUM(A1)" in lines[1] and "10.50" in lines[1]

    assert (await client.patch(H, json={"currency": "USD"})).json()["currency"] == "USD"
    assert (await client.patch(H, json={"currency": "dollars"})).status_code == 422
    assert (await client.get(f"{H}/expenses")).json()["currency"] == "USD"
