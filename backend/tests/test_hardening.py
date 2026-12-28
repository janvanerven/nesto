"""Places where the server acts on user-supplied addresses or untrusted calendar data."""

import socket
import time
from datetime import datetime
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app import auth
from app.config import settings
from app.services import net_guard
from app.services.ai import rate_limit
from app.services.external_event_service import _expand_rrule
from app.services.net_guard import check_caldav_url, is_push_endpoint_allowed


# --- push endpoints -------------------------------------------------------

@pytest.mark.parametrize("endpoint", [
    "https://fcm.googleapis.com/fcm/send/abc",
    "https://updates.push.services.mozilla.com/wpush/v2/abc",
    "https://web.push.apple.com/QGabc",
    "https://db5p.notify.windows.com/w/?token=abc",
])
def test_real_push_services_are_allowed(endpoint):
    assert is_push_endpoint_allowed(endpoint)


@pytest.mark.parametrize("endpoint", [
    "https://tarpit.example.com/hang",
    "https://10.0.0.5/admin",
    "http://fcm.googleapis.com/fcm/send/abc",
    "https://fcm.googleapis.com.evil.example/x",
    "https://evilfcm.googleapis.com/x",
    "https://fcm.googleapis.com@evil.example/x",
    "https://fcm.googleapis.com:8443/x",
    "not a url",
])
def test_other_endpoints_are_refused(endpoint):
    assert not is_push_endpoint_allowed(endpoint)


async def test_push_subscriptions_are_capped(client, db_session):
    from sqlalchemy import select
    from app.models.push_subscription import PushSubscription

    for i in range(25):
        r = await client.post("/api/auth/me/push-subscription", json={
            "endpoint": f"https://fcm.googleapis.com/fcm/send/{i}", "p256dh": "k", "auth": "a",
        })
        assert r.status_code == 204
    rows = (await db_session.execute(select(PushSubscription))).scalars().all()
    assert len(rows) == 20
    r = await client.post("/api/auth/me/push-subscription", json={
        "endpoint": "https://tarpit.example.com/x", "p256dh": "k", "auth": "a",
    })
    assert r.status_code == 422


# --- CalDAV addresses -----------------------------------------------------

def _resolve_to(monkeypatch, mapping):
    def fake(host, port, *args, **kwargs):
        if host not in mapping:
            raise socket.gaierror("no such host")
        return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))
                for ip in mapping[host]]
    monkeypatch.setattr(net_guard.socket, "getaddrinfo", fake)


@pytest.mark.parametrize("ip", [
    "127.0.0.1", "10.1.2.3", "192.168.1.10", "169.254.169.254",
    "0.0.0.0", "100.64.0.1", "::1", "::ffff:127.0.0.1", "fd00::1",
])
def test_caldav_rejects_internal_addresses(monkeypatch, ip):
    _resolve_to(monkeypatch, {"cal.example": [ip]})
    with pytest.raises(ValueError):
        check_caldav_url("https://cal.example/dav")


def test_caldav_rejects_when_any_address_is_internal(monkeypatch):
    _resolve_to(monkeypatch, {"cal.example": ["93.184.216.34", "10.0.0.1"]})
    with pytest.raises(ValueError):
        check_caldav_url("https://cal.example/dav")


def test_caldav_allows_public_https_only(monkeypatch):
    _resolve_to(monkeypatch, {"cal.example": ["93.184.216.34"]})
    check_caldav_url("https://cal.example/dav")
    with pytest.raises(ValueError, match="https"):
        check_caldav_url("http://cal.example/dav")
    with pytest.raises(ValueError):
        check_caldav_url("ftp://cal.example/dav")
    with pytest.raises(ValueError):
        check_caldav_url("https://user:pw@cal.example/dav")


def test_caldav_allowlist_opens_the_home_network(monkeypatch):
    _resolve_to(monkeypatch, {"nextcloud.lan": ["192.168.1.10"], "radicale.lan": ["192.168.1.11"], "other.lan": ["10.9.9.9"]})
    monkeypatch.setattr(settings, "caldav_allowed_hosts", "nextcloud.lan, 192.168.1.0/24")
    check_caldav_url("http://nextcloud.lan/remote.php/dav")   # by name; plain http is fine at home
    check_caldav_url("https://radicale.lan/")                 # by range
    with pytest.raises(ValueError):
        check_caldav_url("https://other.lan/")               # not listed
    with pytest.raises(ValueError, match="https"):
        check_caldav_url("http://radicale.lan/")              # http only for hosts listed by name


# --- external recurrence --------------------------------------------------

def _ext(rule, start=datetime(2027, 1, 4, 9, 0), minutes=60):
    from datetime import timedelta
    return SimpleNamespace(id="e1", recurrence_rule=rule, start_time=start, end_time=start + timedelta(minutes=minutes))


def test_utc_until_no_longer_hides_the_series():
    event = _ext("FREQ=WEEKLY;UNTIL=20270201T090000Z")
    got = _expand_rrule(event, datetime(2027, 1, 1), datetime(2027, 3, 1))
    assert [s.day for s, _ in got] == [4, 11, 18, 25, 1]


def test_secondly_rule_cannot_stall_the_server():
    event = _ext("FREQ=SECONDLY", start=datetime(2026, 1, 1), minutes=0)
    started = time.monotonic()
    got = _expand_rrule(event, datetime(2027, 6, 1), datetime(2027, 6, 2))
    assert time.monotonic() - started < 2
    assert len(got) <= 200


def test_long_running_daily_series_still_expands():
    event = _ext("FREQ=DAILY", start=datetime(2015, 1, 1, 8, 0))
    got = _expand_rrule(event, datetime(2027, 6, 1), datetime(2027, 6, 7, 23, 59))
    assert len(got) == 7


def test_occurrence_cap():
    event = _ext("FREQ=MINUTELY", start=datetime(2027, 6, 1), minutes=1)
    assert len(_expand_rrule(event, datetime(2027, 6, 1), datetime(2027, 6, 30))) == 200


# --- tokens ---------------------------------------------------------------

@pytest.fixture
def idp(monkeypatch):
    """A fake identity provider: one RSA key, and a count of key-set downloads."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    signing = SimpleNamespace(key_id="k1", key=key.public_key())
    calls = {"refresh": 0}

    class FakeJwks:
        def get_signing_keys(self, refresh=False):
            if refresh:
                calls["refresh"] += 1
            return [signing]

    async def fake_client(issuer):
        return FakeJwks()

    monkeypatch.setattr(auth, "_get_jwks_client", fake_client)
    monkeypatch.setattr(auth, "_last_jwks_refresh", 0.0)

    def make(claims=None, kid="k1", drop=()):
        now = int(time.time())
        body = {"sub": "u1", "iss": settings.oidc_issuer_url, "aud": settings.oidc_client_id,
                "iat": now, "exp": now + 600, **(claims or {})}
        for name in drop:
            body.pop(name)
        token = jwt.encode(body, key, algorithm="RS256", headers={"kid": kid} if kid else None)
        return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

    return SimpleNamespace(make=make, calls=calls)


async def test_valid_token_is_accepted(idp):
    assert (await auth.decode_token(idp.make()))["sub"] == "u1"


@pytest.mark.parametrize("missing", ["exp", "iat", "sub"])
async def test_token_without_required_claim_is_rejected(idp, missing):
    with pytest.raises(HTTPException) as exc:
        await auth.decode_token(idp.make(drop=(missing,)))
    assert exc.value.status_code == 401


async def test_expired_token_is_rejected(idp):
    with pytest.raises(HTTPException):
        await auth.decode_token(idp.make({"exp": int(time.time()) - 10}))


async def test_unknown_key_ids_do_not_hammer_the_identity_provider(idp):
    for i in range(20):
        with pytest.raises(HTTPException):
            await auth.decode_token(idp.make(kid=f"made-up-{i}"))
    assert idp.calls["refresh"] == 1
    # real tokens are unaffected
    assert (await auth.decode_token(idp.make()))["sub"] == "u1"


# --- AI budget ------------------------------------------------------------

def test_every_model_call_counts_towards_the_daily_cap():
    rate_limit.reset()
    rate_limit.check_and_count("hh", "u")
    rate_limit.count_extra_call("hh")
    rate_limit.count_extra_call("hh")
    assert rate_limit._daily["hh"][1] == 3
    rate_limit.reset()


# --- integration status ---------------------------------------------------

async def test_integrations_reports_what_is_set_up(client, monkeypatch):
    from app.main import app
    from app.auth import decode_token

    app.dependency_overrides[decode_token] = lambda: {"sub": "u"}
    app.state.sekura = None
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "vapid_private_key", "")
    assert (await client.get("/api/auth/me/integrations")).json() == {"email": False, "push": False, "documents": False, "admin": False, "sets_access": False}

    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(settings, "vapid_private_key", "priv")
    monkeypatch.setattr(settings, "vapid_public_key", "pub")
    assert (await client.get("/api/auth/me/integrations")).json() == {"email": True, "push": True, "documents": False, "admin": False, "sets_access": False}
