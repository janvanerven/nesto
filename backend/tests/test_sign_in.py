"""Sign-in is set in the app: the backup code, set-up sessions, the provider."""
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from httpx import ASGITransport, AsyncClient

from app import auth
from app.config import Settings, settings
from app.routers import server_settings as settings_routes
from app.services import server_settings, setup_session
from app.services.setup_session import backup, throttle
from tests.conftest import HOUSEHOLD_ID, USER_ID

ISSUER = "https://auth.example.com/application/o/nesto/"


@pytest.fixture(autouse=True)
def nothing_in_the_environment(monkeypatch):
    """A fresh install: no sign-in anywhere, a new code, nobody locked out."""
    for name in ("oidc_issuer_url", "oidc_client_id", "oidc_redirect_uri", "nesto_url"):
        monkeypatch.setattr(settings, name, "")
    monkeypatch.setattr(settings, "cors_origins", ["http://localhost:5173"])
    backup.renew()
    throttle._failures.clear()
    yield
    throttle._failures.clear()


@pytest.fixture
async def visitor(db_session):
    """The app as a browser reaches it: real sign-in checks, only the database swapped."""
    from app.database import get_db
    from app.main import app

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def provider(monkeypatch):
    """A sign-in provider that answers discovery."""
    answer = {"status": 200, "issuer": ISSUER}
    seen: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(answer["status"], json={"issuer": answer["issuer"], "jwks_uri": "https://auth.example.com/jwks"})

    monkeypatch.setattr(settings_routes, "discovery_transport", httpx.MockTransport(handle))
    return seen, answer


@pytest.fixture
def person(monkeypatch):
    """Tokens as the provider would give them, for whoever is asked for."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    asked: list[str] = []

    class Keys:
        def get_signing_keys(self, refresh=False):
            return [type("K", (), {"key_id": "k1", "key": key.public_key()})()]

    async def keys_for(issuer):
        asked.append(issuer)
        return Keys()

    monkeypatch.setattr(auth, "_get_jwks_client", keys_for)

    def headers(sub=USER_ID, iss=ISSUER, aud="nesto"):
        now = int(time.time())
        body = {"sub": sub, "iss": iss, "aud": aud, "iat": now, "exp": now + 600}
        return {"Authorization": "Bearer " + jwt.encode(body, key, algorithm="RS256", headers={"kid": "k1"})}

    headers.asked = asked
    return headers


async def setup_headers(visitor) -> dict:
    response = await visitor.post("/api/sign-in/code", json={"code": backup.value})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


# --- A fresh start ---------------------------------------------------------------

def test_nothing_has_to_be_in_the_environment(monkeypatch):
    for name in ("SECRET_KEY", "OIDC_ISSUER_URL", "OIDC_CLIENT_ID"):
        monkeypatch.delenv(name, raising=False)
    fresh = Settings(_env_file=None)
    assert fresh.oidc_issuer_url == "" and fresh.oidc_client_id == "" and fresh.secret_key == ""


async def test_before_sign_in_is_set_up_there_is_only_the_code(visitor):
    assert (await visitor.get("/api/sign-in")).json() == {"oidc": None, "code": True}
    # Nobody is a person yet: any token is refused, without asking a provider
    response = await visitor.get("/api/auth/me", headers={"Authorization": "Bearer anything"})
    assert response.status_code == 401
    assert (await visitor.get("/api/settings")).status_code == 401


# --- The backup code ----------------------------------------------------------------

async def test_the_code_starts_a_set_up_session(visitor):
    headers = await setup_headers(visitor)
    view = await visitor.get("/api/settings", headers=headers)
    assert view.status_code == 200 and view.json()["sign_in"] == {
        "issuer": "", "client_id": "", "public_url": "", "from_env": False,
    }
    # Spaces around a pasted code are fine
    assert (await visitor.post("/api/sign-in/code", json={"code": f"  {backup.value}\n"})).status_code == 200


async def test_wrong_codes_lock_the_address_out(visitor):
    here = {"X-Real-IP": "203.0.113.7"}
    for _ in range(5):
        assert (await visitor.post("/api/sign-in/code", json={"code": "wrong"}, headers=here)).status_code == 401
    # Locked out now, the right code included
    locked = await visitor.post("/api/sign-in/code", json={"code": backup.value}, headers=here)
    assert locked.status_code == 429 and "15 minutes" in locked.json()["detail"]
    # Another visitor is not: the limit is per address, as nginx names it
    other = await visitor.post("/api/sign-in/code", json={"code": backup.value}, headers={"X-Real-IP": "203.0.113.8"})
    assert other.status_code == 200


async def test_a_right_code_forgets_earlier_mistakes(visitor):
    for _ in range(4):
        await visitor.post("/api/sign-in/code", json={"code": "wrong"})
    assert (await visitor.post("/api/sign-in/code", json={"code": backup.value})).status_code == 200
    for _ in range(4):
        assert (await visitor.post("/api/sign-in/code", json={"code": "wrong"})).status_code == 401
    assert (await visitor.post("/api/sign-in/code", json={"code": backup.value})).status_code == 200


def test_the_address_header_is_only_believed_from_inside():
    class Request:
        def __init__(self, peer, real_ip):
            self.client = type("C", (), {"host": peer})()
            self.headers = {"x-real-ip": real_ip}

    assert setup_session.client_address(Request("172.18.0.5", "203.0.113.7")) == "203.0.113.7"
    assert setup_session.client_address(Request("8.8.8.8", "203.0.113.7")) == "8.8.8.8"
    assert setup_session.client_address(Request("172.18.0.5", "not an address")) == "172.18.0.5"


async def test_the_code_runs_out_and_is_new_at_every_start(visitor, monkeypatch):
    headers = await setup_headers(visitor)
    old = backup.value
    monkeypatch.setattr(backup, "expires_at", time.time() - 1)
    out = await visitor.post("/api/sign-in/code", json={"code": old})
    assert out.status_code == 401 and "run out" in out.json()["detail"]
    backup.renew()  # Nesto starts again
    assert backup.value != old
    assert (await visitor.post("/api/sign-in/code", json={"code": old})).status_code == 401
    # Sessions from before the restart are over too
    assert (await visitor.get("/api/settings", headers=headers)).status_code == 401


async def test_the_code_is_only_in_memory_and_in_the_log(monkeypatch):
    said: list[str] = []
    monkeypatch.setattr(setup_session.logger, "warning", lambda text, *args: said.append(text % args))
    setup_session.announce_if_enabled()
    assert backup.value in said[0] and "24 hours" in said[0]
    assert not hasattr(backup, "path") and server_settings.saved("backup_code") is None


async def test_a_set_up_session_cant_be_forged(visitor):
    now = int(time.time())
    claims = {"sub": setup_session.SETUP, "typ": "nesto-setup", "iat": now, "exp": now + 600}
    for token in (
        jwt.encode(claims, "a" * 64, algorithm="HS256"),          # SECRET_KEY, were it known
        jwt.encode(claims, b"\0" * 32, algorithm="HS256"),
        jwt.encode({**claims, "typ": "other"}, backup._signing_key, algorithm="HS256"),
        jwt.encode({**claims, "exp": now - 5}, backup._signing_key, algorithm="HS256"),
    ):
        assert (await visitor.get("/api/settings", headers={"Authorization": f"Bearer {token}"})).status_code == 401


# --- What a set-up session reaches ------------------------------------------------------

OPEN_TO_SETUP = ("/api/settings", "/api/sign-in", "/api/health", "/api/page-policy")
# Opened by a secret link of its own, not by being signed in (the calendar feed)
OPEN_BY_LINK = ("/api/calendar/feed/{token}.ics",)


async def test_a_set_up_session_reaches_nobodys_data(visitor, provider, monkeypatch):
    """Every route of the app, tried with a set-up session: only settings answer."""
    from app.main import app

    # Documents switched on, so those routes get as far as asking who is there
    monkeypatch.setattr(app.state, "sekura", object(), raising=False)

    headers = await setup_headers(visitor)

    tried = 0
    for route in app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/") or path.startswith(OPEN_TO_SETUP) or path in OPEN_BY_LINK:
            continue
        url = path.replace("{household_id}", HOUSEHOLD_ID)
        while "{" in url:
            url = url[:url.index("{")] + "x" + url[url.index("}") + 1:]
        for method in route.methods - {"HEAD", "OPTIONS"}:
            response = await visitor.request(method, url, headers=headers, json={})
            assert response.status_code == 401, f"{method} {path} answered {response.status_code}"
            tried += 1
    assert tried > 100  # the whole app, not a handful

    # And once single sign-on is saved, the session is over: it reaches nothing at all
    assert (await visitor.get("/api/settings", headers=headers)).status_code == 200
    saved = await visitor.put("/api/settings/sign-in", headers=headers, json={"issuer": ISSUER, "client_id": "nesto"})
    assert saved.status_code == 200
    assert (await visitor.get("/api/settings", headers=headers)).status_code == 401
    assert (await visitor.put("/api/settings/celeste", headers=headers, json={"url": ""})).status_code == 401


async def test_a_set_up_session_changes_settings_but_is_nobody(visitor, db_session):
    from app.models.server_setting import ServerSetting

    headers = await setup_headers(visitor)
    saved = await visitor.put("/api/settings/celeste", headers=headers, json={"url": "https://celeste.example.com"})
    assert saved.status_code == 200 and server_settings.celeste_url() == "https://celeste.example.com"
    assert (await db_session.get(ServerSetting, "celeste_url")).updated_by == "backup-code"
    # Not a person: nothing to send a test notification to, no user row made
    assert (await visitor.post("/api/settings/avizo/test", headers=headers)).status_code == 409
    from app.models.user import User
    assert await db_session.get(User, "backup-code") is None


# --- The provider -------------------------------------------------------------------

async def test_a_provider_is_checked_saved_and_used_without_a_restart(visitor, provider, person):
    seen, answer = provider
    headers = await setup_headers(visitor)

    answer["status"] = 404
    typo = await visitor.put("/api/settings/sign-in", headers=headers, json={"issuer": "https://auth.example.com/o/nest", "client_id": "nesto"})
    assert typo.status_code == 400 and "did not answer" in typo.json()["detail"]
    answer["status"] = 200
    other = await visitor.put("/api/settings/sign-in", headers=headers, json={"issuer": "https://auth.example.com/other", "client_id": "nesto"})
    assert other.status_code == 400 and "another provider" in other.json()["detail"]
    for body in (
        {"issuer": "http://auth.example.com/application/o/nesto/", "client_id": "nesto"},   # not https
        {"issuer": "https://me:pw@auth.example.com/", "client_id": "nesto"},
        {"issuer": ISSUER, "client_id": ""},
        {"issuer": ISSUER, "client_id": "nesto", "public_url": "https://nesto.example.com/app"},
    ):
        assert (await visitor.put("/api/settings/sign-in", headers=headers, json=body)).status_code == 400
    # Nothing was saved, so the code is still the way in
    assert (await visitor.get("/api/sign-in")).json() == {"oidc": None, "code": True}

    # Given without the last slash; saved as the provider names itself
    done = await visitor.put("/api/settings/sign-in", headers=headers, json={
        "issuer": ISSUER.rstrip("/"), "client_id": "nesto", "public_url": "https://nesto.example.com/",
    })
    assert done.status_code == 200 and seen[-1] == ISSUER + ".well-known/openid-configuration"
    assert done.json()["sign_in"] == {
        "issuer": ISSUER, "client_id": "nesto", "public_url": "https://nesto.example.com", "from_env": False,
    }
    # At once: the app is told, the page may reach the provider, Avizo hears Nesto's address
    assert (await visitor.get("/api/sign-in")).json() == {"oidc": {"authority": ISSUER, "client_id": "nesto"}, "code": False}
    assert (await visitor.get("/api/page-policy")).headers["x-connect-src"] == "https://auth.example.com"
    assert server_settings.public_url() == "https://nesto.example.com"

    # ... and a person's token from that provider is taken
    me = await visitor.get("/api/auth/me", headers=person())
    assert me.status_code == 200 and me.json()["id"] == USER_ID and person.asked == [ISSUER]
    for wrong in (person(iss="https://evil.example.com/"), person(aud="another-app")):
        assert (await visitor.get("/api/auth/me", headers=wrong)).status_code == 401
    # That person owns the first household, so the settings are theirs now
    assert (await visitor.get("/api/settings", headers=person())).status_code == 200
    assert (await visitor.get("/api/settings", headers=person(sub="someone-else"))).status_code == 403


async def test_with_a_provider_the_code_is_off(visitor, provider, person, monkeypatch):
    headers = await setup_headers(visitor)
    code = backup.value
    await visitor.put("/api/settings/sign-in", headers=headers, json={"issuer": ISSUER, "client_id": "nesto"})

    refused = await visitor.post("/api/sign-in/code", json={"code": code})
    assert refused.status_code == 403 and "not in use" in refused.json()["detail"]
    assert not backup.matches(code)
    # A start with a provider prints no code
    said: list[str] = []
    monkeypatch.setattr(setup_session.logger, "warning", lambda text, *args: said.append(text % args))
    setup_session.announce_if_enabled()
    assert said == []

    # The owner of the first household takes single sign-on away in Settings:
    # at that moment a new code is printed, and it works without a restart
    assert (await visitor.delete("/api/settings/sign-in", headers=person())).status_code == 200
    assert len(said) == 1 and backup.value in said[0] and backup.value != code
    assert (await visitor.get("/api/auth/me", headers=person())).status_code == 401
    assert (await visitor.post("/api/sign-in/code", json={"code": code})).status_code == 401
    assert (await visitor.post("/api/sign-in/code", json={"code": backup.value})).status_code == 200


async def test_a_wrong_provider_is_reset_from_the_container(visitor, provider, db_session, monkeypatch):
    """Saved, but nobody can sign in with it: remove it with the command, restart, and the code is back."""
    from contextlib import asynccontextmanager

    from app import reset_sign_in
    from app.models.server_setting import ServerSetting

    headers = await setup_headers(visitor)
    await visitor.put("/api/settings/sign-in", headers=headers, json={"issuer": ISSUER, "client_id": "wrong-client"})
    await visitor.put("/api/settings/celeste", headers=headers, json={"url": "https://celeste.example.com"})  # too late: 401
    assert (await visitor.post("/api/sign-in/code", json={"code": backup.value})).status_code == 403

    @asynccontextmanager
    async def this_database():
        yield db_session

    monkeypatch.setattr(reset_sign_in, "async_session", this_database)
    assert await reset_sign_in.reset() == 1
    assert await db_session.get(ServerSetting, "sign_in") is None
    assert await reset_sign_in.reset() == 0

    # The restart: what is saved is read again, and a code is printed
    said: list[str] = []
    monkeypatch.setattr(setup_session.logger, "warning", lambda text, *args: said.append(text % args))
    server_settings.forget_all()
    await server_settings.load(db_session)
    setup_session.announce_if_enabled()
    assert len(said) == 1 and backup.value in said[0]
    again = await setup_headers(visitor)
    fixed = await visitor.put("/api/settings/sign-in", headers=again, json={"issuer": ISSUER, "client_id": "nesto"})
    assert fixed.status_code == 200 and server_settings.sign_in().client_id == "nesto"


async def test_the_key_set_is_fetched_again_for_another_provider(monkeypatch):
    fetched: list[str] = []

    class Answer:
        def raise_for_status(self):
            pass

        def json(self):
            return {"jwks_uri": "https://auth.example.com/jwks"}

    def get(url, **kwargs):
        fetched.append(url)
        return Answer()

    monkeypatch.setattr(auth.httpx, "get", get)
    monkeypatch.setattr(auth, "_jwks_client", None)
    monkeypatch.setattr(auth, "_jwks_issuer", None)
    first = await auth._get_jwks_client("https://one.example.com/")
    assert await auth._get_jwks_client("https://one.example.com/") is first
    assert await auth._get_jwks_client("https://two.example.com") is not first
    assert fetched == [
        "https://one.example.com/.well-known/openid-configuration",
        "https://two.example.com/.well-known/openid-configuration",
    ]


async def test_sign_in_from_the_environment_wins_and_is_read_only(visitor, provider, person, monkeypatch):
    headers = await setup_headers(visitor)
    await visitor.put("/api/settings/sign-in", headers=headers, json={"issuer": ISSUER, "client_id": "saved"})
    # An older setup: everything in .env, exactly as before
    env_issuer = "https://env.example.com/o/nesto/"
    monkeypatch.setattr(settings, "oidc_issuer_url", env_issuer)
    monkeypatch.setattr(settings, "oidc_client_id", "from-env")
    monkeypatch.setattr(settings, "oidc_redirect_uri", "https://nesto.example.com/callback")
    assert (await visitor.get("/api/sign-in")).json() == {
        "oidc": {"authority": env_issuer, "client_id": "from-env"}, "code": False,
    }
    assert server_settings.public_url() == "https://nesto.example.com"
    owner = person(iss=env_issuer, aud="from-env")
    view = (await visitor.get("/api/settings", headers=owner)).json()["sign_in"]
    assert view == {
        "issuer": env_issuer, "client_id": "from-env", "public_url": "https://nesto.example.com", "from_env": True,
    }
    assert (await visitor.put("/api/settings/sign-in", headers=owner, json={"issuer": ISSUER, "client_id": "x"})).status_code == 409
    assert (await visitor.delete("/api/settings/sign-in", headers=owner)).status_code == 409
    # No code beside a provider from the environment either
    assert (await visitor.post("/api/sign-in/code", json={"code": backup.value})).status_code == 403


async def test_an_upgraded_install_is_run_by_the_first_households_owner(visitor, db_session, person, monkeypatch, tmp_path):
    """Sign-in came from the old .env: the code never works there, and someone can still change everything."""
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{tmp_path}/nesto.db")
    monkeypatch.setattr(settings, "oidc_issuer_url", ISSUER)
    monkeypatch.setattr(settings, "oidc_client_id", "nesto")
    monkeypatch.setattr(settings, "oidc_redirect_uri", "https://nesto.example.com/callback")
    await server_settings.adopt_environment(db_session)
    said: list[str] = []
    monkeypatch.setattr(setup_session.logger, "warning", lambda text, *args: said.append(text % args))
    setup_session.announce_if_enabled()
    assert said == []
    assert (await visitor.post("/api/sign-in/code", json={"code": backup.value})).status_code == 403

    # With the .env still there: the owner sees the settings, and changes all but what the environment gives
    assert (await visitor.get("/api/settings", headers=person())).json()["sign_in"]["from_env"] is True
    assert (await visitor.put("/api/settings/celeste", headers=person(), json={"url": "https://celeste.example.com"})).status_code == 200

    # The .env goes, Nesto restarts: same provider, still no code, and now sign-in is theirs to change too
    for name in ("oidc_issuer_url", "oidc_client_id", "oidc_redirect_uri"):
        monkeypatch.setattr(settings, name, "")
    server_settings.forget_all()
    await server_settings.load(db_session)
    setup_session.announce_if_enabled()
    assert said == [] and not setup_session.enabled()
    assert (await visitor.get("/api/auth/me", headers=person())).status_code == 200
    view = (await visitor.get("/api/settings", headers=person())).json()
    assert view["sign_in"] == {"issuer": ISSUER, "client_id": "nesto", "public_url": "https://nesto.example.com", "from_env": False}
    assert (await visitor.put("/api/settings/digests", headers=person(), json={"daily_hour": 7, "weekly_hour": 19})).status_code == 200
    # Nobody else may
    assert (await visitor.get("/api/settings", headers=person(sub="a-housemate"))).status_code == 403


async def test_tokens_are_checked_against_the_environment_as_before(monkeypatch):
    monkeypatch.setattr(settings, "oidc_issuer_url", "https://env.example.com/o/nesto/")
    monkeypatch.setattr(settings, "oidc_client_id", "from-env")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class Keys:
        def get_signing_keys(self, refresh=False):
            return [type("K", (), {"key_id": "k1", "key": key.public_key()})()]

    async def keys_for(issuer):
        assert issuer == "https://env.example.com/o/nesto/"
        return Keys()

    monkeypatch.setattr(auth, "_get_jwks_client", keys_for)
    now = int(time.time())
    good = jwt.encode({"sub": "u1", "iss": "https://env.example.com/o/nesto/", "aud": "from-env", "iat": now, "exp": now + 60},
                      key, algorithm="RS256", headers={"kid": "k1"})
    assert (await auth.decode_token(HTTPAuthorizationCredentials(scheme="Bearer", credentials=good)))["sub"] == "u1"
    with pytest.raises(HTTPException):
        await auth.decode_token(HTTPAuthorizationCredentials(scheme="Bearer", credentials=backup.new_session()))
    assert not backup.accepts(backup.new_session())  # no set-up sessions beside a provider


async def test_sign_in_from_the_environment_is_taken_over(db_session, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{tmp_path}/nesto.db")
    monkeypatch.setattr(settings, "oidc_issuer_url", ISSUER)
    monkeypatch.setattr(settings, "oidc_client_id", "nesto")
    monkeypatch.setattr(settings, "oidc_redirect_uri", "https://nesto.example.com/callback")
    adopted = await server_settings.adopt_environment(db_session)
    assert {"OIDC_ISSUER_URL", "OIDC_CLIENT_ID", "OIDC_REDIRECT_URI"} <= set(adopted)
    # The .env file goes; Nesto starts again
    for name in ("oidc_issuer_url", "oidc_client_id", "oidc_redirect_uri"):
        monkeypatch.setattr(settings, name, "")
    server_settings.forget_all()
    await server_settings.load(db_session)
    assert server_settings.sign_in() == server_settings.SignIn(ISSUER, "nesto", "https://nesto.example.com", False)
