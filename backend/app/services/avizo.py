"""Avizo: the notification center the household's apps share.

Nesto is a system there, known by its key. Everything that lands
in a person's inbox here is also sent to them in Avizo, where it shows in the
bell next to what the other apps have to say. People are addressed by their
user id, which is the ``sub`` of their sign-in: the same in every app as long
as the apps' providers in Authentik use the same subject mode.

Other systems can listen in. With their names saved under Settings ("Also send
to these systems"), each notification goes to the person and to them, and then
says what it is beside its words: a ``kind`` from ``KINDS`` and what it is
``about``. That is how Céleste hears of a reminder without reading Nesto's
sentences. No name of a system is written in this code.

Optional and never in the way: until Avizo is connected on the Settings page
nothing is sent, and when Avizo does not answer the notification is still in
Nesto's own inbox and push. Sending is only called from push_service. The
address and the key are read on every call (services/server_settings.py), so
connecting or disconnecting works at once.
"""
import asyncio
import base64
import logging
import re
from pathlib import Path

import httpx

from app.services import server_settings

logger = logging.getLogger(__name__)

_SECONDS = 5.0
_ICON = Path(__file__).resolve().parent.parent / "assets" / "icon.svg"
PRIORITIES = ("low", "normal", "high", "urgent")

# The button under a notification, by where it leads.
_ACTIONS = (
    ("/tasks", "View reminders"),
    ("/calendar", "View calendar"),
    ("/notices", "View the board"),
)

# What a notification is, as ``system_message.kind``. A system that watches for
# one matches it to the letter, so these never change.
KINDS = frozenset({"reminder.due", "event.soon", "comment.mention", "notice.new", "nesto.test", "nesto.other"})
# What it can be about, as ``{kind, id}``.
ABOUT = frozenset({"reminder", "event", "notice"})


def about(kind: str, id_: object) -> list[dict]:
    """What a notification is about, as a system can look it up: ``{kind, id}``, the id as text.
    Nothing when there is no id."""
    assert kind in ABOUT, kind
    return [{"kind": kind, "id": str(id_)}] if id_ not in (None, "") else []


# Tests put an httpx.MockTransport here.
transport: httpx.AsyncBaseTransport | None = None
# Sends that are under way, so they are not collected before they finish.
_pending: set[asyncio.Task] = set()


class AvizoError(Exception):
    """Connecting failed. ``field`` says which box on the Settings page it is about."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


def is_configured() -> bool:
    target = server_settings.avizo()
    return bool(target.url and target.key)


def public_url() -> str:
    """Where people open Nesto in the browser (see server_settings.public_url)."""
    return server_settings.public_url()


def _client(url: str | None = None, key: str | None = None) -> httpx.AsyncClient:
    target = server_settings.avizo()
    return httpx.AsyncClient(
        base_url=(url or target.url).rstrip("/") + "/api/v1",
        headers={"Authorization": f"Bearer {key or target.key}"},
        timeout=_SECONDS,
        transport=transport,
        follow_redirects=False,
    )


def _problem(response: httpx.Response) -> str:
    try:
        return str(response.json().get("detail"))[:300]
    except Exception:
        return response.text[:300]


def _description() -> dict:
    body = {
        "name": "Nesto",
        "description": "The household: reminders, calendar, lists and the board",
        "icon": "data:image/svg+xml;base64," + base64.b64encode(_ICON.read_bytes()).decode(),
    }
    if base := public_url():
        body["base_url"] = base
    else:
        logger.warning(
            "Avizo: Nesto doesn't know its own https address (OIDC_REDIRECT_URI), "
            "so the bell and the buttons under a notification can't work"
        )
    return body


_KEY = re.compile(r"^[\x21-\x7e]{8,300}$")


async def check(url: str, key: str) -> None:
    """Tell the Avizo at this address, with this key, who Nesto is.

    This is what connecting on the Settings page does before anything is saved,
    so a wrong address or key is found then and not at the first notification.
    Raises AvizoError with a message fit for the screen.
    """
    if not _KEY.match(key):
        raise AvizoError("key", "Enter the key Avizo gave for Nesto.")
    away = AvizoError("url", "Avizo did not answer at this address. Check it and try again.")
    try:
        async with _client(url, key) as client:
            response = await client.patch("/system", json=_description())
    except httpx.HTTPError:
        raise away from None
    if response.status_code in (401, 403):
        raise AvizoError("key", "Avizo refuses this key. Make a new one under Systems in Avizo.")
    try:
        known = response.is_success and isinstance(response.json(), dict)
    except ValueError:
        known = False
    if not known:
        raise away


async def describe() -> bool:
    """Tell Avizo who Nesto is. Called at start, so name, address and icon stay right
    without anyone touching Avizo. The address is what lets Nesto show the bell."""
    if not is_configured():
        return False
    body = _description()
    try:
        async with _client() as client:
            response = await client.patch("/system", json=body)
    except httpx.HTTPError as exc:
        logger.warning("Avizo did not answer at start: %s", type(exc).__name__)
        return False
    if response.is_error:
        logger.warning("Avizo refused Nesto's description (%s): %s", response.status_code, _problem(response))
        return False
    logger.info("Avizo integration enabled: %s", server_settings.avizo().url)
    return True


def _actions(url: str) -> list[dict]:
    if not url.startswith("/") or url.startswith("//") or not public_url():
        return []
    label = next((label for prefix, label in _ACTIONS if url.startswith(prefix)), "Open Nesto")
    return [{"label": label, "url": url}]


async def notify(
    user_ids: list[str], title: str, body: str, url: str, priority: str = "normal",
    *, kind: str = "nesto.other", about: list[dict] | None = None,
) -> bool:
    """Send one notification to these people, and to the systems named under Settings.

    ``title`` and ``body`` are for the person. Only the systems get ``kind``
    (one of ``KINDS``) and ``about`` (see the function of that name). Never
    raises: Avizo being away must not stand in the way of anything here.
    """
    assert kind in KINDS, kind
    if not is_configured() or not user_ids:
        return False
    message = {
        "title": " ".join(title.split())[:140] or "Nesto",
        "status": "info",
        "priority": priority if priority in PRIORITIES else "normal",
        "to": {"users": user_ids[:100]},
    }
    if body:
        message["user_message"] = body[:4000]
    if actions := _actions(url):
        message["actions"] = actions
    systems = list(server_settings.avizo_systems())
    try:
        async with _client() as client:
            for to_systems in ([systems, []] if systems else [[]]):
                sent = message
                if to_systems:
                    # Only systems read this. Without them the message is as it always was.
                    sent = {**message, "to": {**message["to"], "systems": to_systems},
                            "system_message": {"kind": kind, "about": about or []}}
                response = await client.post("/notifications", json=sent)
                if not response.is_error:
                    return True
                problem = _problem(response)
                logger.warning("Avizo refused a notification (%s): %s", response.status_code, problem)
                # A system that Avizo doesn't know must not keep it from the people
                if not (to_systems and response.status_code == 422 and "Unknown system" in problem):
                    return False
    except httpx.HTTPError as exc:
        logger.warning("Avizo did not answer: %s", type(exc).__name__)
    return False


def notify_soon(
    user_id: str, title: str, body: str, url: str, priority: str = "normal",
    *, kind: str = "nesto.other", about: list[dict] | None = None,
) -> None:
    """Send without waiting for it, so a slow Avizo holds up neither the request nor the database."""
    if not is_configured():
        return
    try:
        task = asyncio.get_running_loop().create_task(
            notify([user_id], title, body, url, priority, kind=kind, about=about))
    except RuntimeError:
        return
    _pending.add(task)
    task.add_done_callback(_pending.discard)
