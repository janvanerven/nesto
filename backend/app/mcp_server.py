"""``/mcp``: the two token lists again, for a caller that speaks MCP. Céleste.

Streamable HTTP at the app's own address, with the same access token as the
API takes. Every tool here is one route of ``TOKEN_READ_ROUTES`` or
``TOKEN_WRITE_ROUTES``, and calling it asks that route, inside this process,
with the token the call came with. So the API's own checks are the lock: what
a token can't do there it can't do here, and there is no tool for anything
that is on neither list (tests/test_mcp.py holds the tools against the lists).

No session is kept: every request is judged by the token it brings.
"""
import json
import re
from dataclasses import dataclass, field

import httpx
import mcp.types as types
from fastapi import HTTPException
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from app import auth, errors, token_auth
from app.services import asked

# Where the endpoint notes, in the request's scope, whether its token may change things.
_CALLER = "nesto.mcp.can_write"
_H = "/api/households/{household_id}"
_ID = "^[0-9A-Za-z_-]{1,64}$"
_UUID = "^[0-9a-fA-F-]{32,36}$"
_DATE = "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
_HOUSEHOLD = ("household_id", {"type": "string", "pattern": _ID, "description": "The id of the household, from list_households."})
_LIST = ("list_id", {"type": "string", "pattern": _ID, "description": "The id of a list, from list_lists."})
_DAY = {"type": "string", "pattern": _DATE, "description": "YYYY-MM-DD"}
_PERIOD = {"start": {**_DAY, "description": "The first day, YYYY-MM-DD."}, "end": {**_DAY, "description": "The last day, YYYY-MM-DD."}}
_NEW_ID = {"type": "string", "pattern": _UUID, "description": "A UUID you make. The same id adds one thing, however often it is sent."}
_MEMBER = {"type": ["string", "null"], "description": "The user id of a member of the household, from list_members."}
_REPEAT = {
    "recurrence_rule": {"type": ["string", "null"], "enum": ["daily", "weekly", "monthly", "yearly", None]},
    "recurrence_interval": {"type": "integer", "minimum": 1, "description": "Every so many days, weeks, months or years."},
}
# What a changing tool takes beside its own arguments: docs/celeste-contract.md.
_ASKED = {
    "dry_run": {"type": "boolean", "description": "Change nothing; answer with the preview."},
    "request_id": {"type": "string", "description": "A UUID you make. The same id again changes nothing and gives the first answer."},
    "expect": {"type": "object", "additionalProperties": {"type": "string"},
               "description": "For each id, the state a dry run gave. Where it differs now, that thing is left alone."},
}
_PERSON = {
    "name": {"type": "string"},
    "birth_day": {"type": ["integer", "null"], "minimum": 1, "maximum": 31},
    "birth_month": {"type": ["integer", "null"], "minimum": 1, "maximum": 12},
    "birth_year": {"type": ["integer", "null"], "minimum": 1900},
    "deceased_on": {"type": ["string", "null"], "description": "YYYY-MM-DD, for someone who has passed away."},
    "phone": {"type": "string"},
    "email": {"type": "string"},
    "notes": {"type": "string"},
}
_ADDRESS = {name: {"type": "string"} for name in ("label", "street", "postcode", "city", "country", "notes")}
_ADDRESS_ID = {"type": ["string", "null"], "description": "The id of an address from list_contacts, to put the person there."}
_ITEM = {"type": "object", "additionalProperties": False, "required": ["id", "name"],
         "properties": {"id": _NEW_ID, "name": {"type": "string"}, "quantity": {"type": "string"}}}
_PREVIEW = ("dry_run changes nothing and answers with {items, targets, undoable, failed, skipped}: each thing with its "
            "lines, a state and what is alike already. With request_id or expect the answer is {done, failed, skipped}.")


@dataclass(frozen=True)
class Tool:
    name: str
    route: tuple[str, str]  # the route of the token lists that it asks
    description: str
    # Each part of the route's path: the argument it comes from, and what that has to look like.
    path: dict[str, tuple[str, dict]] = field(default_factory=dict)
    query: dict[str, dict] = field(default_factory=dict)
    body: dict[str, dict] = field(default_factory=dict)
    required: tuple[str, ...] = ()

    @property
    def reads(self) -> bool:
        return self.route in token_auth.TOKEN_READ_ROUTES

    def schema(self) -> dict:
        properties = {**{name: shape for name, shape in self.path.values()}, **self.query, **self.body}
        return {"type": "object", "properties": properties, "additionalProperties": False,
                "required": [*(name for name, _ in self.path.values()), *self.required]}


def _in(*more: tuple[str, tuple[str, dict]]) -> dict[str, tuple[str, dict]]:
    return {"household_id": _HOUSEHOLD, **dict(more)}


TOOLS: tuple[Tool, ...] = (
    # --- Reading --------------------------------------------------------------------
    Tool("list_households", ("GET", "/api/households"),
         "The household of the person: its id, name, time zone and currency. A person has at most one."),
    Tool("list_members", ("GET", f"{_H}/members"),
         "The people in the household: user id, names, role and when they joined.", path=_in()),
    Tool("search", ("GET", f"{_H}/search"),
         "Search reminders, events, lists, items, people, addresses, cards and notes of the household by a few words.",
         path=_in(), query={"q": {"type": "string", "description": "What to look for, 2 to 100 characters."}}, required=("q",)),
    Tool("list_reminders", ("GET", f"{_H}/tasks"),
         "Reminders, by priority and then newest first. Answers {result, more}: more says whether there are others "
         "after these.", path=_in(),
         query={"status": {"type": "string", "enum": ["pending", "in_progress", "done"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "description": "How many; 100 when left out."},
                "offset": {"type": "integer", "minimum": 0, "description": "How many to pass over first."}}),
    Tool("list_events", ("GET", f"{_H}/events"),
         "The household's events in a period, and every repeating event with its rule: a series comes as its first "
         "event. Times are local to the household.", path=_in(), query=_PERIOD, required=("start", "end")),
    Tool("list_external_events", ("GET", f"{_H}/external-events"),
         "Events in a period from the calendars the person connected to Nesto, repeats written out.",
         path=_in(), query=_PERIOD, required=("start", "end")),
    Tool("list_lists", ("GET", f"{_H}/lists"),
         "The household's lists, with how many things are on each and how many are ticked off.",
         path=_in(), query={"status": {"type": "string", "enum": ["active", "archived"]}}),
    Tool("list_items", ("GET", f"{_H}/lists/{{list_id}}/items"),
         "What is on one list, all of it: open things first.", path=_in(("list_id", _LIST))),
    Tool("list_notices", ("GET", f"{_H}/notices"),
         "Notes on the household's board, pinned ones first, then newest. Answers {result, more}.", path=_in(),
         query={"limit": {"type": "integer", "minimum": 1, "maximum": 100, "description": "How many; 20 when left out."},
                "offset": {"type": "integer", "minimum": 0, "description": "How many to pass over first."}}),
    Tool("list_meals", ("GET", f"{_H}/meals"),
         "The meal plan for a period.", path=_in(), query=_PERIOD, required=("start", "end")),
    Tool("list_contacts", ("GET", f"{_H}/contacts"),
         "The address book, all of it: addresses with the people at each, and people without an address.", path=_in()),
    Tool("list_birthdays", ("GET", f"{_H}/birthdays"),
         "Everyone with a birthday, through the year, with their age where the year is known.", path=_in()),
    # --- Changing: adding something, and changing a contact ---------------------------
    Tool("add_reminder", ("POST", f"{_H}/tasks"), f"Add a reminder. {_PREVIEW}", path=_in(),
         body={"id": _NEW_ID, "title": {"type": "string"}, "description": {"type": ["string", "null"]},
               "due_date": {**_DAY, "type": ["string", "null"]},
               "priority": {"type": "integer", "minimum": 1, "maximum": 4, "description": "1 urgent, 2 high, 3 normal, 4 low."},
               "assigned_to": _MEMBER, **_REPEAT, **_ASKED},
         required=("id", "title")),
    Tool("add_event", ("POST", f"{_H}/events"), f"Add an event to the household's calendar. {_PREVIEW}", path=_in(),
         body={"id": _NEW_ID, "title": {"type": "string"}, "description": {"type": ["string", "null"]},
               "start_time": {"type": "string", "description": "Local to the household, such as 2027-03-01T19:00:00."},
               "end_time": {"type": "string", "description": "After start_time."},
               "all_day": {"type": "boolean"}, "location": {"type": ["string", "null"]},
               "assigned_to": _MEMBER, **_REPEAT, **_ASKED},
         required=("id", "title", "start_time", "end_time")),
    Tool("add_list", ("POST", f"{_H}/lists"), f"Add a list. {_PREVIEW}", path=_in(),
         body={"id": _NEW_ID, "name": {"type": "string"},
               "kind": {"type": "string", "enum": ["groceries", "wishlist", "packing", "other"]}, **_ASKED},
         required=("id", "name")),
    Tool("add_list_item", ("POST", f"{_H}/lists/{{list_id}}/items"), f"Put one thing on a list. {_PREVIEW}",
         path=_in(("list_id", _LIST)),
         body={"id": _NEW_ID, "name": {"type": "string"}, "quantity": {"type": "string"}, **_ASKED},
         required=("id", "name")),
    Tool("add_list_items", ("POST", f"{_H}/lists/{{list_id}}/items/bulk"),
         f"Put several things on a list, at most 100: all of them or none. {_PREVIEW}",
         path=_in(("list_id", _LIST)),
         body={"items": {"type": "array", "minItems": 1, "maxItems": 100, "items": _ITEM}, **_ASKED},
         required=("items",)),
    Tool("add_birthday", ("POST", f"{_H}/birthdays"), f"Add someone's birthday. {_PREVIEW}", path=_in(),
         body={"id": _NEW_ID, "person_name": {"type": "string"},
               "birth_day": {"type": "integer", "minimum": 1, "maximum": 31},
               "birth_month": {"type": "integer", "minimum": 1, "maximum": 12},
               "birth_year": {"type": ["integer", "null"], "minimum": 1900}, **_ASKED},
         required=("id", "person_name", "birth_day", "birth_month")),
    Tool("add_person", ("POST", f"{_H}/contacts/people"), f"Add a person to the address book. {_PREVIEW}", path=_in(),
         body={"id": _NEW_ID, **_PERSON, "address_id": _ADDRESS_ID, **_ASKED}, required=("id", "name")),
    Tool("add_address", ("POST", f"{_H}/contacts/addresses"),
         f"Add an address, with new people at it and people who move there. {_PREVIEW}", path=_in(),
         body={"id": _NEW_ID, **_ADDRESS,
               "people": {"type": "array", "maxItems": 20, "description": "New people at this address.",
                          "items": {"type": "object", "additionalProperties": False, "required": ["name"], "properties": _PERSON}},
               "move_people": {"type": "array", "maxItems": 20, "items": {"type": "string", "pattern": _ID},
                               "description": "Ids of people who are in the address book and move here."},
               **_ASKED},
         required=("id", "label")),
    Tool("change_person", ("PATCH", f"{_H}/contacts/people/{{person_id}}"),
         f"Change a person in the address book: only what is sent changes. {_PREVIEW}",
         path=_in(("person_id", ("person_id", {"type": "string", "pattern": _ID, "description": "The id of a person, from list_contacts."}))),
         body={**_PERSON, "address_id": _ADDRESS_ID, **_ASKED}),
    Tool("change_address", ("PATCH", f"{_H}/contacts/addresses/{{address_id}}"),
         f"Change an address: only what is sent changes. {_PREVIEW}",
         path=_in(("address_id", ("address_id", {"type": "string", "pattern": _ID, "description": "The id of an address, from list_contacts."}))),
         body={**_ADDRESS, **_ASKED}),
)
_BY_NAME = {tool.name: tool for tool in TOOLS}
assert all(set(asked.NAMES) <= set(tool.body) for tool in TOOLS if not tool.reads), "a changing tool names the three"

server: Server = Server("nesto")


def _request() -> Request:
    return server.request_context.request


@server.list_tools()
async def _list_tools() -> list[types.Tool]:
    """A token is shown only what it may call: without a group that may change, no changing tool."""
    can_write = bool(_request().scope.get(_CALLER))
    return [types.Tool(name=tool.name, description=tool.description, inputSchema=tool.schema(),
                       annotations=types.ToolAnnotations(readOnlyHint=tool.reads, destructiveHint=False))
            for tool in TOOLS if tool.reads or can_write]


def _failed(detail: str, status: int, method: str) -> types.CallToolResult:
    """An error as the API gives it: the words in the text, and beside them what it is."""
    code = errors.code_of(status, method)
    return types.CallToolResult(
        isError=True, content=[types.TextContent(type="text", text=detail)],
        structuredContent={**({"code": code} if code else {}), "status": status})


def _fits(value: object, shape: dict) -> bool:
    return isinstance(value, str) and re.fullmatch(shape.get("pattern", ".*"), value, re.DOTALL) is not None


def _words(detail: object) -> str:
    """The words of an error. What a body broke comes as a list from the API: the first of it, with where."""
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list) and detail and isinstance(detail[0], dict):
        where = ".".join(str(part) for part in detail[0].get("loc", ())[1:])
        return f"{where}: {detail[0].get('msg', 'not accepted')}" if where else str(detail[0].get("msg", "Not accepted."))
    return "That didn’t work."


# The tool's own arguments are held against its schema by the route it asks, not here:
# one set of rules, and its answer says what is wrong.
@server.call_tool(validate_input=False)
async def _call_tool(name: str, arguments: dict) -> types.CallToolResult:
    tool = _BY_NAME.get(name)
    if tool is None:
        return _failed(f"There is no tool called {name[:100]}.", 404, "GET")
    method, route = tool.route
    given = dict(arguments)
    # What goes into the address is held against its pattern here: nothing else may end up in a path.
    parts = {}
    for part, (argument, shape) in tool.path.items():
        parts[part] = given.pop(argument, None)
        if not _fits(parts[part], shape):
            return _failed(f"{argument}: {shape['description']}", 422, method)
    unknown = sorted(set(given) - set(tool.query) - set(tool.body))
    if unknown:
        return _failed(f"{name} takes no {unknown[0][:100]}.", 422, method)
    query = {key: given[key] for key in tool.query if given.get(key) not in (None, "")}
    wrong = next((key for key, value in query.items() if isinstance(value, bool) or not isinstance(value, (str, int))), None)
    if wrong:
        return _failed(f"{wrong}: enter a text or a number.", 422, method)
    body = {key: given[key] for key in tool.body if key in given}
    request = _request()
    # Asked of this very app, with the token of this call: the token lists judge it as they judge any request.
    here = httpx.ASGITransport(app=request.scope["app"], client=tuple(request.scope.get("client") or ("", 0)),
                               raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=here, base_url="http://nesto") as client:
        answer = await client.request(
            method, route.format(**parts), params=query, **({"json": body} if method != "GET" else {}),
            headers={"Authorization": request.headers.get("authorization", ""), "Accept": "application/json"})
    try:
        said = answer.json()
    except ValueError:
        said = None
    if answer.status_code >= 400:
        return _failed(_words(said.get("detail") if isinstance(said, dict) else None), answer.status_code, method)
    if isinstance(said, list):
        # Structured content is always an object: a list comes as {"result": [...]}, and one
        # that was cut off at a limit says whether there is more.
        said = {"result": said, **({"more": answer.headers["x-more"] == "true"} if "x-more" in answer.headers else {})}
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(said, ensure_ascii=False))], structuredContent=said)


# --- The way in --------------------------------------------------------------------

def _manager() -> StreamableHTTPSessionManager:
    """One for each request: nothing is kept between two, so there is nothing to start or stop with the app."""
    return StreamableHTTPSessionManager(
        app=server, json_response=True, stateless=True,
        # That guard is for a server on a developer's own machine. Here every request brings its token,
        # and a browser has none of this kind to bring.
        security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=False))


class _Endpoint:
    """Checks the token, then lets MCP answer. Someone signed in is nothing here: an access token or no way in."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope)
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        try:
            if scheme.lower() != "bearer" or not token.strip():
                raise HTTPException(status_code=401, detail="Not authenticated", headers={"WWW-Authenticate": "Bearer"})
            claims = await auth.access_token(token.strip())
        except HTTPException as refused:
            # Not let in at all, so nothing can be read: whatever the call would have been.
            answer = JSONResponse(errors.body(refused.detail, refused.status_code, "GET"),
                                  status_code=refused.status_code, headers=refused.headers)
            await answer(scope, receive, send)
            return
        scope[_CALLER] = claims["can_write"]
        manager = _manager()
        async with manager.run():
            await manager.handle_request(scope, receive, send)


endpoint = _Endpoint()
