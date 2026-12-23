"""Live updates: tell open apps that something in their household changed.

In-process publish/subscribe, which is enough because the backend runs as one
worker. A message only names what changed ("tasks", "lists", ...); the app then
refetches through the normal, permission-checked endpoints, so nothing private
travels over the stream.
"""

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator

logger = logging.getLogger(__name__)

MAX_SUBSCRIBERS_PER_HOUSEHOLD = 30
HEARTBEAT_SECONDS = 25
# Streams end after a while so the app reconnects with a fresh sign-in token
# and a removed member stops receiving change notices.
MAX_STREAM_SECONDS = 15 * 60

_subscribers: dict[str, set[asyncio.Queue]] = {}

_HOUSEHOLD_PATH = re.compile(r"^/api/households/([^/]+)(?:/([^/]+))?")
# Path segment after /api/households/{id}/ -> topic the app listens for
_TOPICS = {
    None: "households", "members": "households", "invite": "households", "invites": "households",
    "leave": "households", "owner": "households",
    "tasks": "tasks", "events": "events", "lists": "lists", "cards": "cards",
    "birthdays": "contacts", "contacts": "contacts", "notices": "notices",
    "comments": "comments", "meals": "meals", "expenses": "expenses", "assistant": "ai-settings", "documents": "documents",
}


def topic_for(method: str, path: str) -> tuple[str, str] | None:
    """(household_id, topic) for a request that changes household data, else None."""
    if method not in ("POST", "PATCH", "PUT", "DELETE"):
        return None
    match = _HOUSEHOLD_PATH.match(path)
    if not match or match.group(1) == "join":
        return None
    household_id, segment = match.group(1), match.group(2)
    if segment == "assistant" and not path.rstrip("/").endswith("/settings"):
        return None  # an assistant turn writes nothing
    topic = _TOPICS.get(segment)
    return (household_id, topic) if topic else None


def publish(household_id: str, topic: str) -> None:
    for queue in list(_subscribers.get(household_id, ())):
        try:
            queue.put_nowait(topic)
        except asyncio.QueueFull:
            # A stalled client: it will catch up by refetching when it reconnects
            pass


def subscriber_count(household_id: str) -> int:
    return len(_subscribers.get(household_id, ()))


async def stream(household_id: str) -> AsyncIterator[str]:
    """Server-sent events for one household until the client goes away."""
    queue: asyncio.Queue = asyncio.Queue(maxsize=100)
    subscribers = _subscribers.setdefault(household_id, set())
    subscribers.add(queue)
    started = time.monotonic()
    try:
        yield "retry: 5000\n\n"
        while time.monotonic() - started < MAX_STREAM_SECONDS:
            try:
                topic = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_SECONDS)
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"
                continue
            # Collapse a burst (e.g. ticking ten items) into one message
            topics = {topic}
            while not queue.empty():
                topics.add(queue.get_nowait())
            yield f"data: {json.dumps({'topics': sorted(topics)})}\n\n"
    finally:
        subscribers.discard(queue)
        if not subscribers:
            _subscribers.pop(household_id, None)


class LiveUpdatesMiddleware:
    """Publish a change notice after every successful write to a household.

    Plain ASGI (not BaseHTTPMiddleware) so it never buffers or interferes with
    streaming responses such as file downloads and the event stream itself.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        target = topic_for(scope["method"], scope["path"])
        if target is None:
            return await self.app(scope, receive, send)

        status = {"code": 500}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            await send(message)

        await self.app(scope, receive, send_wrapper)
        if status["code"] < 400:
            publish(*target)
