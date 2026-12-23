"""Owner role, removing and leaving, invites."""

import pytest
from sqlalchemy import select

from app.auth import get_current_user_id
from app.models.calendar_sync import CalendarConnection, ExternalEvent
from app.models.household import HouseholdInvite, HouseholdMember
from app.models.task import Task
from app.models.user import User
from app.services.household_service import normalize_invite_code
from tests.conftest import HOUSEHOLD_ID, OTHER_HOUSEHOLD_ID, USER_ID

LISA = "user-lisa"
SAM = "user-sam"
OUTSIDER = "user-outsider"


@pytest.fixture
def extra_seed():
    def seed(session):
        from datetime import datetime
        session.add(User(id=LISA, email="lisa@example.com", display_name="Lisa"))
        session.add(User(id=SAM, email="sam@example.com", display_name="Sam"))
        session.add(User(id=OUTSIDER, email="out@example.com", display_name="Outsider"))
        session.add(HouseholdMember(household_id=HOUSEHOLD_ID, user_id=LISA, joined_at=datetime(2027, 1, 2)))
        session.add(HouseholdMember(household_id=HOUSEHOLD_ID, user_id=SAM, joined_at=datetime(2027, 1, 3)))
    return seed


def act_as(user_id: str):
    from app.main import app

    async def override():
        return user_id

    app.dependency_overrides[get_current_user_id] = override


async def _member_ids(db):
    rows = await db.execute(
        select(HouseholdMember.user_id, HouseholdMember.role).where(HouseholdMember.household_id == HOUSEHOLD_ID)
    )
    return dict(rows.all())


async def test_members_and_household_report_roles(client):
    members = (await client.get(f"/api/households/{HOUSEHOLD_ID}/members")).json()
    assert [(m["id"], m["role"]) for m in members] == [(USER_ID, "owner"), (LISA, "member"), (SAM, "member")]
    assert (await client.get("/api/households")).json()[0]["role"] == "owner"
    act_as(LISA)
    assert (await client.get("/api/households")).json()[0]["role"] == "member"


async def test_owner_removes_member_and_their_access_goes(client, db_session):
    db_session.add_all([
        CalendarConnection(
            id="conn-lisa", user_id=LISA, household_id=HOUSEHOLD_ID, name="Work", provider="caldav",
            server_url="https://c.example", calendar_url="https://c.example/cal", username="l",
            encrypted_password="x", color="#fff",
        ),
        CalendarConnection(
            id="conn-owner", user_id=USER_ID, household_id=HOUSEHOLD_ID, name="Mine", provider="caldav",
            server_url="https://c.example", calendar_url="https://c.example/cal2", username="o",
            encrypted_password="x", color="#fff",
        ),
        Task(id="t-lisa", household_id=HOUSEHOLD_ID, created_by=LISA, title="Lisa's", assigned_to=LISA),
        HouseholdInvite(id="LISASCODE2", household_id=HOUSEHOLD_ID, created_by=LISA,
                        expires_at=__import__("datetime").datetime(2099, 1, 1)),
    ])
    from datetime import datetime
    db_session.add(ExternalEvent(
        id="ext-1", connection_id="conn-lisa", caldav_uid="u1", title="Standup",
        start_time=datetime(2027, 1, 5, 9), end_time=datetime(2027, 1, 5, 10),
    ))
    lisa = await db_session.get(HouseholdMember, (HOUSEHOLD_ID, LISA))
    lisa.feed_token = "feed-token-lisa"
    await db_session.commit()

    r = await client.delete(f"/api/households/{HOUSEHOLD_ID}/members/{LISA}")
    assert r.status_code == 204
    assert LISA not in await _member_ids(db_session)

    # their synced calendar, its events, their invite and their feed link are gone
    assert await db_session.get(CalendarConnection, "conn-lisa") is None
    assert await db_session.get(ExternalEvent, "ext-1") is None
    assert await db_session.get(HouseholdInvite, "LISASCODE2") is None
    assert (await client.get("/api/calendar/feed/feed-token-lisa.ics")).status_code == 404
    # the owner's own calendar is untouched; the reminder stays but is unassigned
    assert await db_session.get(CalendarConnection, "conn-owner") is not None
    task = await db_session.get(Task, "t-lisa")
    await db_session.refresh(task)
    assert task.assigned_to is None

    # and they are locked out
    act_as(LISA)
    assert (await client.get("/api/households")).json() == []
    assert (await client.get(f"/api/households/{HOUSEHOLD_ID}/tasks")).status_code == 404
    assert (await client.get(f"/api/households/{HOUSEHOLD_ID}/contacts")).status_code == 404


async def test_only_owner_can_remove(client, db_session):
    act_as(LISA)
    r = await client.delete(f"/api/households/{HOUSEHOLD_ID}/members/{SAM}")
    assert r.status_code == 403
    assert SAM in await _member_ids(db_session)


async def test_owner_cannot_remove_self_or_strangers(client):
    assert (await client.delete(f"/api/households/{HOUSEHOLD_ID}/members/{USER_ID}")).status_code == 400
    assert (await client.delete(f"/api/households/{HOUSEHOLD_ID}/members/{OUTSIDER}")).status_code == 404
    assert (await client.delete(f"/api/households/{OTHER_HOUSEHOLD_ID}/members/{LISA}")).status_code == 404


async def test_member_leaves_and_can_join_again_elsewhere(client, db_session):
    act_as(LISA)
    assert (await client.post(f"/api/households/{HOUSEHOLD_ID}/leave")).status_code == 204
    assert await _member_ids(db_session) == {USER_ID: "owner", SAM: "member"}
    r = await client.post("/api/households", json={"name": "Lisa's place"})
    assert r.status_code == 201 and r.json()["role"] == "owner"


async def test_owner_leaving_hands_over_to_longest_standing_member(client, db_session):
    assert (await client.post(f"/api/households/{HOUSEHOLD_ID}/leave")).status_code == 204
    assert await _member_ids(db_session) == {LISA: "owner", SAM: "member"}


async def test_last_member_cannot_leave(client, db_session):
    await client.delete(f"/api/households/{HOUSEHOLD_ID}/members/{LISA}")
    await client.delete(f"/api/households/{HOUSEHOLD_ID}/members/{SAM}")
    r = await client.post(f"/api/households/{HOUSEHOLD_ID}/leave")
    assert r.status_code == 409
    assert await _member_ids(db_session) == {USER_ID: "owner"}


async def test_transfer_ownership(client, db_session):
    r = await client.post(f"/api/households/{HOUSEHOLD_ID}/owner", json={"user_id": SAM})
    assert r.status_code == 204
    assert await _member_ids(db_session) == {USER_ID: "member", LISA: "member", SAM: "owner"}
    # no longer the owner
    assert (await client.post(f"/api/households/{HOUSEHOLD_ID}/owner", json={"user_id": USER_ID})).status_code == 403
    assert (await client.delete(f"/api/households/{HOUSEHOLD_ID}/members/{LISA}")).status_code == 403


async def test_transfer_to_non_member_is_refused(client):
    r = await client.post(f"/api/households/{HOUSEHOLD_ID}/owner", json={"user_id": OUTSIDER})
    assert r.status_code == 404


# --- invites --------------------------------------------------------------

async def test_invite_codes_are_short_listed_and_single_use(client, db_session):
    code = (await client.post(f"/api/households/{HOUSEHOLD_ID}/invite")).json()["code"]
    assert len(code) == 10 and code.isupper() and not set(code) & set("01OIL")
    listed = (await client.get(f"/api/households/{HOUSEHOLD_ID}/invites")).json()
    assert [i["code"] for i in listed] == [code]
    assert listed[0]["created_by"] == USER_ID

    act_as(OUTSIDER)
    # typed sloppily: lower case with a dash
    r = await client.post("/api/households/join", json={"code": f"{code[:5].lower()}-{code[5:].lower()}"})
    assert r.status_code == 200 and r.json()["role"] == "member"
    assert (await _member_ids(db_session))[OUTSIDER] == "member"
    assert (await client.get(f"/api/households/{HOUSEHOLD_ID}/invites")).json() == []


def test_normalize_invite_code():
    assert normalize_invite_code(" abcde fghjk ") == "ABCDEFGHJK"
    assert normalize_invite_code("https://nesto.example/onboarding?invite=ABCDEFGHJK") == "ABCDEFGHJK"
    uuid_code = "3f1c2a52-9d0e-4c53-8a51-0c2f6f5e9b7a"
    assert normalize_invite_code(uuid_code) == uuid_code  # invites made before short codes


async def test_revoked_invite_cannot_be_used(client):
    code = (await client.post(f"/api/households/{HOUSEHOLD_ID}/invite")).json()["code"]
    assert (await client.delete(f"/api/households/{HOUSEHOLD_ID}/invites/{code}")).status_code == 204
    act_as(OUTSIDER)
    assert (await client.post("/api/households/join", json={"code": code})).status_code == 404


async def test_who_may_revoke(client):
    act_as(LISA)
    lisas = (await client.post(f"/api/households/{HOUSEHOLD_ID}/invite")).json()["code"]
    act_as(SAM)
    assert (await client.delete(f"/api/households/{HOUSEHOLD_ID}/invites/{lisas}")).status_code == 403
    act_as(USER_ID)  # owner
    assert (await client.delete(f"/api/households/{HOUSEHOLD_ID}/invites/{lisas}")).status_code == 204
    act_as(OUTSIDER)
    assert (await client.get(f"/api/households/{HOUSEHOLD_ID}/invites")).status_code == 404


async def test_open_invites_are_capped(client):
    for _ in range(10):
        assert (await client.post(f"/api/households/{HOUSEHOLD_ID}/invite")).status_code == 200
    r = await client.post(f"/api/households/{HOUSEHOLD_ID}/invite")
    assert r.status_code == 409 and "Revoke" in r.json()["detail"]


async def test_expired_invites_are_hidden_and_do_not_count(client, db_session):
    from datetime import datetime
    for i in range(10):
        db_session.add(HouseholdInvite(id=f"OLD{i}", household_id=HOUSEHOLD_ID, created_by=USER_ID,
                                       expires_at=datetime(2020, 1, 1)))
    await db_session.commit()
    assert (await client.get(f"/api/households/{HOUSEHOLD_ID}/invites")).json() == []
    assert (await client.post(f"/api/households/{HOUSEHOLD_ID}/invite")).status_code == 200
