"""Settings of the server live in the app: saved, sealed, env wins, taken over at start."""
import json

import httpx
import pytest
from sqlalchemy import select

from app import config
from app.config import Settings, settings
from app.models.household import HouseholdMember
from app.models.server_setting import ServerSetting
from app.services import avizo, mailer, net_guard, server_settings
from tests.conftest import HOUSEHOLD_ID, USER_ID

ENV_NAMES = (
    "avizo_url", "avizo_key", "celeste_url", "sekura_url", "smtp_host", "smtp_user", "smtp_password",
    "smtp_from", "vapid_private_key", "vapid_public_key", "caldav_allowed_hosts", "nesto_url",
)


@pytest.fixture(autouse=True)
def empty_environment(monkeypatch):
    for name in ENV_NAMES:
        monkeypatch.setattr(settings, name, "")
    for name in ("smtp_port", "smtp_use_tls", "digest_daily_hour", "digest_weekly_hour"):
        monkeypatch.setattr(settings, name, None)
    monkeypatch.setattr(settings, "oidc_redirect_uri", "https://nesto.example.com/callback")


@pytest.fixture
def fake_avizo(monkeypatch):
    seen: list[httpx.Request] = []
    answer = {"status": 200, "body": {"slug": "nesto"}}

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(answer["status"], json=answer["body"])

    monkeypatch.setattr(avizo, "transport", httpx.MockTransport(handle))
    return seen, answer


# --- who may ------------------------------------------------------------------

async def test_someone_who_is_not_the_first_owner_is_refused(client, db_session):
    member = await db_session.get(HouseholdMember, (HOUSEHOLD_ID, USER_ID))
    member.role = "member"
    await db_session.commit()
    assert (await client.get("/api/settings")).status_code == 403
    for method, path, body in (
        ("PUT", "/api/settings/avizo", {"url": "https://avizo.example.com", "key": "avizo_12345678"}),
        ("DELETE", "/api/settings/avizo", None),
        ("POST", "/api/settings/avizo/test", None),
        ("PUT", "/api/settings/celeste", {"url": "https://celeste.example.com"}),
        ("PUT", "/api/settings/sekura", {"url": "https://sekura.example.com"}),
        ("PUT", "/api/settings/email", {"host": "smtp.example.com"}),
        ("PUT", "/api/settings/digests", {"daily_hour": 7, "weekly_hour": 17}),
        ("PUT", "/api/settings/calendar", {"allowed_hosts": "nextcloud.lan"}),
    ):
        assert (await client.request(method, path, json=body)).status_code == 403, path
    assert server_settings.saved("celeste_url") is None


async def test_integrations_say_who_may_change_the_settings(client, db_session):
    from app.auth import decode_token
    from app.main import app

    app.dependency_overrides[decode_token] = lambda: {"sub": USER_ID}
    assert (await client.get("/api/auth/me/integrations")).json()["admin"] is True
    app.dependency_overrides[decode_token] = lambda: {"sub": "someone-else"}
    assert (await client.get("/api/auth/me/integrations")).json()["admin"] is False


# --- Avizo ----------------------------------------------------------------------

async def test_connecting_avizo_checks_saves_and_works_at_once(client, db_session, fake_avizo):
    seen, _ = fake_avizo
    assert not avizo.is_configured()
    response = await client.put("/api/settings/avizo", json={"url": "https://Avizo.example.com/", "key": "avizo_secret_1"})
    assert response.status_code == 200
    # Avizo was told who Nesto is, as at start
    assert seen[0].method == "PATCH" and str(seen[0].url) == "https://avizo.example.com/api/v1/system"
    assert seen[0].headers["authorization"] == "Bearer avizo_secret_1"
    assert json.loads(seen[0].content)["base_url"] == "https://nesto.example.com"
    # The key is not sent back, anywhere
    assert response.json()["avizo"] == {
        "url": "https://avizo.example.com", "key_set": True, "from_env": False, "nesto_url": "https://nesto.example.com",
    }
    assert "avizo_secret_1" not in response.text
    assert "avizo_secret_1" not in (await client.get("/api/settings")).text
    # Sealed in the database
    row = await db_session.get(ServerSetting, "avizo_key")
    assert "avizo_secret_1" not in row.value and row.updated_by == USER_ID
    # In force without a restart: notifications go out, the app and nginx are told the address
    assert await avizo.notify(["u1"], "Hello", "", "/tasks")
    assert seen[-1].headers["authorization"] == "Bearer avizo_secret_1"
    from app.auth import decode_token
    from app.main import app
    app.dependency_overrides[decode_token] = lambda: {"sub": USER_ID}
    assert (await client.get("/api/auth/me/links")).json()["avizo_url"] == "https://avizo.example.com"
    assert (await client.get("/api/page-policy")).headers["x-frame-src"] == "https://avizo.example.com"

    assert (await client.post("/api/settings/avizo/test")).json() == {"ok": True}
    assert json.loads(seen[-1].content)["to"] == {"users": [USER_ID]}

    # A new address with the key left empty keeps the saved key
    again = await client.put("/api/settings/avizo", json={"url": "https://avizo2.example.com", "key": ""})
    assert again.status_code == 200 and seen[-1].headers["authorization"] == "Bearer avizo_secret_1"

    assert (await client.delete("/api/settings/avizo")).json()["avizo"]["key_set"] is False
    assert not avizo.is_configured()
    assert (await client.get("/api/page-policy")).headers["x-frame-src"] == "'none'"
    assert await db_session.get(ServerSetting, "avizo_key") is None


async def test_a_wrong_key_or_address_is_not_saved(client, fake_avizo):
    _, answer = fake_avizo
    answer["status"] = 401
    response = await client.put("/api/settings/avizo", json={"url": "https://avizo.example.com", "key": "avizo_wrong_1"})
    assert response.status_code == 400 and "refuses this key" in response.json()["detail"]
    answer["status"] = 502
    response = await client.put("/api/settings/avizo", json={"url": "https://avizo.example.com", "key": "avizo_wrong_1"})
    assert response.status_code == 400 and "did not answer" in response.json()["detail"]
    for address in ("avizo.example.com", "ftp://avizo.example.com", "https://avizo.example.com/path",
                    "https://me:pw@avizo.example.com", "https://avizo.example.com' *", "https://a.example.com; script-src *"):
        assert (await client.put("/api/settings/avizo", json={"url": address, "key": "avizo_secret_1"})).status_code == 400
    assert not avizo.is_configured()


async def test_avizo_in_the_environment_wins_and_is_read_only(client, monkeypatch, fake_avizo):
    await client.put("/api/settings/avizo", json={"url": "https://saved.example.com", "key": "avizo_saved_12"})
    monkeypatch.setattr(settings, "avizo_url", "https://env.example.com")
    monkeypatch.setattr(settings, "avizo_key", "avizo_env_1234")
    assert server_settings.avizo() == server_settings.Avizo("https://env.example.com", "avizo_env_1234", True)
    view = (await client.get("/api/settings")).json()["avizo"]
    assert view["url"] == "https://env.example.com" and view["from_env"] is True
    assert (await client.put("/api/settings/avizo", json={"url": "https://x.example.com", "key": "avizo_other_1"})).status_code == 409
    assert (await client.delete("/api/settings/avizo")).status_code == 409
    assert server_settings.saved("avizo_url") == "https://saved.example.com"


# --- Céleste, Sekura ------------------------------------------------------------

async def test_celeste_address_is_saved_and_served(client, monkeypatch):
    from app.auth import decode_token
    from app.main import app
    app.dependency_overrides[decode_token] = lambda: {"sub": USER_ID}

    assert (await client.get("/api/auth/me/links")).json()["celeste_url"] == ""
    assert (await client.put("/api/settings/celeste", json={"url": "https://celeste.example.com/embed"})).status_code == 400
    assert (await client.put("/api/settings/celeste", json={"url": "https://celeste.example.com/"})).status_code == 200
    assert (await client.get("/api/auth/me/links")).json()["celeste_url"] == "https://celeste.example.com"
    assert (await client.get("/api/page-policy")).headers["x-frame-src"] == "https://celeste.example.com"

    monkeypatch.setattr(settings, "celeste_url", "https://env-celeste.example.com")
    assert (await client.get("/api/auth/me/links")).json()["celeste_url"] == "https://env-celeste.example.com"
    assert (await client.put("/api/settings/celeste", json={"url": ""})).status_code == 409
    monkeypatch.setattr(settings, "celeste_url", "")

    assert (await client.put("/api/settings/celeste", json={"url": ""})).status_code == 200
    assert (await client.get("/api/auth/me/links")).json()["celeste_url"] == ""


async def test_sekura_address_takes_effect_without_a_restart(client, monkeypatch):
    from app.auth import decode_token
    from app.main import app
    from app.services.sekura_service import SekuraService
    app.dependency_overrides[decode_token] = lambda: {"sub": USER_ID}
    monkeypatch.setattr(app.state, "httpx_client", httpx.AsyncClient(), raising=False)
    monkeypatch.setattr(app.state, "sekura", None, raising=False)

    assert (await client.get("/api/auth/me/integrations")).json()["documents"] is False
    assert (await client.put("/api/settings/sekura", json={"url": "javascript:alert(1)"})).status_code == 400
    assert (await client.put("/api/settings/sekura", json={"url": "https://sekura.example.com/"})).status_code == 200
    assert (await client.get("/api/auth/me/integrations")).json()["documents"] is True
    assert isinstance(app.state.sekura, SekuraService) and app.state.sekura.base_url == "https://sekura.example.com"
    await client.put("/api/settings/sekura", json={"url": "https://other.example.com"})
    assert (await client.get("/api/auth/me/sekura")).json()["available"] is True
    assert app.state.sekura.base_url == "https://other.example.com"
    await client.put("/api/settings/sekura", json={"url": ""})
    assert (await client.get("/api/auth/me/integrations")).json()["documents"] is False


# --- Email, digests, calendar hosts -------------------------------------------------

async def test_mail_server_is_saved_and_the_password_never_returned(client, db_session, monkeypatch):
    assert not mailer.is_configured()
    response = await client.put("/api/settings/email", json={
        "host": "smtp.example.com", "port": 465, "user": "nesto", "password": "p4ss word",
        "sender": "nesto@example.com", "use_tls": True,
    })
    assert response.status_code == 200 and "p4ss word" not in response.text
    assert response.json()["email"] == {
        "host": "smtp.example.com", "port": 465, "user": "nesto", "password_set": True,
        "sender": "nesto@example.com", "use_tls": True, "from_env": False,
    }
    assert "p4ss word" not in (await db_session.get(ServerSetting, "smtp_password")).value
    assert mailer.is_configured()

    sent = {}

    async def fake_send(msg, **kwargs):
        sent.update(kwargs, sender=msg["From"])

    monkeypatch.setattr(mailer.aiosmtplib, "send", fake_send)
    await mailer.send_email("a@example.com", "Hi", "text")
    assert sent["hostname"] == "smtp.example.com" and sent["port"] == 465 and sent["password"] == "p4ss word"
    assert sent["use_tls"] is True and sent["start_tls"] is False and sent["sender"] == "nesto@example.com"

    # An empty password keeps the saved one; remove_password takes it away
    await client.put("/api/settings/email", json={"host": "smtp2.example.com", "port": 587})
    assert server_settings.smtp().password == "p4ss word" and server_settings.smtp().host == "smtp2.example.com"
    await client.put("/api/settings/email", json={"host": "smtp2.example.com", "remove_password": True})
    assert server_settings.smtp().password == ""

    assert (await client.put("/api/settings/email", json={"host": "smtp example"})).status_code == 400
    assert (await client.put("/api/settings/email", json={"host": "smtp.example.com", "sender": "a@b\r\nBcc: x@y"})).status_code == 400

    monkeypatch.setattr(settings, "smtp_host", "env.example.com")
    assert server_settings.smtp().host == "env.example.com" and server_settings.smtp().port == 587
    assert (await client.put("/api/settings/email", json={"host": "x.example.com"})).status_code == 409
    monkeypatch.setattr(settings, "smtp_host", "")

    await client.put("/api/settings/email", json={"host": ""})
    assert not mailer.is_configured() and server_settings.saved("smtp_user") is None


async def test_digest_hours(client, monkeypatch):
    assert (server_settings.digest_daily_hour(), server_settings.digest_weekly_hour()) == (6, 18)
    assert (await client.put("/api/settings/digests", json={"daily_hour": 24, "weekly_hour": 1})).status_code == 422
    assert (await client.put("/api/settings/digests", json={"daily_hour": 7, "weekly_hour": 20})).status_code == 200
    assert (server_settings.digest_daily_hour(), server_settings.digest_weekly_hour()) == (7, 20)
    monkeypatch.setattr(settings, "digest_daily_hour", 5)
    assert server_settings.digest_daily_hour() == 5
    assert (await client.get("/api/settings")).json()["digests"] == {"daily_hour": 5, "weekly_hour": 20, "from_env": True}
    assert (await client.put("/api/settings/digests", json={"daily_hour": 7, "weekly_hour": 20})).status_code == 409


async def test_calendar_hosts_follow_the_saved_value(client, monkeypatch):
    monkeypatch.setattr(net_guard.socket, "getaddrinfo", lambda host, *a, **k: [(0, 0, 0, "", ("192.168.1.20", 0))])
    with pytest.raises(ValueError):
        net_guard.check_caldav_url("https://nextcloud.lan/dav")
    assert (await client.put("/api/settings/calendar", json={"allowed_hosts": "next cloud/!"})).status_code == 400
    response = await client.put("/api/settings/calendar", json={"allowed_hosts": " NextCloud.lan, 192.168.1.0/24 "})
    assert response.json()["calendar"] == {"allowed_hosts": "nextcloud.lan,192.168.1.0/24", "from_env": False}
    net_guard.check_caldav_url("http://nextcloud.lan/dav")
    net_guard.check_caldav_url("https://other.lan/dav")
    await client.put("/api/settings/calendar", json={"allowed_hosts": ""})
    with pytest.raises(ValueError):
        net_guard.check_caldav_url("https://other.lan/dav")
    monkeypatch.setattr(settings, "caldav_allowed_hosts", "other.lan")
    net_guard.check_caldav_url("http://other.lan/dav")
    assert (await client.put("/api/settings/calendar", json={"allowed_hosts": "x.lan"})).status_code == 409


# --- At start ---------------------------------------------------------------------

async def test_the_environment_is_taken_over_once(db_session, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{tmp_path}/nesto.db")
    for name, value in {
        "avizo_url": "https://avizo.example.com", "avizo_key": "avizo_env_1234",
        "celeste_url": "https://celeste.example.com/", "sekura_url": "https://sekura.example.com/",
        "smtp_host": "smtp.example.com", "smtp_password": "pw", "smtp_from": "nesto@example.com",
        "smtp_use_tls": True, "digest_daily_hour": 7, "caldav_allowed_hosts": "nextcloud.lan, 10.0.0.0/8",
        "vapid_private_key": "env-private", "vapid_public_key": "env-public",
    }.items():
        monkeypatch.setattr(settings, name, value)

    adopted = await server_settings.adopt_environment(db_session)
    assert adopted == [
        "SECRET_KEY", "OIDC_ISSUER_URL", "OIDC_CLIENT_ID", "OIDC_REDIRECT_URI", "AVIZO_URL", "AVIZO_KEY", "CELESTE_URL", "SEKURA_URL", "SMTP_*",
        "DIGEST_DAILY_HOUR", "CALDAV_ALLOWED_HOSTS", "VAPID_PRIVATE_KEY", "VAPID_PUBLIC_KEY",
    ]
    assert (tmp_path / "secret_key").read_text() == settings.secret_key
    assert await server_settings.ensure_vapid_keys(db_session) is False
    assert await server_settings.adopt_environment(db_session) == []

    # The lines are removed from .env, Nesto starts again: nothing is lost
    for name in ENV_NAMES:
        monkeypatch.setattr(settings, name, "")
    for name in ("smtp_use_tls", "digest_daily_hour"):
        monkeypatch.setattr(settings, name, None)
    server_settings.forget_all()
    await server_settings.load(db_session)
    assert server_settings.avizo() == server_settings.Avizo("https://avizo.example.com", "avizo_env_1234", False)
    assert server_settings.celeste_url() == "https://celeste.example.com"
    assert server_settings.sekura_url() == "https://sekura.example.com"
    assert server_settings.smtp() == server_settings.Smtp(
        "smtp.example.com", 587, "", "pw", "nesto@example.com", True, False)
    assert server_settings.digest_daily_hour() == 7
    assert server_settings.caldav_allowed_hosts() == "nextcloud.lan,10.0.0.0/8"
    assert (server_settings.vapid_private_key(), server_settings.vapid_public_key()) == ("env-private", "env-public")
    rows = {row.key: row.value for row in (await db_session.execute(select(ServerSetting))).scalars()}
    for secret, plain in (("avizo_key", "avizo_env_1234"), ("smtp_password", "pw"), ("vapid_private_key", "env-private")):
        assert plain not in rows[secret]


async def test_what_is_saved_is_not_overwritten_by_the_environment(db_session, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{tmp_path}/nesto.db")
    await server_settings.save(db_session, {"celeste_url": "https://saved.example.com"})
    monkeypatch.setattr(settings, "celeste_url", "https://env.example.com")
    assert "CELESTE_URL" not in await server_settings.adopt_environment(db_session)
    assert server_settings.saved("celeste_url") == "https://saved.example.com"
    assert server_settings.celeste_url() == "https://env.example.com"  # and still the environment wins


async def test_push_keys_are_made_at_first_start(db_session):
    from py_vapid import Vapid

    assert server_settings.vapid_private_key() == ""
    assert await server_settings.ensure_vapid_keys(db_session) is True
    private, public = server_settings.vapid_private_key(), server_settings.vapid_public_key()
    # The pair fits: what the browser subscribes with is what pywebpush signs with
    from cryptography.hazmat.primitives import serialization
    raw = Vapid.from_string(private).public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    assert server_settings._b64url(raw) == public and len(raw) == 65
    assert await server_settings.ensure_vapid_keys(db_session) is False
    server_settings.forget_all()
    await server_settings.load(db_session)
    assert server_settings.vapid_private_key() == private


async def test_a_setting_sealed_with_another_key_is_skipped_not_fatal(db_session):
    db_session.add(ServerSetting(key="avizo_key", value="gAAAAAnot-ours"))
    db_session.add(ServerSetting(key="avizo_url", value=json.dumps("https://avizo.example.com")))
    await db_session.commit()
    await server_settings.load(db_session)
    assert server_settings.avizo().key == "" and not avizo.is_configured()


# --- The key that seals ----------------------------------------------------------------

@pytest.fixture
def key_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{tmp_path}/data/nesto.db")
    monkeypatch.setattr(config, "_generated", None)
    return tmp_path / "data"


def test_key_is_made_once_and_kept(key_folder, monkeypatch):
    monkeypatch.setattr(settings, "secret_key", "")
    first = config.secret_key()
    assert len(first) >= 64 and (key_folder / "secret_key").read_text() == first
    assert (key_folder / "secret_key").stat().st_mode & 0o777 == 0o600
    monkeypatch.setattr(config, "_generated", None)  # a restart
    assert config.secret_key() == first


def test_key_from_the_environment_wins_and_is_kept_exactly(key_folder, monkeypatch):
    env_key = "E" * 40 + " with spaces+/= "
    monkeypatch.setattr(settings, "secret_key", env_key)
    assert config.secret_key() == env_key and not (key_folder / "secret_key").exists()
    assert config.adopt_secret_key() is True and config.adopt_secret_key() is False
    # The line goes from .env: the same key, byte for byte, so what was sealed still opens
    monkeypatch.setattr(settings, "secret_key", "")
    assert config.secret_key() == env_key


def test_another_key_in_the_environment_keeps_the_earlier_one_aside(key_folder, monkeypatch):
    monkeypatch.setattr(settings, "secret_key", "")
    made = config.secret_key()
    monkeypatch.setattr(settings, "secret_key", "N" * 40)
    assert config.adopt_secret_key() is True
    assert (key_folder / "secret_key").read_text() == "N" * 40
    assert (key_folder / "secret_key.previous").read_text() == made


def test_a_folder_that_cant_keep_the_key_stops_the_start(monkeypatch, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("")
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{blocker}/data/nesto.db")
    monkeypatch.setattr(settings, "secret_key", "")
    monkeypatch.setattr(config, "_generated", None)
    with pytest.raises(RuntimeError):
        config.secret_key()


def test_settings_start_with_an_empty_environment_but_for_sign_in(monkeypatch):
    monkeypatch.delenv("SECRET_KEY")
    fresh = Settings(_env_file=None, oidc_issuer_url="https://auth.example.com", oidc_client_id="nesto")
    assert fresh.secret_key == "" and fresh.smtp_port is None
    with pytest.raises(ValueError):
        Settings(_env_file=None, oidc_issuer_url="https://auth.example.com", oidc_client_id="nesto", secret_key="short")
    assert Settings(_env_file=None, oidc_issuer_url="x", oidc_client_id="y", smtp_port="", digest_daily_hour="").smtp_port is None


def test_public_address_comes_from_sign_in_unless_given(monkeypatch):
    assert server_settings.public_url() == "https://nesto.example.com"
    monkeypatch.setattr(settings, "nesto_url", "https://home.example.com/")
    assert server_settings.public_url() == "https://home.example.com"
    monkeypatch.setattr(settings, "nesto_url", "")
    monkeypatch.setattr(settings, "oidc_redirect_uri", "http://localhost:5173/callback")
    monkeypatch.setattr(settings, "cors_origins", ["http://localhost:5173"])
    assert server_settings.public_url() == ""


async def test_page_policy_names_the_sign_in_provider(client, monkeypatch):
    monkeypatch.setattr(settings, "oidc_issuer_url", "https://auth.example.com/application/o/nesto/")
    headers = (await client.get("/api/page-policy")).headers
    assert headers["x-connect-src"] == "https://auth.example.com" and headers["x-frame-src"] == "'none'"
