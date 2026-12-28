"""Kluzo in shadow: connecting by request, telling it the facts, comparing.

Kluzo is played by the library's FakeKluzo, reached through Nesto's own client,
store and settings. Access is checked with real tokens (the ``authentik``
fixture), so the whole way from a request to the question is the real one.
"""
import asyncio
import hashlib
import json
import threading
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import kluzo_gate, token_auth
from app.config import settings
from app.database import get_db
from app.main import app
from app.models.household import Household, HouseholdMember
from app.models.kluzo_mismatch import KluzoMismatch
from app.models.notice import HouseholdNotice
from app.models.server_setting import ServerSetting
from app.models.user import User
from app.services import kluzo, server_settings
from app.vendor.kluzo_client.testing import FakeKluzo
from tests.conftest import HOUSEHOLD_ID, OTHER_HOUSEHOLD_ID, SIGN_IN_CLIENT, SIGN_IN_ISSUER, USER_ID

URL = "https://kluzo.example.com"
NESTO = "https://nesto.example.com"
MEMBER = "test-user-002"
HOME = f"nesto:household/{HOUSEHOLD_ID}"
OTHER = f"nesto:household/{OTHER_HOUSEHOLD_ID}"


@pytest.fixture
def extra_seed():
    def seed(session):
        session.add(User(id=MEMBER, email="two@example.com", display_name="Second"))
        session.add(HouseholdMember(household_id=HOUSEHOLD_ID, user_id=MEMBER, role="member"))
    return seed


class World:
    """A Kluzo, and what was sent to it."""

    def __init__(self):
        # Nesto's sign-in client is public, so the secret is one Kluzo makes itself
        self.fake = FakeKluzo(
            "nesto", enrolled=False, manifest={"app": "nesto", "name": "Nesto"}, public_client=True,
        )
        self.sent: list[httpx.Request] = []
        self.issuer = SIGN_IN_ISSUER
        self.client_id = SIGN_IN_CLIENT

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        response = self.fake._handle(request)
        if request.url.path.endswith("/collect") and response.status_code == 200:
            # FakeKluzo hands out its own sign-in; a real Kluzo names the one it took over
            body = response.json() | {"issuer": self.issuer, "client_id": self.client_id}
            return httpx.Response(200, json=body)
        return response

    @property
    def manifest(self) -> dict:
        posted = [r for r in self.sent if r.method == "POST" and r.url.path == "/v1/enrol/requests"]
        return json.loads(posted[-1].content)

    def decide(self, status: str, reason: str = "") -> None:
        self.fake._asked |= {"status": status, "reason": reason}


@pytest.fixture
async def world(db_session, monkeypatch):
    kluzo.reset()
    found = World()
    monkeypatch.setattr(kluzo, "transport", httpx.MockTransport(found.handle))
    monkeypatch.setattr(kluzo, "shadow_sync", True)
    monkeypatch.setattr(kluzo, "poll_seconds", 0.05)
    monkeypatch.setattr(kluzo, "sessions", async_sessionmaker(db_session.bind, expire_on_commit=False))
    monkeypatch.setattr(settings, "nesto_url", NESTO)
    yield found
    await asyncio.to_thread(kluzo.reset)


@pytest.fixture
async def door(db_session):
    """The app with only the database replaced: tokens are checked for real."""
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def as_(authentik):
    def headers(sub=USER_ID, **claims):
        return {"Authorization": f"Bearer {authentik.session(sub, **claims)}"}
    return headers


async def until(condition, what="it"):
    for _ in range(200):
        if condition():
            return
        await asyncio.sleep(0.02)
    raise AssertionError(f"{what} did not happen")


async def connect(door, headers, world, **body) -> dict:
    response = await door.put("/api/settings/kluzo/connection", headers=headers, json={"url": URL, **body})
    assert response.status_code == 200, response.text
    return response.json()


async def approve(world):
    world.decide("approved")
    await until(kluzo.connected, "the approval being collected")
    await kluzo.round()


async def shadowing(door, headers, world):
    """Connected, switched on, and Kluzo told."""
    await connect(door, headers, world)
    await approve(world)
    response = await door.put("/api/settings/kluzo/mode", headers=headers, json={"mode": "shadow"})
    assert response.status_code == 200
    await kluzo.round()
    assert not kluzo.settling()


async def status(door, headers) -> dict:
    response = await door.get("/api/settings/kluzo", headers=headers)
    assert response.status_code == 200
    return response.json()


def holds(world, principal: str, permission: str, resource: str) -> bool:
    return world.fake._holds(principal, permission, resource)


def grant_owner(world, user: str, resource: str) -> None:
    """A real Kluzo gives a registered owner every permission; the fake doesn't."""
    for permission in ("read", "write", "delete", "manage"):
        world.fake.grant(f"user:{user}", permission, resource)


# --- Connecting -----------------------------------------------------------------

async def test_nothing_is_sent_until_somebody_asks(door, as_, world):
    view = await status(door, as_())
    assert view["state"] == "not_connected" and view["mode"] == "off" and view["can_connect"]
    assert (await door.get(f"/api/households/{HOUSEHOLD_ID}/tasks", headers=as_())).status_code == 200
    await kluzo.round()
    assert world.sent == []


async def test_asking_shows_the_fingerprint_kluzo_shows(door, as_, world, db_session):
    view = await connect(door, as_(), world)
    assert view["state"] == "requested"
    # Worked out on Kluzo's side from what arrived
    post = next(r for r in world.sent if r.method == "POST")
    head = f"kluzo-fingerprint-v1\n{post.headers['Kluzo-Secret-Hash']}\n{post.headers['Kluzo-Poll-Hash']}\njson\n"
    digest = hashlib.sha256(head.encode() + post.content).hexdigest()
    assert view["fingerprint"] == "-".join(digest[i:i + 4] for i in range(0, 16, 4)).upper()

    manifest = world.manifest
    assert manifest["adopt_client_id"] == SIGN_IN_CLIENT
    assert manifest["redirect_uris"] == [f"{NESTO}/callback"]
    assert manifest["addresses"] == {"browser": NESTO, "mcp": f"{NESTO}/mcp"}

    await approve(world)
    view = await status(door, as_())
    assert view["state"] == "connected" and view["fingerprint"] is None and view["mode"] == "off"

    row = await db_session.get(ServerSetting, "kluzo_credentials")
    await db_session.refresh(row)
    assert "fake-secret" not in row.value and "client_secret" not in row.value  # sealed
    for path in ("/api/settings/kluzo", "/api/settings"):
        assert "fake-secret" not in (await door.get(path, headers=as_())).text
    # Sign-in is as it was, and switched off nothing more is said
    assert server_settings.saved("sign_in") is None
    before = len(world.sent)
    kluzo.changed()
    await kluzo.round()
    assert (await door.get(f"/api/households/{HOUSEHOLD_ID}/tasks", headers=as_())).status_code == 200
    assert (await door.post("/api/settings/kluzo/tell", headers=as_())).status_code == 409
    await asyncio.to_thread(kluzo.reset)  # nor after a restart
    await kluzo.round()
    assert (await door.get(f"/api/households/{HOUSEHOLD_ID}/tasks", headers=as_())).status_code == 200
    assert len(world.sent) == before


async def test_the_secret_of_a_public_client_stays_on_the_server(door, as_, world, caplog):
    caplog.set_level("DEBUG")
    await shadowing(door, as_(), world)
    kept = server_settings.saved("kluzo_credentials")
    assert kept["secret_for"] == "kluzo" and kept["client_secret"] == "fake-secret"
    # Read back from the database as after a restart: every key is still there
    await asyncio.to_thread(kluzo.reset)
    async with kluzo.sessions() as db:
        await server_settings.load(db)
    again = kluzo.client()
    assert again.secret_for == "kluzo" and again.oidc.client_secret is None

    for path in ("/api/sign-in", "/api/settings", "/api/settings/kluzo", "/api/auth/me/links",
                 "/api/auth/me/integrations", "/api/page-policy"):
        response = await door.get(path, headers=as_())
        assert response.status_code in (200, 204), path
        for hidden in ("fake-secret", "client_secret", "secret_for"):
            assert hidden not in response.text and hidden not in str(response.headers), path
    assert "fake-secret" not in caplog.text
    # Sign-in is what it was: no secret, the same provider and client
    assert server_settings.sign_in().client_id == SIGN_IN_CLIENT
    assert server_settings.saved("sign_in") is None
    assert {r.url.host for r in world.sent} == {"kluzo.example.com"}


async def test_a_rejection_is_shown_and_asking_again_is_a_new_request(door, as_, world):
    first = (await connect(door, as_(), world))["fingerprint"]
    world.decide("rejected", "Not today")
    await until(lambda: kluzo.client().state.value == "rejected", "the rejection")
    await kluzo.round()
    view = await status(door, as_())
    assert view["state"] == "rejected" and "Not today" in view["problem"]
    second = await connect(door, as_(), world)
    assert second["state"] == "requested" and second["fingerprint"] != first


async def test_asking_again_once_connected_needs_a_confirmation(door, as_, world):
    await connect(door, as_(), world)
    await approve(world)
    await door.delete("/api/settings/kluzo/connection", headers=as_())
    refused = await door.put("/api/settings/kluzo/connection", headers=as_(), json={"url": URL})
    assert refused.status_code == 409
    assert (await connect(door, as_(), world, again=True))["state"] == "requested"


async def test_another_address_forgets_what_belonged_to_the_first(door, as_, world):
    await connect(door, as_(), world)
    await approve(world)
    response = await door.put(
        "/api/settings/kluzo/connection", headers=as_(), json={"url": "https://other.example.com", "again": True},
    )
    assert response.status_code == 200
    assert response.json()["state"] in ("requested", "asking")
    assert not kluzo.connected()
    assert "client_secret" not in (server_settings.saved("kluzo_credentials") or {})


@pytest.mark.parametrize("field, value, said", [
    ("issuer", "https://elsewhere.example.com/", "another sign-in provider"),
    ("client_id", "another", "another client ID"),
])
async def test_an_answer_about_another_sign_in_is_refused(door, as_, world, field, value, said):
    setattr(world, field, value)
    await connect(door, as_(), world)
    world.decide("approved")
    await until(lambda: server_settings.saved("kluzo_problem"), "the refusal")
    view = await status(door, as_())
    assert view["state"] == "rejected" and said in view["problem"]
    assert server_settings.saved("kluzo_credentials") is None
    assert server_settings.sign_in().client_id == SIGN_IN_CLIENT


@pytest.mark.parametrize("url", ["kluzo:8170", "ftp://kluzo", "https://kluzo.example.com/path", "https://a@b.example"])
async def test_only_a_bare_web_address_is_taken(door, as_, world, url):
    response = await door.put("/api/settings/kluzo/connection", headers=as_(), json={"url": url})
    assert response.status_code == 400 and world.sent == []


async def test_nesto_needs_its_own_https_address(door, as_, world, monkeypatch):
    monkeypatch.setattr(settings, "nesto_url", "")
    monkeypatch.setattr(settings, "cors_origins", [])
    response = await door.put("/api/settings/kluzo/connection", headers=as_(), json={"url": URL})
    assert response.status_code == 409 and world.sent == []


async def test_only_the_first_households_owner_reaches_it(door, as_, world):
    calls = [(m, p) for m, p in token_auth.TOKEN_NEVER_ROUTES if "/kluzo" in p]
    assert len(calls) == 6
    for method, path in calls:
        body = {"url": URL} if path.endswith("connection") else {"mode": "shadow"}
        response = await door.request(method, path, headers=as_(MEMBER), json=body)
        assert response.status_code == 403, f"{method} {path}"
    assert world.sent == []


async def test_a_set_up_session_is_refused(door, world, monkeypatch):
    from app.services.setup_session import backup

    monkeypatch.setattr(settings, "oidc_issuer_url", "")
    monkeypatch.setattr(settings, "oidc_client_id", "")
    headers = {"Authorization": f"Bearer {backup.new_session()}"}
    assert (await door.get("/api/settings", headers=headers)).status_code == 200
    for method, path in token_auth.TOKEN_NEVER_ROUTES:
        if "/kluzo" not in path:
            continue
        body = {"url": URL} if path.endswith("connection") else {"mode": "off"}
        response = await door.request(method, path, headers=headers, json=body)
        assert response.status_code == 409, f"{method} {path}"


async def test_a_restart_keeps_the_request_and_its_fingerprint(door, as_, world):
    first = (await connect(door, as_(), world))["fingerprint"]
    await asyncio.to_thread(kluzo.reset)  # everything in memory is gone, the database is not
    await kluzo.round()
    await until(lambda: kluzo.client().fingerprint, "the request")
    assert (await status(door, as_()))["fingerprint"] == first


async def test_the_loop_finds_the_approval_and_tells_by_itself(door, as_, world, monkeypatch):
    monkeypatch.setattr(kluzo, "_DEBOUNCE_SECONDS", 0.01)
    monkeypatch.setattr(kluzo, "_ASKING_SECONDS", 0.05)
    monkeypatch.setattr(kluzo, "_IDLE_SECONDS", 0.05)
    loop = asyncio.create_task(kluzo.run())
    try:
        await connect(door, as_(), world)
        world.decide("approved")
        await until(kluzo.connected, "the approval being collected")
        await door.put("/api/settings/kluzo/mode", headers=as_(), json={"mode": "shadow"})
        await until(lambda: world.fake._members.get(f"group:nesto-household-{HOUSEHOLD_ID}"), "telling Kluzo")
    finally:
        loop.cancel()
        await asyncio.gather(loop, return_exceptions=True)


# --- Telling Kluzo ---------------------------------------------------------------

async def test_the_facts_are_told_and_follow_a_change(door, as_, world, db_session):
    await shadowing(door, as_(), world)
    group = f"group:nesto-household-{HOUSEHOLD_ID}"
    assert world.fake._members[group] == {f"user:{USER_ID}", f"user:{MEMBER}"}
    assert world.fake._managed[group] == f"Nesto household {HOUSEHOLD_ID}"
    assert world.fake._owned[HOME] == f"user:{USER_ID}"
    for permission in ("read", "write", "delete"):
        assert holds(world, f"user:{MEMBER}", permission, HOME)
        assert not holds(world, f"user:{MEMBER}", permission, OTHER)
    assert not holds(world, f"user:{MEMBER}", "manage", HOME)
    assert world.fake._members["group:nesto-administrators"] == {f"user:{USER_ID}"}
    assert holds(world, f"user:{USER_ID}", "administer", kluzo.INSTALLATION)
    # Ids and fixed words: no name, address or anything written leaves
    everything = b" ".join(r.content for r in world.sent).decode()
    for private in ("Test Home", "Test User", "Second", "example.com\"", "two@"):
        assert private not in everything.replace(NESTO, "").replace(SIGN_IN_ISSUER, "")

    removed = await door.delete(f"/api/households/{HOUSEHOLD_ID}/members/{MEMBER}", headers=as_())
    assert removed.status_code == 204 and kluzo.settling()
    await kluzo.round()
    assert world.fake._members[group] == {f"user:{USER_ID}"}
    assert not holds(world, f"user:{MEMBER}", "read", HOME)


async def test_kluzo_away_changes_nothing(door, as_, world):
    await shadowing(door, as_(), world)
    world.fake.down = True
    kluzo.changed()
    assert await kluzo.round() == 5  # tried again later
    assert (await door.get(f"/api/households/{HOUSEHOLD_ID}/tasks", headers=as_())).status_code == 200
    failed = await door.post("/api/settings/kluzo/tell", headers=as_())
    assert failed.status_code == 502


# --- Comparing --------------------------------------------------------------------

async def test_a_difference_is_noted_once_and_changes_no_answer(door, as_, world):
    url = f"/api/households/{HOUSEHOLD_ID}/tasks"
    without = await door.get(url, headers=as_(MEMBER))
    await shadowing(door, as_(), world)
    await door.delete("/api/settings/kluzo/mismatches", headers=as_())
    assert (await door.get(url, headers=as_(MEMBER))).status_code == 200
    assert (await status(door, as_()))["mismatches"]["total"] == 0

    for key, grant in list(world.fake._grants.items()):
        if grant[1] == "read":
            del world.fake._grants[key]
    world.fake._cache.invalidate()
    kluzo.client()._cache.invalidate()
    for _ in range(3):
        answer = await door.get(url, headers=as_(MEMBER))
        assert answer.status_code == without.status_code and answer.json() == without.json()
    view = await status(door, as_())
    found = [m for m in view["mismatches"]["items"] if m["user_id"] == MEMBER]
    assert len(found) == 1 and found[0]["count"] == 3
    assert found[0]["permission"] == "read" and found[0]["resource"] == HOME and found[0]["reason"] == "no_grant"
    assert found[0]["route"] == "GET /api/households/{household_id}/tasks"


def difference(user: str, permission: str, resource: str, route: str, count: int = 1) -> KluzoMismatch:
    now = datetime(2026, 12, 1, 12, 0)
    return KluzoMismatch(
        id=f"{user}-{permission}-{resource}-{route}", user_id=user, permission=permission, resource=resource,
        route=route, reason="no_grant", decision_id="d_1", count=count, first_at=now, last_at=now,
    )


async def test_your_own_household_is_listed_by_person(door, as_, world, db_session):
    route = "GET /api/households/{household_id}/tasks"
    db_session.add(difference(MEMBER, "read", HOME, route, count=4))
    db_session.add(difference(USER_ID, "administer", kluzo.INSTALLATION, "GET /api/settings"))
    await db_session.commit()
    found = (await status(door, as_()))["mismatches"]
    assert found["total"] == found["own_total"] == 2 and found["others"] == []
    line = next(i for i in found["items"] if i["resource"] == HOME)
    assert line == {
        "user_id": MEMBER, "permission": "read", "resource": HOME, "route": route,
        "reason": "no_grant", "count": 4, "last_at": "2026-12-01T12:00:00+00:00",
    }


async def test_of_other_households_only_numbers_are_shown(door, as_, world, db_session):
    route = "GET /api/households/{household_id}/tasks"
    third = "test-household-003"
    for user, resource in (
        ("stranger-one", OTHER), ("stranger-two", OTHER), ("stranger-three", f"nesto:household/{third}"),
    ):
        db_session.add(difference(user, "read", resource, route, count=7))
    db_session.add(difference("stranger-one", "write", OTHER, "POST /api/households/{household_id}/tasks"))
    db_session.add(difference(MEMBER, "read", HOME, route))
    await db_session.commit()

    response = await door.get("/api/settings/kluzo", headers=as_())
    found = response.json()["mismatches"]
    assert found["total"] == 5 and found["own_total"] == 1
    assert [i["user_id"] for i in found["items"]] == [MEMBER]
    assert found["others"] == [
        {"permission": "read", "route": route, "count": 3},
        {"permission": "write", "route": "POST /api/households/{household_id}/tasks", "count": 1},
    ]
    for hidden in ("stranger", OTHER_HOUSEHOLD_ID, third, "Other Home"):
        assert hidden not in response.text
    # Every other answer of the card is made the same way
    for method, path, body in (
        ("PUT", "/api/settings/kluzo/connection", {"url": URL}),
        ("DELETE", "/api/settings/kluzo/mismatches", None),
    ):
        answer = await door.request(method, path, headers=as_(), json=body)
        assert answer.status_code == 200 and "stranger" not in answer.text and OTHER_HOUSEHOLD_ID not in answer.text


async def test_what_nesto_refuses_is_not_asked(door, as_, world):
    await shadowing(door, as_(), world)
    before = len(world.sent)
    assert (await door.get(f"/api/households/{OTHER_HOUSEHOLD_ID}/tasks", headers=as_(MEMBER))).status_code == 404
    assert (await door.post(f"/api/households/{HOUSEHOLD_ID}/owner", headers=as_(MEMBER), json={"user_id": MEMBER})).status_code == 403
    assert len(world.sent) == before


async def test_using_the_owners_power_asks_for_manage(door, as_, world, db_session):
    db_session.add(HouseholdNotice(id="note", household_id=HOUSEHOLD_ID, author_id=MEMBER, content="x"))
    await db_session.commit()
    await shadowing(door, as_(), world)
    assert (await door.delete(f"/api/households/{HOUSEHOLD_ID}/notices/note", headers=as_())).status_code == 204
    asked = [json.loads(r.content) for r in world.sent if r.url.path == "/v1/check"]
    assert asked[-1]["permission"] == "manage" and asked[-1]["subject"] == {"external_id": USER_ID}
    assert asked[-1]["resource"] == HOME


async def test_an_access_token_is_compared_as_its_person(door, as_, world, authentik, db_session):
    server_settings._saved["tokens"] = {
        "issuer": "https://auth.example.com/application/o/nesto-celeste/", "client_id": "nesto-celeste",
        "read_groups": ["household"], "write_groups": [],
    }
    await shadowing(door, as_(), world)
    headers = {"Authorization": f"Bearer {authentik.token(MEMBER)}"}
    assert (await door.get(f"/api/households/{HOUSEHOLD_ID}/tasks", headers=headers)).status_code == 200
    asked = [json.loads(r.content) for r in world.sent if r.url.path == "/v1/check"]
    assert asked[-1]["subject"] == {"external_id": MEMBER} and "token" not in asked[-1]


async def test_asking_never_waits_for_kluzo(door, as_, world, monkeypatch):
    monkeypatch.setattr(kluzo, "shadow_sync", False)
    await shadowing(door, as_(), world)
    release = threading.Event()
    answer = world.fake._handle

    def slow(request):
        if request.url.path == "/v1/check":
            release.wait(5)
        return answer(request)

    monkeypatch.setattr(world.fake, "_handle", slow)
    try:
        response = await asyncio.wait_for(door.get(f"/api/households/{HOUSEHOLD_ID}/tasks", headers=as_(MEMBER)), 2)
        assert response.status_code == 200
    finally:
        release.set()
    assert await asyncio.to_thread(kluzo.client().flush, 5)


# --- Every route is a decision about Kluzo too -------------------------------------

def _routes():
    return {
        (method, route.path): route for route in app.routes if route.path != "/openapi.json"
        for method in getattr(route, "methods", ()) - {"HEAD", "OPTIONS"}
    }


def _depends_on(dependant, names) -> bool:
    return any(
        getattr(d.call, "__name__", "") in names or _depends_on(d, names) for d in dependant.dependencies
    )


def test_every_route_is_on_exactly_one_list():
    every = set(_routes())
    assert not set(kluzo_gate.CHECKS) & set(kluzo_gate.NOT_ASKED)
    missing = every - set(kluzo_gate.CHECKS) - set(kluzo_gate.NOT_ASKED)
    assert not missing, f"Put these on CHECKS or NOT_ASKED in app/kluzo_gate.py: {sorted(missing)}"
    assert not (set(kluzo_gate.CHECKS) | set(kluzo_gate.NOT_ASKED)) - every


def test_every_household_route_is_checked_but_two():
    unchecked = {(m, p) for m, p in _routes() if "{household_id}" in p and (m, p) not in kluzo_gate.CHECKS}
    assert unchecked == {("POST", "/api/households/{household_id}/leave")}


def test_every_checked_route_says_who_is_asking():
    """The question is only asked when the request names a person."""
    routes = _routes()
    for key in kluzo_gate.CHECKS:
        if key == ("GET", "/api/calendar/feed/{token}.ics"):  # says so itself, see below
            continue
        assert _depends_on(routes[key].dependant, {"get_current_user_id", "settings_actor"}), key


async def test_the_calendar_feed_is_asked_for_its_member(door, as_, world, db_session):
    member = await db_session.get(HouseholdMember, (HOUSEHOLD_ID, MEMBER))
    member.feed_token = "feed-secret"
    await db_session.commit()
    await shadowing(door, as_(), world)
    assert (await door.get("/api/calendar/feed/feed-secret.ics")).status_code == 200
    asked = json.loads([r for r in world.sent if r.url.path == "/v1/check"][-1].content)
    assert asked["subject"] == {"external_id": MEMBER} and asked["resource"] == HOME
    assert b"feed-secret" not in b" ".join(r.content for r in world.sent)


def test_the_vendored_client_is_unchanged():
    folder = Path(__file__).resolve().parents[1] / "app" / "vendor" / "kluzo_client"
    version = json.loads((folder / "VERSION.json").read_text())
    files = {p.name for p in folder.glob("*.py")}
    assert files == set(version["files"])
    for name, digest in version["files"].items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest, name


# --- An administrator by Kluzo ------------------------------------------------------

async def _may(door, headers) -> tuple[bool, bool, int]:
    found = (await door.get("/api/auth/me/integrations", headers=headers)).json()
    return found["admin"], found["sets_access"], (await door.get("/api/settings", headers=headers)).status_code


async def test_kluzo_makes_someone_an_administrator(door, as_, world):
    await shadowing(door, as_(), world)
    member = as_(MEMBER)
    assert await _may(door, member) == (False, False, 403)
    world.fake._grants["by-hand"] = (f"user:{MEMBER}", "administer", kluzo.INSTALLATION)
    kluzo.client()._cache.invalidate()
    world.sent.clear()
    # To know what to show, it is only listed: Kluzo logs a decision for every check.
    assert (await door.get("/api/auth/me/integrations", headers=member)).json()["admin"] is True
    assert not [r for r in world.sent if r.url.path.startswith("/v1/check")]
    assert await _may(door, member) == (True, False, 200)
    assert [r for r in world.sent if r.url.path.startswith("/v1/check")]
    saved = await door.put("/api/settings/digests", headers=member, json={"daily_hour": 7, "weekly_hour": 8})
    assert saved.status_code == 200

    # What decides who gets in is not theirs.
    for method, path, body in (
        ("PUT", "sign-in", {"issuer": "https://mine.example.com", "client_id": "x", "public_url": NESTO}),
        ("DELETE", "sign-in", None), ("DELETE", "tokens", None),
        ("PUT", "tokens", {"issuer": "https://mine.example.com", "client_id": "x", "read_groups": [], "write_groups": []}),
        ("GET", "kluzo", None), ("PUT", "kluzo/connection", {"url": "https://mine.example.com", "again": True}),
        ("DELETE", "kluzo/connection", None), ("PUT", "kluzo/mode", {"mode": "off"}),
        ("POST", "kluzo/tell", None), ("DELETE", "kluzo/mismatches", None),
    ):
        refused = await door.request(method, f"/api/settings/{path}", headers=member, json=body)
        assert refused.status_code == 403 and "Kluzo made you" in refused.text, path
    # Kluzo is told who Nesto itself names, and no one else.
    kluzo.changed()
    await kluzo.tell()
    assert world.fake._members["group:nesto-administrators"] == {f"user:{USER_ID}"}
    assert await _may(door, as_()) == (True, True, 200)


async def test_no_clear_yes_makes_nobody_an_administrator(door, as_, world, monkeypatch):
    await shadowing(door, as_(), world)
    world.fake._grants["by-hand"] = (f"user:{MEMBER}", "administer", kluzo.INSTALLATION)
    kluzo.client()._cache.invalidate()
    member, no = as_(MEMBER), (False, False, 403)
    with monkeypatch.context() as off:
        off.setattr(kluzo, "active", lambda: False)
        assert await _may(door, member) == no

    def away(*args, **kwargs):
        raise kluzo.KluzoError("away", code="kluzo_unavailable")

    monkeypatch.setattr(kluzo.client(), "permissions", away)
    assert await _may(door, member) == no
    # Whoever Nesto names is one, whatever Kluzo says.
    assert await _may(door, as_()) == (True, True, 200)
