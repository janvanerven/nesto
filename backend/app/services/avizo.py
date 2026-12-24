"""Avizo: the notification center the household's apps share.

Nesto is a system there, known by its key (AVIZO_KEY). Everything that lands
in a person's inbox here is also sent to them in Avizo, where it shows in the
bell next to what the other apps have to say. People are addressed by their
user id, which is the ``sub`` of their sign-in: the same in every app as long
as the apps' providers in Authentik use the same subject mode.

Optional and never in the way: without AVIZO_URL and AVIZO_KEY nothing is
sent, and when Avizo does not answer the notification is still in Nesto's own
inbox and push. Only called from push_service.
"""
import asyncio
import base64
import logging
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app.config import settings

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


def is_configured() -> bool:
    return bool(settings.avizo_url and settings.avizo_key)


def public_url() -> str:
    """Where people open Nesto in the browser: NESTO_URL, or else the first https origin in CORS_ORIGINS."""
    candidates = [settings.nesto_url, *settings.cors_origins]
    for address in candidates:
        parts = urlsplit(address.strip())
        if parts.scheme == "https" and parts.netloc:
            return f"https://{parts.netloc}"
    return ""


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=settings.avizo_url.rstrip("/") + "/api/v1",
        headers={"Authorization": f"Bearer {settings.avizo_key}"},
        timeout=_SECONDS,
        transport=transport,
        follow_redirects=False,
    )


def _problem(response: httpx.Response) -> str:
    try:
        return str(response.json().get("detail"))[:300]
    except Exception:
        return response.text[:300]


async def describe() -> bool:
    """Tell Avizo who Nesto is. Called at start, so name, address and icon stay right
    without anyone touching Avizo. The address is what lets Nesto show the bell."""
    if not is_configured():
        return False
    body = {
        "name": "Nesto",
        "description": "The household: reminders, calendar, lists and the board",
        "icon": "data:image/svg+xml;base64," + base64.b64encode(_ICON.read_bytes()).decode(),
    }
    if base := public_url():
        body["base_url"] = base
    else:
        logger.warning("Avizo: set NESTO_URL to Nesto's https address, or the bell and the buttons under a notification can't work")
    try:
        async with _client() as client:
            response = await client.patch("/system", json=body)
    except httpx.HTTPError as exc:
        logger.warning("Avizo did not answer at start: %s", type(exc).__name__)
        return False
    if response.is_error:
        logger.warning("Avizo refused Nesto's description (%s): %s", response.status_code, _problem(response))
        return False
    logger.info("Avizo integration enabled: %s", settings.avizo_url)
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
