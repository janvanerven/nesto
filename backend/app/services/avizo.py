"""Avizo: the notification center the household's apps share.

Nesto is a system there, known by its key. Everything that lands
in a person's inbox here is also sent to them in Avizo, where it shows in the
bell next to what the other apps have to say. People are addressed by their
user id, which is the ``sub`` of their sign-in: the same in every app as long
as the apps' providers in Authentik use the same subject mode.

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


async def notify(user_ids: list[str], title: str, body: str, url: str, priority: str = "normal") -> bool:
    """Send one notification to these people. Never raises: Avizo being away must not
    stand in the way of anything here."""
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
    try:
        async with _client() as client:
            response = await client.post("/notifications", json=message)
    except httpx.HTTPError as exc:
        logger.warning("Avizo did not answer: %s", type(exc).__name__)
        return False
    if response.is_error:
        logger.warning("Avizo refused a notification (%s): %s", response.status_code, _problem(response))
        return False
    return True


def notify_soon(user_id: str, title: str, body: str, url: str, priority: str = "normal") -> None:
    """Send without waiting for it, so a slow Avizo holds up neither the request nor the database."""
    if not is_configured():
        return
    try:
        task = asyncio.get_running_loop().create_task(notify([user_id], title, body, url, priority))
    except RuntimeError:
        return
    _pending.add(task)
    task.add_done_callback(_pending.discard)
