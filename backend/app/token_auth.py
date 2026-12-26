"""Callers that come with an access token from Authentik: Céleste, for a person.

Nesto's own app signs in at Authentik in the browser and sends the token it
gets with every request. So a token for the provider people sign in with *is*
a person signed in, and nothing in it says otherwise. A token for another
service is therefore one for a second provider in Authentik, made for this
alone (Settings, "Access tokens"): another audience, and usually another
issuer. Céleste trades a person's sign-in for such a token, and Authentik
says who gets one.

That path is off until Settings names the provider and a group that may read,
and then opens only the routes on ``TOKEN_READ_ROUTES``. Changing something
takes a group from the second setting as well, and only what is on
``TOKEN_WRITE_ROUTES``. Everything else is closed to tokens, including routes
added later: tests/test_token_auth.py fails on a route that is on none of the
lists below.
"""
from typing import Any

from fastapi import HTTPException, Request

from app.services import server_settings

_H = "/api/households/{household_id}"

# Open to every accepted token. GET only, and nothing that changes anything.
TOKEN_READ_ROUTES: frozenset[tuple[str, str]] = frozenset({
    ("GET", "/api/households"),
    ("GET", f"{_H}/search"),
    # Names and ids of the people in the household: whom a reminder or an event is for.
    ("GET", f"{_H}/members"),
    ("GET", f"{_H}/tasks"),
    ("GET", f"{_H}/events"),
    ("GET", f"{_H}/external-events"),
    ("GET", f"{_H}/lists"),
    ("GET", f"{_H}/lists/{{list_id}}/items"),
    ("GET", f"{_H}/notices"),
    ("GET", f"{_H}/meals"),
    ("GET", f"{_H}/contacts"),
    ("GET", f"{_H}/birthdays"),
})

# Also needs a group that may change. Each of these takes dry_run, request_id
# and expect (services/asked.py): adding something, and changing a contact.
TOKEN_WRITE_ROUTES: frozenset[tuple[str, str]] = frozenset({
    ("POST", f"{_H}/tasks"),
    ("POST", f"{_H}/events"),
    ("POST", f"{_H}/lists"),
    ("POST", f"{_H}/lists/{{list_id}}/items"),
    ("POST", f"{_H}/lists/{{list_id}}/items/bulk"),
    ("POST", f"{_H}/birthdays"),
    ("POST", f"{_H}/contacts/people"),
    ("POST", f"{_H}/contacts/addresses"),
    ("PATCH", f"{_H}/contacts/people/{{person_id}}"),
    ("PATCH", f"{_H}/contacts/addresses/{{address_id}}"),
})

# The other door to the same two lists: MCP, for a token and nothing else. Every
# tool behind it asks one route of the lists above, with the token it came with.
MCP_ROUTES: frozenset[tuple[str, str]] = frozenset({("POST", "/mcp"), ("POST", "/mcp/")})

_DOCUMENTS = f"{_H}/documents"

# Never for a token, whoever asks and whatever group they are in: what deletes,
# everything under /documents (Sekura, with the key the person gave Nesto),
# what shares or sends something out, and what touches members, households,
# sign-in, keys and settings. Céleste's contract says so, and a test holds every
# route against it: one of these on a token list, or a new route of that kind
# on one, fails there.
TOKEN_NEVER_ROUTES: frozenset[tuple[str, str]] = frozenset({
    # Deletes
    ("DELETE", f"{_H}/events/{{event_id}}"),
    ("DELETE", f"{_H}/tasks/{{task_id}}"),
    ("DELETE", f"{_H}/lists/{{list_id}}"),
    ("DELETE", f"{_H}/lists/{{list_id}}/items/{{item_id}}"),
    ("DELETE", f"{_H}/lists/{{list_id}}/recipes/{{recipe_id}}"),
    ("DELETE", f"{_H}/cards/{{card_id}}"),
    ("DELETE", f"{_H}/birthdays/{{birthday_id}}"),
    ("DELETE", f"{_H}/contacts/addresses/{{address_id}}"),
    ("DELETE", f"{_H}/contacts/people/{{person_id}}"),
    ("DELETE", f"{_H}/notices/{{notice_id}}"),
    ("DELETE", f"{_H}/comments/{{entity_type}}/{{entity_id}}/{{comment_id}}"),
    ("DELETE", f"{_H}/meals/{{meal_id}}"),
    ("DELETE", f"{_H}/expenses/{{expense_id}}"),
    # Takes one occurrence of an event away, and archives a list with everything ticked off
    ("POST", f"{_H}/events/{{event_id}}/exclude"),
    ("POST", f"{_H}/lists/{{list_id}}/complete"),
    # Documents: all of it
    ("GET", f"{_DOCUMENTS}/folders"),
    ("POST", f"{_DOCUMENTS}/folders"),
    ("GET", f"{_DOCUMENTS}/folders/tree"),
    ("GET", f"{_DOCUMENTS}/folders/{{folder_id}}/contents"),
    ("GET", f"{_DOCUMENTS}/folders/{{folder_id}}"),
    ("PUT", f"{_DOCUMENTS}/folders/{{folder_id}}"),
    ("DELETE", f"{_DOCUMENTS}/folders/{{folder_id}}"),
    ("POST", f"{_DOCUMENTS}/files"),
    ("GET", f"{_DOCUMENTS}/files/{{file_id}}/download"),
    ("GET", f"{_DOCUMENTS}/files/{{file_id}}/thumbnail"),
    ("GET", f"{_DOCUMENTS}/files/{{file_id}}/versions/{{version_id}}/download"),
    ("GET", f"{_DOCUMENTS}/files/{{file_id}}/versions"),
    ("POST", f"{_DOCUMENTS}/files/{{file_id}}/versions"),
    ("GET", f"{_DOCUMENTS}/files/{{file_id}}"),
    ("PUT", f"{_DOCUMENTS}/files/{{file_id}}"),
    ("DELETE", f"{_DOCUMENTS}/files/{{file_id}}"),
    ("GET", f"{_DOCUMENTS}/trash"),
    ("POST", f"{_DOCUMENTS}/trash/{{item_type}}/{{item_id}}/restore"),
    ("DELETE", f"{_DOCUMENTS}/trash/{{item_type}}/{{item_id}}"),
    ("DELETE", f"{_DOCUMENTS}/trash"),
    ("POST", f"{_DOCUMENTS}/shares"),
    ("GET", f"{_DOCUMENTS}/shares"),
    ("PUT", f"{_DOCUMENTS}/shares/{{share_id}}"),
    ("DELETE", f"{_DOCUMENTS}/shares/{{share_id}}"),
    ("GET", f"{_DOCUMENTS}/users/search"),
    # Sends something out: a mail, a request to an address from outside, a way in for others
    ("POST", "/api/auth/me/test-digest"),
    ("POST", f"{_H}/lists/{{list_id}}/recipes/extract"),
    ("GET", f"{_H}/expenses/export.csv"),
    ("GET", "/api/calendar/feed-token"),
    ("POST", "/api/calendar/feed-token/regenerate"),
    # Households and members
    ("POST", "/api/households"),
    ("PATCH", _H),
    ("POST", "/api/households/join"),
    ("POST", f"{_H}/invite"),
    ("GET", f"{_H}/invites"),
    ("DELETE", f"{_H}/invites/{{code}}"),
    ("POST", f"{_H}/leave"),
    ("POST", f"{_H}/owner"),
    ("DELETE", f"{_H}/members/{{member_id}}"),
    # The person's own account, keys and connections
    ("PATCH", "/api/auth/me"),
    ("GET", "/api/auth/me/sekura"),
    ("POST", "/api/auth/me/sekura"),
    ("DELETE", "/api/auth/me/sekura"),
    ("POST", "/api/auth/me/sekura/test"),
    ("POST", "/api/auth/me/push-subscription"),
    ("DELETE", "/api/auth/me/push-subscription"),
    ("GET", "/api/calendar/connections"),
    ("POST", "/api/calendar/connections"),
    ("PATCH", "/api/calendar/connections/{connection_id}"),
    ("DELETE", "/api/calendar/connections/{connection_id}"),
    ("POST", "/api/calendar/connections/{connection_id}/sync"),
    ("GET", f"{_H}/assistant/settings"),
    ("PUT", f"{_H}/assistant/settings"),
    ("DELETE", f"{_H}/assistant/settings"),
    ("POST", f"{_H}/assistant/settings/test"),
    # Nesto as a whole
    ("GET", "/api/settings"),
    ("PUT", "/api/settings/sign-in"),
    ("DELETE", "/api/settings/sign-in"),
    ("PUT", "/api/settings/avizo"),
    ("DELETE", "/api/settings/avizo"),
    ("POST", "/api/settings/avizo/test"),
    ("PUT", "/api/settings/avizo/systems"),
    ("PUT", "/api/settings/tokens"),
    ("DELETE", "/api/settings/tokens"),
    ("PUT", "/api/settings/celeste"),
    ("PUT", "/api/settings/sekura"),
    ("PUT", "/api/settings/email"),
    ("PUT", "/api/settings/digests"),
    ("PUT", "/api/settings/calendar"),
    ("GET", "/api/settings/kluzo"),
    ("PUT", "/api/settings/kluzo/connection"),
    ("DELETE", "/api/settings/kluzo/connection"),
    ("PUT", "/api/settings/kluzo/mode"),
    ("POST", "/api/settings/kluzo/tell"),
    ("DELETE", "/api/settings/kluzo/mismatches"),
})

# For signed-in people only: a token gets 403. Nothing wrong with them, they
# are simply not offered. Written out, so that adding a route is a decision
# about tokens too.
SESSION_ONLY_ROUTES: frozenset[tuple[str, str]] = frozenset({
    ("GET", "/api/auth/me"),
    ("GET", "/api/auth/me/integrations"),
    ("GET", "/api/auth/me/links"),
    ("GET", "/api/auth/me/notifications"),
    ("POST", "/api/auth/me/notifications/read"),
    ("GET", f"{_H}/stream"),
    ("PATCH", f"{_H}/events/{{event_id}}"),
    ("PATCH", f"{_H}/tasks/{{task_id}}"),
    ("POST", f"{_H}/tasks/{{task_id}}/reopen"),
    ("GET", f"{_H}/tasks/stats"),
    ("PATCH", f"{_H}/lists/{{list_id}}"),
    ("PATCH", f"{_H}/lists/{{list_id}}/items/{{item_id}}"),
    ("GET", f"{_H}/lists/{{list_id}}/suggestions"),
    ("GET", f"{_H}/lists/{{list_id}}/recipes"),
    ("GET", f"{_H}/cards"),
    ("POST", f"{_H}/cards"),
    ("PATCH", f"{_H}/cards/{{card_id}}"),
    ("PATCH", f"{_H}/birthdays/{{birthday_id}}"),
    ("POST", f"{_H}/notices"),
    ("PATCH", f"{_H}/notices/{{notice_id}}"),
    ("GET", f"{_H}/comments/{{entity_type}}/{{entity_id}}"),
    ("POST", f"{_H}/comments/{{entity_type}}/{{entity_id}}"),
    ("POST", f"{_H}/meals"),
    ("PATCH", f"{_H}/meals/{{meal_id}}"),
    ("GET", f"{_H}/expenses"),
    ("POST", f"{_H}/expenses"),
    ("PUT", f"{_H}/expenses/{{expense_id}}"),
})

# Need no sign-in at all, so a token changes nothing there.
OPEN_ROUTES: frozenset[tuple[str, str]] = frozenset({
    ("GET", "/api/health"),
    ("GET", "/api/page-policy"),
    ("GET", "/api/sign-in"),
    ("POST", "/api/sign-in/code"),
    # Opened by its own secret address, for calendar apps
    ("GET", "/api/calendar/feed/{token}.ics"),
})

assert not TOKEN_NEVER_ROUTES & (TOKEN_READ_ROUTES | TOKEN_WRITE_ROUTES), "a route a token must never reach is listed"
assert all(method == "GET" for method, _ in TOKEN_READ_ROUTES), "a token reads with GET"


def meant_for_tokens(claims: dict[str, Any]) -> bool:
    """Whether a token says it is from the provider for access tokens. Asked
    before the signature is checked, only to choose whose key to check it with."""
    api = server_settings.tokens()
    if not api.ready:
        return False
    audience = claims.get("aud")
    audiences = audience if isinstance(audience, list) else [audience]
    return str(claims.get("iss") or "").rstrip("/") == api.issuer.rstrip("/") and api.client_id in audiences


def acts_for_someone(claims: dict[str, Any], client_id: str) -> bool:
    """A token for the provider people sign in with that says it was made for
    another party to act with. The app in the browser never has one of these."""
    party = claims.get("azp")
    return "act" in claims or (isinstance(party, str) and party != client_id)


def _in_any_group(token_groups: list, named: tuple[str, ...]) -> bool:
    return any(group and group in token_groups for group in named)


def admit(claims: dict[str, Any]) -> dict[str, Any]:
    """The claims of a checked access token, with ``via_token``, ``can_write``
    and ``actor``. 403 for a person outside the group that may read."""
    api = server_settings.tokens()
    token_groups = claims.get("groups")
    if not isinstance(token_groups, list) or not _in_any_group(token_groups, api.read_groups):
        raise HTTPException(status_code=403, detail="Access denied")
    # Who traded for this token, when it says so: Céleste asking, not the person themselves.
    act = claims.get("act")
    actor = act.get("sub") if isinstance(act, dict) and isinstance(act.get("sub"), str) else None
    return {**claims, "via_token": True, "can_write": _in_any_group(token_groups, api.write_groups), "actor": actor}


def check_route(request: Request | None, claims: dict[str, Any]) -> None:
    """403 unless the route this request was matched to is open to this token."""
    # The route the request was matched to, not the raw path: there is nothing
    # to normalise, and what is checked is what will run.
    if request is None:
        raise HTTPException(status_code=403, detail="This is not available to access tokens")
    route = (request.method, getattr(request.scope.get("route"), "path", None))
    if route in TOKEN_WRITE_ROUTES:
        if not claims["can_write"]:
            raise HTTPException(status_code=403, detail="This access token may only read")
    elif route not in TOKEN_READ_ROUTES:
        raise HTTPException(status_code=403, detail="This is not available to access tokens")
    request.state.via_token = True
    request.state.token_actor = claims.get("actor")


def via_token(request: Request) -> bool:
    return bool(getattr(request.state, "via_token", False))
