import asyncio
import json
import os

os.environ.setdefault("SECRET_KEY", "a" * 64)
os.environ.setdefault("OIDC_ISSUER_URL", "https://auth.example.com")
os.environ.setdefault("OIDC_CLIENT_ID", "test-client")

import httpx
import pytest

from app.config import Settings, settings
from app.services import avizo
from app.services.push_service import send_push_to_users
from tests.test_push_service import USER_ID, _make_db


@pytest.fixture
def fake(monkeypatch):
    """Avizo as Nesto sees it: keeps what was asked, answers as told."""
    seen: list[httpx.Request] = []
    answer = {"status": 201, "body": {"id": "n1"}}

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(answer["status"], json=answer["body"])

    monkeypatch.setattr(settings, "avizo_url", "https://avizo.example.com")
    monkeypatch.setattr(settings, "avizo_key", "avizo_test")
    monkeypatch.setattr(settings, "nesto_url", "https://nesto.example.com")
    monkeypatch.setattr(avizo, "transport", httpx.MockTransport(handle))
    return seen, answer


async def test_nothing_is_sent_without_settings(monkeypatch):
    monkeypatch.setattr(settings, "avizo_url", "")
    assert not avizo.is_configured()
    assert await avizo.notify(["u1"], "Hello", "", "/tasks") is False
    assert await avizo.describe() is False


async def test_notify_sends_title_message_and_button(fake):
    seen, _ = fake
    assert await avizo.notify(["u1"], "Due today: Bins", "Your reminder 'Bins' is due today.", "/tasks", "high")
    request = seen[0]
    assert str(request.url) == "https://avizo.example.com/api/v1/notifications"
    assert request.headers["authorization"] == "Bearer avizo_test"
    assert json.loads(request.content) == {
        "title": "Due today: Bins",
        "status": "info",
        "priority": "high",
        "to": {"users": ["u1"]},
        "user_message": "Your reminder 'Bins' is due today.",
        "actions": [{"label": "View reminders", "url": "/tasks"}],
    }


async def test_notify_fits_avizos_limits(fake):
    seen, _ = fake
    await avizo.notify(["u1"], "long\ntitle " * 40, "x" * 5000, "/calendar?date=2026-12-24", "shouting")
    sent = json.loads(seen[0].content)
    assert len(sent["title"]) == 140 and "\n" not in sent["title"]
    assert len(sent["user_message"]) == 4000
    assert sent["priority"] == "normal"
    assert sent["actions"] == [{"label": "View calendar", "url": "/calendar?date=2026-12-24"}]


async def test_no_button_without_an_address_for_nesto(fake, monkeypatch):
    seen, _ = fake
    monkeypatch.setattr(settings, "nesto_url", "")
    monkeypatch.setattr(settings, "cors_origins", ["http://localhost:5173"])
    await avizo.notify(["u1"], "Hello", "", "/tasks")
    assert "actions" not in json.loads(seen[0].content)


def test_public_url_falls_back_to_cors_origin(monkeypatch):
    monkeypatch.setattr(settings, "nesto_url", "")
    monkeypatch.setattr(settings, "cors_origins", ["http://localhost:5173", "https://nesto.example.com/"])
    assert avizo.public_url() == "https://nesto.example.com"


async def test_a_refusal_or_no_answer_is_not_an_error(fake, monkeypatch):
    _, answer = fake
    answer.update(status=422, body={"detail": "Unknown field"})
    assert await avizo.notify(["u1"], "Hello", "", "/tasks") is False

    def down(request):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(avizo, "transport", httpx.MockTransport(down))
    assert await avizo.notify(["u1"], "Hello", "", "/tasks") is False
    assert await avizo.describe() is False


async def test_describe_names_nesto_with_address_and_icon(fake):
    seen, answer = fake
    answer.update(status=200, body={"slug": "nesto"})
    assert await avizo.describe()
    request = seen[0]
    assert request.method == "PATCH" and request.url.path == "/api/v1/system"
    body = json.loads(request.content)
    assert body["name"] == "Nesto"
    assert body["base_url"] == "https://nesto.example.com"
    assert body["icon"].startswith("data:image/svg+xml;base64,")


async def test_what_goes_to_the_inbox_goes_to_avizo(fake):
    seen, _ = fake
    db, engine = await _make_db()
    try:
        await send_push_to_users(db, [USER_ID], "New notice", "Milk is out", "/notices", priority="low")
        await db.commit()
        await asyncio.gather(*avizo._pending)
    finally:
        await db.close()
        await engine.dispose()
    sent = json.loads(seen[0].content)
    assert sent["to"] == {"users": [USER_ID]}
    assert sent["priority"] == "low"
    assert sent["actions"] == [{"label": "View the board", "url": "/notices"}]


def test_avizo_url_must_be_an_address():
    with pytest.raises(ValueError):
        Settings(avizo_url="avizo.example.com")
    assert Settings(avizo_url="https://avizo.example.com/").avizo_url == "https://avizo.example.com"
