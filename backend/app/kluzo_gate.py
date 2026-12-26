"""Where Nesto asks Kluzo, in shadow, what it has just allowed itself.

Every route is on exactly one of two lists: ``CHECKS`` (what is asked) or
``NOT_ASKED`` (and why not). tests/test_kluzo.py fails on a route that is on
neither, so adding a route is a decision about Kluzo too, as it is about access
tokens (token_auth.py).

Nothing is asked before the answer: the middleware waits until Nesto's own
rules have let a request through (a status below 400) and then puts the
question in a queue (services/kluzo.py). So a question never waits, raises or
changes an answer. A request with no person behind it (a set-up session) is
never asked about.

``read`` looks, ``write`` adds or changes, ``delete`` takes away, ``manage``
is what only the household's owner may do. A service that decides the last by
looking (someone else's note or invite) says so with ``owner_power()``.
"""
from contextvars import ContextVar

from app.services import kluzo

_H = "/api/households/{household_id}"
_DOCUMENTS = f"{_H}/documents"

_READ = (
    ("GET", _H + "/search"), ("GET", f"{_H}/members"), ("GET", f"{_H}/stream"),
    ("GET", f"{_H}/tasks"), ("GET", f"{_H}/tasks/stats"),
    ("GET", f"{_H}/events"), ("GET", f"{_H}/external-events"),
    ("GET", f"{_H}/lists"), ("GET", f"{_H}/lists/{{list_id}}/items"),
    ("GET", f"{_H}/lists/{{list_id}}/suggestions"), ("GET", f"{_H}/lists/{{list_id}}/recipes"),
    ("GET", f"{_H}/notices"), ("GET", f"{_H}/comments/{{entity_type}}/{{entity_id}}"),
    ("GET", f"{_H}/meals"), ("GET", f"{_H}/expenses"), ("GET", f"{_H}/expenses/export.csv"),
    ("GET", f"{_H}/cards"), ("GET", f"{_H}/birthdays"), ("GET", f"{_H}/contacts"),
    ("GET", f"{_H}/invites"), ("GET", f"{_H}/assistant/settings"),
    ("GET", f"{_DOCUMENTS}/folders"), ("GET", f"{_DOCUMENTS}/folders/tree"),
    ("GET", f"{_DOCUMENTS}/folders/{{folder_id}}"), ("GET", f"{_DOCUMENTS}/folders/{{folder_id}}/contents"),
    ("GET", f"{_DOCUMENTS}/files/{{file_id}}"), ("GET", f"{_DOCUMENTS}/files/{{file_id}}/download"),
    ("GET", f"{_DOCUMENTS}/files/{{file_id}}/thumbnail"), ("GET", f"{_DOCUMENTS}/files/{{file_id}}/versions"),
    ("GET", f"{_DOCUMENTS}/files/{{file_id}}/versions/{{version_id}}/download"),
    ("GET", f"{_DOCUMENTS}/shares"), ("GET", f"{_DOCUMENTS}/trash"), ("GET", f"{_DOCUMENTS}/users/search"),
    # The calendar feed: opened by its secret address, on behalf of the member it belongs to
    ("GET", "/api/calendar/feed/{token}.ics"),
)

_WRITE = (
    ("PATCH", _H), ("POST", f"{_H}/invite"),
    # An invite of your own; another's is the owner's (owner_power)
    ("DELETE", f"{_H}/invites/{{code}}"),
    ("POST", f"{_H}/tasks"), ("PATCH", f"{_H}/tasks/{{task_id}}"), ("POST", f"{_H}/tasks/{{task_id}}/reopen"),
    ("POST", f"{_H}/events"), ("PATCH", f"{_H}/events/{{event_id}}"),
    ("POST", f"{_H}/lists"), ("PATCH", f"{_H}/lists/{{list_id}}"),
    ("POST", f"{_H}/lists/{{list_id}}/items"), ("POST", f"{_H}/lists/{{list_id}}/items/bulk"),
    ("PATCH", f"{_H}/lists/{{list_id}}/items/{{item_id}}"), ("POST", f"{_H}/lists/{{list_id}}/recipes/extract"),
    ("POST", f"{_H}/notices"), ("PATCH", f"{_H}/notices/{{notice_id}}"),
    ("POST", f"{_H}/comments/{{entity_type}}/{{entity_id}}"),
    ("POST", f"{_H}/meals"), ("PATCH", f"{_H}/meals/{{meal_id}}"),
    ("POST", f"{_H}/expenses"), ("PUT", f"{_H}/expenses/{{expense_id}}"),
    ("POST", f"{_H}/cards"), ("PATCH", f"{_H}/cards/{{card_id}}"),
    ("POST", f"{_H}/birthdays"), ("PATCH", f"{_H}/birthdays/{{birthday_id}}"),
    ("POST", f"{_H}/contacts/addresses"), ("PATCH", f"{_H}/contacts/addresses/{{address_id}}"),
    ("POST", f"{_H}/contacts/people"), ("PATCH", f"{_H}/contacts/people/{{person_id}}"),
    ("PUT", f"{_H}/assistant/settings"), ("POST", f"{_H}/assistant/settings/test"),
    ("POST", f"{_DOCUMENTS}/folders"), ("PUT", f"{_DOCUMENTS}/folders/{{folder_id}}"),
    ("POST", f"{_DOCUMENTS}/files"), ("PUT", f"{_DOCUMENTS}/files/{{file_id}}"),
    ("POST", f"{_DOCUMENTS}/files/{{file_id}}/versions"),
    ("POST", f"{_DOCUMENTS}/trash/{{item_type}}/{{item_id}}/restore"),
    ("POST", f"{_DOCUMENTS}/shares"), ("PUT", f"{_DOCUMENTS}/shares/{{share_id}}"),
)

_DELETE = (
    ("DELETE", f"{_H}/tasks/{{task_id}}"), ("DELETE", f"{_H}/events/{{event_id}}"),
    ("POST", f"{_H}/events/{{event_id}}/exclude"),
    ("DELETE", f"{_H}/lists/{{list_id}}"), ("POST", f"{_H}/lists/{{list_id}}/complete"),
    ("DELETE", f"{_H}/lists/{{list_id}}/items/{{item_id}}"),
    ("DELETE", f"{_H}/lists/{{list_id}}/recipes/{{recipe_id}}"),
    ("DELETE", f"{_H}/notices/{{notice_id}}"),
    ("DELETE", f"{_H}/comments/{{entity_type}}/{{entity_id}}/{{comment_id}}"),
    ("DELETE", f"{_H}/meals/{{meal_id}}"), ("DELETE", f"{_H}/expenses/{{expense_id}}"),
    ("DELETE", f"{_H}/cards/{{card_id}}"), ("DELETE", f"{_H}/birthdays/{{birthday_id}}"),
    ("DELETE", f"{_H}/contacts/addresses/{{address_id}}"), ("DELETE", f"{_H}/contacts/people/{{person_id}}"),
    ("DELETE", f"{_H}/assistant/settings"),
    ("DELETE", f"{_DOCUMENTS}/folders/{{folder_id}}"), ("DELETE", f"{_DOCUMENTS}/files/{{file_id}}"),
    ("DELETE", f"{_DOCUMENTS}/trash"), ("DELETE", f"{_DOCUMENTS}/trash/{{item_type}}/{{item_id}}"),
    ("DELETE", f"{_DOCUMENTS}/shares/{{share_id}}"),
)

_MANAGE = (("DELETE", f"{_H}/members/{{member_id}}"), ("POST", f"{_H}/owner"))

# Nesto as a whole
_ADMINISTER = (
    ("GET", "/api/settings"),
    ("PUT", "/api/settings/sign-in"), ("DELETE", "/api/settings/sign-in"),
    ("PUT", "/api/settings/tokens"), ("DELETE", "/api/settings/tokens"),
    ("PUT", "/api/settings/avizo"), ("DELETE", "/api/settings/avizo"),
    ("POST", "/api/settings/avizo/test"), ("PUT", "/api/settings/avizo/systems"),
    ("PUT", "/api/settings/celeste"), ("PUT", "/api/settings/sekura"), ("PUT", "/api/settings/email"),
    ("PUT", "/api/settings/digests"), ("PUT", "/api/settings/calendar"),
    ("GET", "/api/settings/kluzo"), ("PUT", "/api/settings/kluzo/connection"),
    ("DELETE", "/api/settings/kluzo/connection"), ("PUT", "/api/settings/kluzo/mode"),
    ("POST", "/api/settings/kluzo/tell"), ("DELETE", "/api/settings/kluzo/mismatches"),
)

CHECKS: dict[tuple[str, str], str] = {
    **dict.fromkeys(_READ, "read"), **dict.fromkeys(_WRITE, "write"),
    **dict.fromkeys(_DELETE, "delete"), **dict.fromkeys(_MANAGE, "manage"),
    **dict.fromkeys(_ADMINISTER, kluzo.ADMINISTER),
}

_OPEN = "needs no sign-in"
_OWN = "a person's own: nobody else's data, and Nesto has no rule to compare"
_NO_HOUSEHOLD = "there is no household to ask about yet"

NOT_ASKED: dict[tuple[str, str], str] = {
    ("GET", "/api/health"): _OPEN, ("GET", "/api/page-policy"): _OPEN,
    ("GET", "/api/sign-in"): _OPEN, ("POST", "/api/sign-in/code"): _OPEN,
    ("GET", "/api/households"): _OWN, ("POST", "/api/households"): _NO_HOUSEHOLD,
    ("POST", "/api/households/join"): _NO_HOUSEHOLD,
    ("POST", f"{_H}/leave"): "anyone may leave; it is no right that could be given or taken",
    ("GET", "/api/auth/me"): _OWN, ("PATCH", "/api/auth/me"): _OWN,
    ("GET", "/api/auth/me/integrations"): _OWN, ("GET", "/api/auth/me/links"): _OWN,
    ("GET", "/api/auth/me/notifications"): _OWN, ("POST", "/api/auth/me/notifications/read"): _OWN,
    ("POST", "/api/auth/me/test-digest"): _OWN,
    ("GET", "/api/auth/me/sekura"): _OWN, ("POST", "/api/auth/me/sekura"): _OWN,
    ("DELETE", "/api/auth/me/sekura"): _OWN, ("POST", "/api/auth/me/sekura/test"): _OWN,
    ("POST", "/api/auth/me/push-subscription"): _OWN, ("DELETE", "/api/auth/me/push-subscription"): _OWN,
    ("GET", "/api/calendar/connections"): _OWN, ("POST", "/api/calendar/connections"): _OWN,
    ("PATCH", "/api/calendar/connections/{connection_id}"): _OWN,
    ("DELETE", "/api/calendar/connections/{connection_id}"): _OWN,
    ("POST", "/api/calendar/connections/{connection_id}/sync"): _OWN,
    ("GET", "/api/calendar/feed-token"): _OWN, ("POST", "/api/calendar/feed-token/regenerate"): _OWN,
    # Each tool behind it asks a route above, which is judged there
    ("POST", "/mcp"): "asks the routes themselves", ("POST", "/mcp/"): "asks the routes themselves",
}

# What is noted about the request now being answered
_noted: ContextVar[dict | None] = ContextVar("kluzo_noted", default=None)


def _note(**values) -> None:
    noted = _noted.get()
    if noted is not None:
        noted.update(values)


def signed_in(user_id: str, claims: dict | None = None) -> None:
    """Who the request is from."""
    auth_time = (claims or {}).get("auth_time")
    _note(user=user_id, auth_time=auth_time if isinstance(auth_time, int) else None)


def about(household_id: str) -> None:
    """For a route whose address doesn't name its household."""
    _note(household=household_id)


def owner_power() -> None:
    """Nesto let this through only because the person owns the household."""
    _note(permission="manage")


def _ask(scope, noted: dict) -> None:
    try:
        user = noted.get("user")
        path = getattr(scope.get("route"), "path", None)
        method = scope.get("method")
        permission = CHECKS.get((method, path))
        if not user or permission is None:
            return
        permission = noted.get("permission") or permission
        if permission == kluzo.ADMINISTER:
            resource = kluzo.INSTALLATION
        else:
            household = noted.get("household") or scope.get("path_params", {}).get("household_id")
            if not household:
                return
            resource = kluzo.HOUSEHOLD_PREFIX + household
        kluzo.ask(user, permission, resource, f"{method} {path}", noted.get("auth_time"))
    except Exception as exc:
        kluzo.logger.warning("A check for Kluzo was left out: %s", type(exc).__name__)


class KluzoShadowMiddleware:
    """Pure ASGI, so that the live stream passes through untouched."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        noted: dict = {}
        token = _noted.set(noted)

        async def note_and_send(message):
            if message["type"] == "http.response.start" and message["status"] < 400:
                _ask(scope, noted)
            await send(message)

        try:
            await self.app(scope, receive, note_and_send)
        finally:
            _noted.reset(token)
