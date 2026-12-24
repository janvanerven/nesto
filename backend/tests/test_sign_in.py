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
    assert (await visitor.get("/api/sign-in")).json() == {"oidc": None}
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
    backup.announce()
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
    # With sign-in set up too, so that a person's token would be looked at
    await visitor.put("/api/settings/sign-in", headers=headers, json={"issuer": ISSUER, "client_id": "nesto"})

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

async def test_a_provider_is_checked_saved_and_used_without_a_restart(visitor, provider, monkeypatch):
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
    assert (await visitor.get("/api/sign-in")).json() == {"oidc": None}

    # Given without the last slash; saved as the provider names itself
    done = await visitor.put("/api/settings/sign-in", headers=headers, json={
        "issuer": ISSUER.rstrip("/"), "client_id": "nesto", "public_url": "https://nesto.example.com/",
    })
    assert done.status_code == 200 and seen[-1] == ISSUER + ".well-known/openid-configuration"
    assert done.json()["sign_in"] == {
        "issuer": ISSUER, "client_id": "nesto", "public_url": "https://nesto.example.com", "from_env": False,
    }
    # At once: the app is told, the page may reach the provider, Avizo hears Nesto's address
    assert (await visitor.get("/api/sign-in")).json() == {"oidc": {"authority": ISSUER, "client_id": "nesto"}}
    assert (await visitor.get("/api/page-policy")).headers["x-connect-src"] == "https://auth.example.com"
    assert server_settings.public_url() == "https://nesto.example.com"

    # ... and a person's token from that provider is taken
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    asked: list[str] = []

    class Keys:
        def get_signing_keys(self, refresh=False):
            return [type("K", (), {"key_id": "k1", "key": key.public_key()})()]

    async def keys_for(issuer):
        asked.append(issuer)
        return Keys()

    monkeypatch.setattr(auth, "_get_jwks_client", keys_for)
    now = int(time.time())

    def token(**claims):
        body = {"sub": USER_ID, "iss": ISSUER, "aud": "nesto", "iat": now, "exp": now + 600, **claims}
        return jwt.encode(body, key, algorithm="RS256", headers={"kid": "k1"})

    me = await visitor.get("/api/auth/me", headers={"Authorization": f"Bearer {token()}"})
    assert me.status_code == 200 and me.json()["id"] == USER_ID and asked == [ISSUER]
    for wrong in (token(iss="https://evil.example.com/"), token(aud="another-app")):
        assert (await visitor.get("/api/auth/me", headers={"Authorization": f"Bearer {wrong}"})).status_code == 401
    # That person owns the first household, so the settings are theirs too
    assert (await visitor.get("/api/settings", headers={"Authorization": f"Bearer {token()}"})).status_code == 200
    assert (await visitor.get("/api/settings", headers={"Authorization": f"Bearer {token(sub='someone-else')}"})).status_code == 403

    # Removed again: only the code is left, and it still works
    assert (await visitor.delete("/api/settings/sign-in", headers=headers)).status_code == 200
    assert (await visitor.get("/api/auth/me", headers={"Authorization": f"Bearer {token()}"})).status_code == 401
    assert (await visitor.post("/api/sign-in/code", json={"code": backup.value})).status_code == 200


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


async def test_sign_in_from_the_environment_wins_and_is_read_only(visitor, provider, monkeypatch):
    headers = await setup_headers(visitor)
    await visitor.put("/api/settings/sign-in", headers=headers, json={"issuer": ISSUER, "client_id": "saved"})
    # An older setup: everything in .env, exactly as before
    monkeypatch.setattr(settings, "oidc_issuer_url", "https://env.example.com/o/nesto/")
    monkeypatch.setattr(settings, "oidc_client_id", "from-env")
    monkeypatch.setattr(settings, "oidc_redirect_uri", "https://nesto.example.com/callback")
    assert (await visitor.get("/api/sign-in")).json() == {
        "oidc": {"authority": "https://env.example.com/o/nesto/", "client_id": "from-env"},
    }
    assert server_settings.public_url() == "https://nesto.example.com"
    view = (await visitor.get("/api/settings", headers=headers)).json()["sign_in"]
    assert view == {
        "issuer": "https://env.example.com/o/nesto/", "client_id": "from-env",
        "public_url": "https://nesto.example.com", "from_env": True,
    }
    assert (await visitor.put("/api/settings/sign-in", headers=headers, json={"issuer": ISSUER, "client_id": "x"})).status_code == 409
    assert (await visitor.delete("/api/settings/sign-in", headers=headers)).status_code == 409
    # The code keeps working beside single sign-on
    assert (await visitor.post("/api/sign-in/code", json={"code": backup.value})).status_code == 200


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
