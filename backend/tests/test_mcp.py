"""``/mcp``: the two token lists again, spoken as Céleste speaks MCP.

The client below sends what her ``mcp_client.py`` sends: one short session for
each call, to ``/mcp/``, with the person's token and nothing else.
"""
import json
import uuid

import pytest

from app import mcp_server
from app.services import server_settings
from app.token_auth import MCP_ROUTES, TOKEN_READ_ROUTES, TOKEN_WRITE_ROUTES
from tests.conftest import HOUSEHOLD_ID, READ_GROUP, TOKEN_CLIENT, TOKEN_ISSUER, bearer

H = f"/api/households/{HOUSEHOLD_ID}"
READING = {"list_households", "list_members", "search", "list_reminders", "list_events", "list_external_events",
           "list_lists", "list_items", "list_notices", "list_meals", "list_contacts", "list_birthdays"}
CHANGING = {"add_reminder", "add_event", "add_list", "add_list_item", "add_list_items", "add_birthday",
            "add_person", "add_address", "change_person", "change_address"}
THREE = {"dry_run", "request_id", "expect"}


def new_id() -> str:
    return str(uuid.uuid4())


class Mcp:
    """One session per call, as Céleste makes them."""

    def __init__(self, door, credentials: str, at: str = "/mcp/"):
        self.raw, self.at = door, at
        self.headers = {**bearer(credentials), "Accept": "application/json, text/event-stream"}

    def post(self, message: dict):
        return self.raw.post(self.at, json={"jsonrpc": "2.0", **message}, headers=self.headers)

    async def ask(self, method: str, params: dict | None = None) -> dict:
        started = await self.post({"id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "celeste", "version": "0.1.0"}}})
        assert started.status_code == 200, started.text
        assert "mcp-session-id" not in started.headers  # nothing is kept between requests
        assert (await self.post({"method": "notifications/initialized"})).status_code == 202
        answer = await self.post({"id": 2, "method": method, "params": params or {}})
        assert answer.status_code == 200, answer.text
        return answer.json()["result"]

    async def tools(self) -> dict[str, dict]:
        return {tool["name"]: tool for tool in (await self.ask("tools/list"))["tools"]}

    async def result(self, tool: str, /, **arguments) -> dict:
        return await self.ask("tools/call", {"name": tool, "arguments": arguments})

    async def call(self, tool: str, /, **arguments):
        """What the tool gave, as her ``_value`` reads it."""
        result = await self.result(tool, **arguments)
        assert not result.get("isError"), result
        said = result["structuredContent"]
        return said["result"] if set(said) == {"result"} else said

    async def refused(self, tool: str, /, **arguments) -> dict:
        result = await self.result(tool, **arguments)
        assert result["isError"] is True and result["content"][0]["text"], result
        return {**result["structuredContent"], "text": result["content"][0]["text"]}


@pytest.fixture
def reader(door, authentik, tokens_on):
    return Mcp(door, authentik.token())


@pytest.fixture
def celeste(door, authentik, tokens_on):
    return Mcp(door, authentik.writer(act={"sub": "celeste"}))


# --- The way in -------------------------------------------------------------------------

def test_the_tools_are_the_two_lists_and_nothing_else():
    """A route on a list has a tool, and a tool asks a route on a list: MCP opens nothing of its own."""
    assert {tool.route for tool in mcp_server.TOOLS if tool.reads} == TOKEN_READ_ROUTES
    assert {tool.route for tool in mcp_server.TOOLS if not tool.reads} == TOKEN_WRITE_ROUTES
    assert len({tool.route for tool in mcp_server.TOOLS}) == len(mcp_server.TOOLS) == len(TOKEN_READ_ROUTES | TOKEN_WRITE_ROUTES)
    assert {tool.name for tool in mcp_server.TOOLS if tool.reads} == READING
    assert {tool.name for tool in mcp_server.TOOLS if not tool.reads} == CHANGING


async def test_it_answers_with_and_without_the_slash_and_only_a_post(door, authentik, tokens_on):
    for at in ("/mcp", "/mcp/"):
        assert ("POST", at) in MCP_ROUTES
        assert [h["id"] for h in await Mcp(door, authentik.token(), at).call("list_households")] == [HOUSEHOLD_ID]
        assert (await door.get(at, headers=bearer(authentik.token()))).status_code == 405
        assert (await door.delete(at, headers=bearer(authentik.token()))).status_code == 405


async def test_only_an_access_token_gets_in(door, authentik, tokens_on):
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    nothing = await door.post("/mcp", json=hello)
    assert nothing.status_code == 401 and nothing.headers["www-authenticate"] == "Bearer"
    assert (await door.post("/mcp", json=hello, headers=bearer("nonsense"))).status_code == 401
    # Someone signed in is nothing here: this door is for access tokens
    assert (await door.post("/mcp", json=hello, headers=bearer(authentik.session()))).status_code == 401
    outside = await door.post("/mcp", json=hello, headers=bearer(authentik.token(groups=("others",))))
    assert outside.status_code == 403 and outside.json() == {"detail": "Access denied", "code": "forbidden_read"}


async def test_it_is_off_until_settings_name_a_provider_and_a_group(door, authentik):
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    assert (await door.post("/mcp", json=hello, headers=bearer(authentik.writer()))).status_code == 401
    assert (await door.post("/mcp", json=hello, headers=bearer(authentik.session()))).status_code == 401


async def test_a_token_is_shown_only_what_it_may_call(reader, celeste):
    shown = await reader.tools()
    assert set(shown) == READING
    assert all(tool["annotations"]["readOnlyHint"] is True for tool in shown.values())
    more = await celeste.tools()
    assert set(more) == READING | CHANGING
    for name in CHANGING:
        assert more[name]["annotations"]["readOnlyHint"] is False
        # She sends dry_run, request_id and expect only to a tool whose own schema names them
        assert THREE <= set(more[name]["inputSchema"]["properties"])
    assert not any(THREE & set(shown[name]["inputSchema"]["properties"]) for name in READING)
    # The group counts as it is now, at every request
    server_settings._saved["tokens"] = {"issuer": TOKEN_ISSUER, "client_id": TOKEN_CLIENT, "read_groups": [READ_GROUP]}
    assert set(await celeste.tools()) == READING


# --- Reading ----------------------------------------------------------------------------

async def test_reading_gives_what_the_api_gives(reader, celeste, door, authentik):
    signed_in = bearer(authentik.session())
    list_id = (await door.post(f"{H}/lists", headers=signed_in, json={"name": "Shop"})).json()["id"]
    await door.post(f"{H}/lists/{list_id}/items", headers=signed_in, json={"name": "Flour", "quantity": "1 kg"})
    await door.post(f"{H}/tasks", headers=signed_in, json={"title": "Bins"})
    await door.post(f"{H}/events", headers=signed_in, json={
        "title": "Dinner", "start_time": "2027-03-01T19:00:00", "end_time": "2027-03-01T21:00:00"})
    await door.post(f"{H}/birthdays", headers=signed_in, json={"person_name": "Oma", "birth_day": 3, "birth_month": 5})
    await door.post(f"{H}/notices", headers=signed_in, json={"content": "Plumber on Friday"})

    async def get(path, **params):
        return (await door.get(path, headers=bearer(authentik.token()), params=params)).json()

    in_h, period = {"household_id": HOUSEHOLD_ID}, {"start": "2027-03-01", "end": "2027-03-31"}
    assert await reader.call("list_households") == await get("/api/households")
    assert await reader.call("list_members", **in_h) == await get(f"{H}/members")
    assert await reader.call("list_lists", **in_h, status="active") == await get(f"{H}/lists", status="active")
    assert [i["name"] for i in await reader.call("list_items", **in_h, list_id=list_id)] == ["Flour"]
    assert [e["title"] for e in await reader.call("list_events", **in_h, **period)] == ["Dinner"]
    assert await reader.call("list_external_events", **in_h, **period) == await get(f"{H}/external-events", **period)
    assert await reader.call("list_meals", **in_h, **period) == await get(f"{H}/meals", **period)
    assert await reader.call("list_contacts", **in_h) == await get(f"{H}/contacts")
    assert [b["person_name"] for b in await reader.call("list_birthdays", **in_h)] == ["Oma"]
    assert await reader.call("search", **in_h, q="flour") == await get(f"{H}/search", q="flour")
    # Where a limit cuts a list off, the answer says whether there is more
    assert await reader.call("list_reminders", **in_h) == {"result": await get(f"{H}/tasks"), "more": False}
    assert [n["content"] for n in (await reader.call("list_notices", **in_h))["result"]] == ["Plumber on Friday"]
    await door.post(f"{H}/tasks", headers=signed_in, json={"title": "Glass"})
    first = await reader.call("list_reminders", **in_h, limit=1)
    assert len(first["result"]) == 1 and first["more"] is True
    rest = await reader.call("list_reminders", **in_h, limit=1, offset=1)
    assert len(rest["result"]) == 1 and rest["more"] is False and rest["result"] != first["result"]
    # The text says the same, for a client that reads no structured content
    result = await reader.result("list_households")
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    # Every id is a text
    assert all(isinstance(h["id"], str) for h in await reader.call("list_households"))


async def test_an_error_says_what_it_is(reader, celeste):
    in_h = {"household_id": HOUSEHOLD_ID}
    assert await reader.refused("list_items", **in_h, list_id="nope") == {
        "code": "not_found", "status": 404, "text": "Shopping list not found"}
    assert await reader.refused("list_reminders", household_id="someone-elses") == {
        "code": "not_found", "status": 404, "text": "Household not found"}
    wrong = await reader.refused("list_events", **in_h, start="2027-03-01")
    assert wrong["code"] == "invalid" and wrong["status"] == 422 and "end" in wrong["text"]
    # Nothing but what the schema names goes into a path or a question
    assert (await reader.refused("list_items", **in_h, list_id="../../tasks"))["code"] == "invalid"
    assert (await reader.refused("list_lists", **in_h, limit=5))["text"] == "list_lists takes no limit."
    assert (await reader.refused("list_documents", **in_h))["code"] == "not_found"
    # The lists hold for a tool that was not shown: the API judges the token again
    assert await reader.refused("add_reminder", **in_h, id=new_id(), title="Bins") == {
        "code": "forbidden_change", "status": 403, "text": "This access token may only read"}
    assert await reader.call("list_reminders", **in_h) == {"result": [], "more": False}
    bad = await celeste.refused("add_reminder", **in_h, id=new_id(), title="", request_id=new_id())
    assert bad["code"] == "invalid" and bad["text"].startswith("title")
    assert (await celeste.refused("add_reminder", **in_h, title="Bins", recipe={}))["text"] == "add_reminder takes no recipe."


# --- Changing ---------------------------------------------------------------------------

async def test_a_card_is_made_and_carried_out_once(celeste, reader):
    in_h = {"household_id": HOUSEHOLD_ID}
    bins = {"id": new_id(), "title": "Bins out", "due_date": "2027-03-01"}
    preview = await celeste.call("add_reminder", **in_h, **bins, dry_run=True)
    assert preview["dry_run"] is True and preview["undoable"] is True and preview["targets"] == []
    [item] = preview["items"]
    assert item["id"] == bins["id"] and item["lines"] == ["Bins out", "Due 1 March 2027"] and item["alike"] == []
    assert (await reader.call("list_reminders", **in_h))["result"] == []

    yes = {"request_id": new_id(), "expect": {item["id"]: item["state"]}}
    assert await celeste.call("add_reminder", **in_h, **bins, **yes) == {"done": [bins["id"]], "failed": [], "skipped": []}
    assert await celeste.call("add_reminder", **in_h, **bins, **yes) == {
        "done": [bins["id"]], "failed": [], "skipped": [], "replayed": True}
    assert [t["id"] for t in (await reader.call("list_reminders", **in_h))["result"]] == [bins["id"]]
    assert await celeste.refused("add_reminder", **in_h, **{**bins, "title": "Glass out"}, **yes) == {
        "code": "conflict", "status": 409, "text": "This request_id was used for another request. Nothing was changed."}


async def test_every_changing_tool_previews_and_changes(celeste, reader):
    in_h = {"household_id": HOUSEHOLD_ID}

    async def approve(tool, **arguments):
        preview = await celeste.call(tool, **arguments, dry_run=True)
        assert preview["items"] and not preview["failed"] and not preview["skipped"], (tool, preview)
        assert all(item["lines"] and item["state"] and isinstance(item["alike"], list) for item in preview["items"])
        done = await celeste.call(tool, **arguments, request_id=new_id(),
                                  expect={item["id"]: item["state"] for item in preview["items"]})
        assert done == {"done": [item["id"] for item in preview["items"]], "failed": [], "skipped": []}, (tool, done)
        return preview

    list_id, address_id, person_id = new_id(), new_id(), new_id()
    await approve("add_event", **in_h, id=new_id(), title="Dinner", start_time="2027-03-01T19:00:00",
                  end_time="2027-03-01T21:00:00", location="Home")
    await approve("add_list", **in_h, id=list_id, name="Shop", kind="groceries")
    await approve("add_list_item", **in_h, list_id=list_id, id=new_id(), name="Flour", quantity="1 kg")
    two = await approve("add_list_items", **in_h, list_id=list_id,
                        items=[{"id": new_id(), "name": "Eggs"}, {"id": new_id(), "name": "flour "}])
    assert [len(item["alike"]) for item in two["items"]] == [0, 1] and {i["group"] for i in two["items"]} == {list_id}
    await approve("add_birthday", **in_h, id=new_id(), person_name="Oma", birth_day=3, birth_month=5)
    await approve("add_address", **in_h, id=address_id, label="Oma’s", street="Dorpsstraat 1", city="Ede",
                  people=[{"name": "Opa"}])
    await approve("add_person", **in_h, id=person_id, name="Tante Ria", address_id=address_id, phone="0612")
    changed = await approve("change_person", **in_h, person_id=person_id, phone="0699")
    assert changed["undoable"] is False and changed["items"][0]["lines"] == ["Tante Ria", "Phone: 0612 → 0699"]
    moved = await approve("change_address", **in_h, address_id=address_id, city="Arnhem")
    assert moved["undoable"] is False and moved["items"][0]["changes"] == {"city": {"from": "Ede", "to": "Arnhem"}}

    book = await reader.call("list_contacts", **in_h)
    [address] = book["addresses"]
    assert address["city"] == "Arnhem" and sorted(p["name"] for p in address["people"]) == ["Opa", "Tante Ria"]
    assert next(p for p in address["people"] if p["id"] == person_id)["phone"] == "0699"
    assert sorted(i["name"] for i in await reader.call("list_items", **in_h, list_id=list_id)) == ["Eggs", "Flour", "flour "]
