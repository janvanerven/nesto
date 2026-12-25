"""Access tokens: closed until Settings says otherwise, and then two lists.

A person signed in may do what they always could. A token for the provider
for access tokens reads what is on ``TOKEN_READ_ROUTES`` and, with the second
group, changes what is on ``TOKEN_WRITE_ROUTES``. Nothing else, including
routes added later: the first test fails on a route that is on no list.
"""
import logging
import re
import time
import uuid

import httpx
import pytest
from sqlalchemy import select

from app import token_auth
from app.main import app
from app.models.user import User
from app.routers import server_settings as settings_routes
from app.services import server_settings
from app.token_auth import (
    MCP_ROUTES, OPEN_ROUTES, SESSION_ONLY_ROUTES, TOKEN_NEVER_ROUTES, TOKEN_READ_ROUTES, TOKEN_WRITE_ROUTES,
)
from tests.conftest import (
    HOUSEHOLD_ID, READ_GROUP, SIGN_IN_CLIENT, SIGN_IN_ISSUER, TOKEN_CLIENT, TOKEN_ISSUER, USER_ID, bearer,
)

H = f"/api/households/{HOUSEHOLD_ID}"
LISTS = (TOKEN_READ_ROUTES, TOKEN_WRITE_ROUTES, TOKEN_NEVER_ROUTES, SESSION_ONLY_ROUTES, OPEN_ROUTES, MCP_ROUTES)


def routes() -> set[tuple[str, str]]:
    return {(method, route.path) for route in app.routes if route.path != "/openapi.json"
            for method in getattr(route, "methods", ()) - {"HEAD", "OPTIONS"}}


def address(path: str) -> str:
    url = path.replace("{household_id}", HOUSEHOLD_ID)
    return re.sub(r"\{[^}]+\}", "x", url)


# --- The lists ----------------------------------------------------------------------

def test_every_route_is_on_exactly_one_list():
    """Adding a route is a decision about tokens too: until it is on a list, this fails."""
    listed = [route for routes_ in LISTS for route in routes_]
    assert routes() - set(listed) == set(), "a route is on no list in app/token_auth.py"
    assert set(listed) - routes() == set(), "a list names a route that is not there"
    assert len(listed) == len(set(listed)), "a route is on two lists"


# What a token never does, by the look of the route: Céleste's contract. A route of this
# kind that comes within a token's reach fails here, whatever list it was put on.
_NEVER = re.compile(
    r"/documents(/|$)|^/api/settings|^/api/sign-in|/sekura|/invite|/members/|/owner$|/leave$|/join$|^/api/households$"
    r"|/export|feed-token|/connections|push-subscription|/assistant/|/recipes/extract$|test-digest|/exclude$|/complete$")


def test_a_token_never_deletes_shares_or_touches_members_keys_and_settings():
    for method, path in routes() - OPEN_ROUTES - MCP_ROUTES:
        never = method == "DELETE" or (_NEVER.search(path) is not None and (method, path) != ("GET", "/api/households"))
        if never:
            assert (method, path) in TOKEN_NEVER_ROUTES, f"{method} {path} must be on TOKEN_NEVER_ROUTES"
    assert not TOKEN_NEVER_ROUTES & (TOKEN_READ_ROUTES | TOKEN_WRITE_ROUTES)
    assert all(method == "GET" for method, _ in TOKEN_READ_ROUTES)
    assert not any(method in ("DELETE", "PUT") for method, _ in TOKEN_WRITE_ROUTES)


def test_what_celeste_asked_for_before_the_lists_is_on_them():
    """Her two lists as they were on 25 December 2026 (backend/celeste/nesto.py). She asked the API then."""
    h = "/api/households/{household_id}"
    read = {"/api/households", f"{h}/search", f"{h}/tasks", f"{h}/events", f"{h}/external-events", f"{h}/lists",
            f"{h}/lists/{{list_id}}/items", f"{h}/notices", f"{h}/meals", f"{h}/contacts", f"{h}/members"}
    changed = {("POST", f"{h}/tasks"), ("POST", f"{h}/events"), ("POST", f"{h}/lists"),
               ("POST", f"{h}/lists/{{list_id}}/items"), ("POST", f"{h}/birthdays"), ("POST", f"{h}/contacts/people"),
               ("POST", f"{h}/contacts/addresses"), ("PATCH", f"{h}/contacts/people/{{person_id}}"),
               ("PATCH", f"{h}/contacts/addresses/{{address_id}}")}
    assert {("GET", path) for path in read} <= TOKEN_READ_ROUTES
    assert changed <= TOKEN_WRITE_ROUTES


# --- Off until Settings says so --------------------------------------------------------

async def test_no_token_is_accepted_until_a_group_is_named(door, authentik):
    assert not server_settings.tokens().ready
    for credentials in (authentik.token(), authentik.writer()):
        assert (await door.get("/api/households", headers=bearer(credentials))).status_code == 401
        assert (await door.post("/mcp/", headers=bearer(credentials), json={})).status_code == 401
    # A provider without a group that may read is as good as none
    server_settings._saved["tokens"] = {"issuer": TOKEN_ISSUER, "client_id": TOKEN_CLIENT, "read_groups": []}
    assert (await door.get("/api/households", headers=bearer(authentik.token()))).status_code == 401


async def test_someone_signed_in_may_do_what_they_always_could(door, authentik, tokens_on):
    signed_in = bearer(authentik.session())
    assert [h["id"] for h in (await door.get("/api/households", headers=signed_in)).json()] == [HOUSEHOLD_ID]
    made = await door.post(f"{H}/tasks", headers=signed_in, json={"title": "Bins"})
    assert made.status_code == 201
    # Not on any token list, and a delete: still theirs
    assert (await door.patch(f"{H}/tasks/{made.json()['id']}", headers=signed_in, json={"title": "Glass"})).status_code == 200
    assert (await door.delete(f"{H}/tasks/{made.json()['id']}", headers=signed_in)).status_code == 204
    assert (await door.get("/api/auth/me", headers=signed_in)).status_code == 200


async def test_the_sign_in_provider_can_never_be_the_one_for_tokens(door, authentik):
    """Saved that way by hand, the path stays off: such a token would be a person signed in."""
    server_settings._saved["tokens"] = {"issuer": SIGN_IN_ISSUER, "client_id": SIGN_IN_CLIENT, "read_groups": [READ_GROUP]}
    assert not server_settings.tokens().ready
    assert not token_auth.meant_for_tokens({"iss": SIGN_IN_ISSUER, "aud": SIGN_IN_CLIENT})


# --- On: two lists ---------------------------------------------------------------------

async def test_a_token_reads_what_is_on_the_read_list_and_nothing_else(door, authentik, tokens_on):
    reader = bearer(authentik.token())
    assert [h["id"] for h in (await door.get("/api/households", headers=reader)).json()] == [HOUSEHOLD_ID]
    tried = 0
    for method, path in sorted(routes() - OPEN_ROUTES - MCP_ROUTES):
        response = await door.request(method, address(path), headers=reader, json={})
        if (method, path) in TOKEN_READ_ROUTES:
            assert response.status_code not in (401, 403), f"{method} {path} answered {response.status_code}"
        else:
            assert response.status_code == 403, f"{method} {path} answered {response.status_code}"
            assert response.json()["code"] == ("forbidden_read" if method == "GET" else "forbidden_change")
        tried += 1
    assert tried > 100  # the whole app, not a handful


async def test_changing_takes_the_second_group_and_only_what_is_on_the_change_list(door, authentik, tokens_on):
    reader, writer = bearer(authentik.token()), bearer(authentik.writer())
    for method, path in sorted(TOKEN_WRITE_ROUTES):
        refused = await door.request(method, address(path), headers=reader, json={})
        assert refused.status_code == 403 and refused.json() == {
            "detail": "This access token may only read", "code": "forbidden_change"}
        assert (await door.request(method, address(path), headers=writer, json={})).status_code not in (401, 403)
    for method, path in sorted(TOKEN_NEVER_ROUTES | SESSION_ONLY_ROUTES):
        response = await door.request(method, address(path), headers=writer, json={})
        assert response.status_code == 403, f"{method} {path} answered {response.status_code}"
    assert (await door.post(f"{H}/tasks", headers=writer, json={"title": "Bins"})).status_code == 201
    assert len((await door.get(f"{H}/tasks", headers=reader)).json()) == 1


async def test_who_gets_in_is_the_group_in_the_token(door, authentik, tokens_on):
    for credentials in (authentik.token(groups=()), authentik.token(groups=("others",)),
                        authentik.token(groups=("household-changes",)), authentik.make(
                            TOKEN_ISSUER, TOKEN_CLIENT, USER_ID, {})):
        response = await door.get("/api/households", headers=bearer(credentials))
        assert response.status_code == 403 and response.json() == {"detail": "Access denied", "code": "forbidden_read"}


async def test_a_token_that_does_not_check_out_is_refused(door, authentik, tokens_on):
    wrong = [
        # Signed by the provider people sign in with, but saying it is from the other one
        authentik.make(TOKEN_ISSUER, TOKEN_CLIENT, USER_ID, {"groups": [READ_GROUP]}, signed_by=SIGN_IN_ISSUER),
        # From the right provider, for another audience
        authentik.make(TOKEN_ISSUER, "kesto", USER_ID, {"groups": [READ_GROUP]}),
        # Expired
        authentik.token(exp=int(time.time()) - 60),
        "not-a-token",
    ]
    for credentials in wrong:
        assert (await door.get("/api/households", headers=bearer(credentials))).status_code == 401
        assert (await door.post("/mcp/", headers=bearer(credentials), json={})).status_code == 401


async def test_a_token_made_for_another_party_is_nobody_signed_in(door, authentik, tokens_on):
    """On the provider people sign in with, a token that says another service acts with it gets nothing."""
    for claims in ({"act": {"sub": "celeste"}}, {"azp": "celeste"}):
        response = await door.get("/api/households", headers=bearer(authentik.session(**claims)))
        assert response.status_code == 403 and response.json()["code"] == "forbidden_read"
        assert (await door.delete(f"{H}/tasks/x", headers=bearer(authentik.session(**claims)))).status_code == 403
    # The app in the browser is its own party
    assert (await door.get("/api/households", headers=bearer(authentik.session(azp=SIGN_IN_CLIENT)))).status_code == 200


async def test_a_token_sees_what_its_person_sees(door, authentik, tokens_on, db_session):
    stranger = bearer(authentik.writer(sub="someone-new"))
    assert (await door.get("/api/households", headers=stranger)).json() == []
    for response in (await door.get(f"{H}/tasks", headers=stranger),
                     await door.post(f"{H}/tasks", headers=stranger, json={"title": "Theirs"})):
        assert response.status_code == 404 and response.json()["code"] == "not_found"
    # And made nobody known here by asking
    assert (await db_session.execute(select(User).where(User.id == "someone-new"))).scalar_one_or_none() is None


async def test_reading_with_a_token_leaves_no_trace(door, authentik, tokens_on, db_session):
    before = await db_session.get(User, USER_ID)
    email, name, seen = before.email, before.display_name, before.last_login
    claims = {"email": "other@example.com", "name": "Someone Else"}
    assert (await door.get(f"{H}/tasks", headers=bearer(authentik.token(**claims)))).status_code == 200
    await db_session.refresh(before)
    assert (before.email, before.display_name, before.last_login) == (email, name, seen)


async def test_a_token_adds_no_link_to_a_list(door, authentik, tokens_on):
    writer = bearer(authentik.writer())
    list_id = (await door.post(f"{H}/lists", headers=writer, json={"name": "Shop"})).json()["id"]
    body = {"items": [{"name": "Flour"}], "recipe": {"url": "https://example.com/cake", "title": "Cake"}}
    refused = await door.post(f"{H}/lists/{list_id}/items/bulk", headers=writer, json=body)
    assert refused.status_code == 403 and refused.json()["code"] == "forbidden_change"
    assert (await door.post(f"{H}/lists/{list_id}/items/bulk", headers=bearer(authentik.session()), json=body)).status_code == 201


async def test_a_token_names_who_asked(door, authentik, tokens_on, caplog, monkeypatch):
    # A migration test that ran earlier switches off the loggers that were there (alembic's fileConfig)
    monkeypatch.setattr(logging.getLogger("app.services.asked"), "disabled", False)
    writer = bearer(authentik.writer(act={"sub": "celeste"}))
    body = {"id": str(uuid.uuid4()), "title": "Bins", "request_id": str(uuid.uuid4())}
    with caplog.at_level("INFO"):
        assert (await door.post(f"{H}/tasks", headers=writer, json=body)).status_code == 200
    assert "asked by celeste" in caplog.text and "Bins" not in caplog.text


# --- Settings ---------------------------------------------------------------------------

@pytest.fixture
def provider(monkeypatch):
    def handle(request: httpx.Request) -> httpx.Response:
        issuer = str(request.url).removesuffix(".well-known/openid-configuration")
        return httpx.Response(200, json={"issuer": issuer, "jwks_uri": "https://auth.example.com/jwks"})

    monkeypatch.setattr(settings_routes, "discovery_transport", httpx.MockTransport(handle))


async def test_settings_name_the_provider_and_the_two_groups(client, provider):
    assert (await client.get("/api/settings")).json()["tokens"] == {
        "issuer": "", "client_id": "", "read_groups": [], "write_groups": [], "on": False}
    saved = await client.put("/api/settings/tokens", json={
        "issuer": TOKEN_ISSUER, "client_id": TOKEN_CLIENT, "read_groups": "household, family\nhousehold", "write_groups": ""})
    assert saved.status_code == 200
    assert saved.json()["tokens"] == {"issuer": TOKEN_ISSUER, "client_id": TOKEN_CLIENT,
                                      "read_groups": ["household", "family"], "write_groups": [], "on": True}
    api = server_settings.tokens()
    assert api.ready and api.read_groups == ("household", "family") and api.write_groups == ()
    assert (await client.delete("/api/settings/tokens")).json()["tokens"]["on"] is False
    assert not server_settings.tokens().ready


async def test_settings_refuse_what_would_open_everything(client, provider):
    body = {"issuer": TOKEN_ISSUER, "client_id": TOKEN_CLIENT, "read_groups": "household"}
    own = await client.put("/api/settings/tokens", json={**body, "issuer": SIGN_IN_ISSUER, "client_id": SIGN_IN_CLIENT})
    assert own.status_code == 400 and "people sign in with" in own.json()["detail"]
    nobody = await client.put("/api/settings/tokens", json={**body, "read_groups": " "})
    assert nobody.status_code == 400 and "at least one group" in nobody.json()["detail"]
    assert (await client.put("/api/settings/tokens", json={**body, "client_id": ""})).status_code == 400
    assert not server_settings.tokens().ready
