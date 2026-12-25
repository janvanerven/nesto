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


# --- For the systems that listen in (Céleste) ---------------------------------------

@pytest.fixture
def listening():
    """As Settings would have saved it: one other system also hears what Nesto tells a person."""
    from app.services import server_settings

    server_settings._saved["avizo_systems"] = ["celeste"]
    yield
    server_settings._saved.pop("avizo_systems", None)


async def test_a_system_that_listens_hears_what_it_is_and_what_it_is_about(fake, listening):
    seen, _ = fake
    assert await avizo.notify(["u1"], "Due today: Bins", "Your reminder 'Bins' is due today.", "/tasks", "high",
                              kind="reminder.due", about=avizo.about("reminder", "t-1"))
    assert json.loads(seen[0].content) == {
        "title": "Due today: Bins",
        "status": "info",
        "priority": "high",
        "to": {"users": ["u1"], "systems": ["celeste"]},
        "user_message": "Your reminder 'Bins' is due today.",
        "system_message": {"kind": "reminder.due", "about": [{"kind": "reminder", "id": "t-1"}]},
        "actions": [{"label": "View reminders", "url": "/tasks"}],
    }
    # Without saying what it is, it is still a kind a system can go by
    await avizo.notify(["u1"], "Hello", "", "/tasks")
    assert json.loads(seen[1].content)["system_message"] == {"kind": "nesto.other", "about": []}


def test_what_it_is_about_is_an_id_as_text():
    assert avizo.about("event", 12) == [{"kind": "event", "id": "12"}]
    assert avizo.about("notice", None) == []
    with pytest.raises(AssertionError):
        avizo.about("document", "d1")


async def test_a_kind_is_one_of_the_list(fake, listening):
    with pytest.raises(AssertionError):
        await avizo.notify(["u1"], "Hello", "", "/tasks", kind="made.up")


async def test_a_system_avizo_does_not_know_keeps_it_from_nobody(monkeypatch, listening):
    seen: list[dict] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)
        seen.append(sent)
        if "systems" in sent["to"]:
            return httpx.Response(422, json={"detail": "Unknown system: celeste"})
        return httpx.Response(201, json={"id": "n1"})

    monkeypatch.setattr(settings, "avizo_url", "https://avizo.example.com")
    monkeypatch.setattr(settings, "avizo_key", "avizo_test")
    monkeypatch.setattr(avizo, "transport", httpx.MockTransport(handle))
    assert await avizo.notify(["u1"], "Hello", "", "/tasks", kind="notice.new")
    assert [("systems" in s["to"], "system_message" in s) for s in seen] == [(True, True), (False, False)]


async def test_another_refusal_is_not_tried_twice(fake, listening):
    seen, answer = fake
    answer.update(status=422, body={"detail": "Title is too long"})
    assert await avizo.notify(["u1"], "Hello", "", "/tasks") is False
    assert len(seen) == 1


async def test_each_notification_says_its_kind(fake, listening, monkeypatch):
    """What the app sends by itself, with the id of what it is about."""
    from app.services import push_service, reminder_service

    sent: list[tuple] = []
    monkeypatch.setattr(avizo, "notify_soon", lambda user_id, *a, kind, about: sent.append((kind, about)))
    db, engine = await _make_db()
    try:
        await push_service.send_push_to_user(db, USER_ID, "Due today: Bins", "…", "/tasks", "high",
                                             "reminder.due", avizo.about("reminder", "t-1"))
    finally:
        await db.close()
        await engine.dispose()
    assert sent == [("reminder.due", [{"kind": "reminder", "id": "t-1"}])]
    assert {"reminder.due", "event.soon", "comment.mention", "notice.new", "nesto.test", "nesto.other"} == avizo.KINDS
    # Every kind but the fallback is sent somewhere in the app
    import inspect
    from app.routers import server_settings as settings_routes
    code = "".join(inspect.getsource(m) for m in (push_service, reminder_service, settings_routes))
    assert all(f'kind="{kind}"' in code for kind in avizo.KINDS - {"nesto.other"})


async def test_settings_name_the_systems(client):
    saved = await client.put("/api/settings/avizo/systems", json={"systems": "celeste, Other-One"})
    assert saved.status_code == 200 and saved.json()["avizo"]["systems"] == ["celeste", "other-one"]
    assert (await client.put("/api/settings/avizo/systems", json={"systems": "not a name!"})).status_code == 400
    assert (await client.put("/api/settings/avizo/systems", json={"systems": ""})).json()["avizo"]["systems"] == []
