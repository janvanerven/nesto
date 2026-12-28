"""The settings of this Nesto as a whole: `/api/settings`.

For the person who set Nesto up (household_service.is_server_admin), and whoever
Kluzo makes an administrator, except for what decides who gets in (``require_named``). While no
sign-in provider is in effect, also for a set-up session: someone who signed in
with the backup code from the log (services/setup_session.py). That is how
single sign-on is set up the first time; saving it ends the set-up session. A secret
that is saved (Avizo's key, the mail password) is never sent back: the answer
only says that there is one. A setting the environment gives can't be changed
here, and the answer says so (`from_env`).
"""
import logging
import re
from typing import Literal

import httpx

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import settings_actor
from app.config import settings
from app.database import get_db
from app.services import avizo, household_service, kluzo, server_settings
from app.services.setup_session import SETUP, announce_if_enabled
from app.vendor.kluzo_client import KluzoError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/settings", tags=["server-settings"])

_FROM_ENV = "This is set in the environment of the server, so it can't be changed here."


async def require_admin(
    actor: str = Depends(settings_actor),
    db: AsyncSession = Depends(get_db),
) -> str:
    """The person's id, or SETUP for a set-up session."""
    if (actor != SETUP and not await household_service.is_server_admin(db, actor)
            and not await kluzo.administers(actor, acting=True)):
        raise HTTPException(403, "Only an administrator can change these settings: the owner of the household that "
                                 "set Nesto up, or someone who has that role in Kluzo.")
    return actor


async def require_named(actor: str = Depends(require_admin), db: AsyncSession = Depends(get_db)) -> str:
    """For what decides who gets in and who administers: never an administrator by Kluzo alone."""
    if actor != SETUP and not await household_service.is_server_admin(db, actor):
        raise HTTPException(403, "Kluzo made you an administrator. This decides who gets in, so it takes the owner "
                                 "of the household that set Nesto up.")
    return actor


def _view() -> dict:
    target = server_settings.avizo()
    mail = server_settings.smtp()
    provider = server_settings.sign_in()
    return {
        "sign_in": {
            "issuer": provider.issuer,
            "client_id": provider.client_id,
            "public_url": provider.public_url,
            "from_env": provider.from_env,
        },
        "avizo": {
            "url": target.url,
            "key_set": bool(target.key),
            "from_env": target.from_env,
            # What Avizo is told about Nesto; empty when Nesto doesn't know its https address
            "nesto_url": server_settings.public_url(),
            # Other systems in Avizo that also hear what Nesto tells a person
            "systems": list(server_settings.avizo_systems()),
        },
        "tokens": _tokens_view(),
        "celeste": {"url": server_settings.celeste_url(), "from_env": server_settings.celeste_from_env()},
        "sekura": {"url": server_settings.sekura_url(), "from_env": server_settings.sekura_from_env()},
        "email": {
            "host": mail.host,
            "port": mail.port,
            "user": mail.user,
            "password_set": bool(mail.password),
            "sender": mail.sender,
            "use_tls": mail.use_tls,
            "from_env": mail.from_env,
        },
        "digests": {
            "daily_hour": server_settings.digest_daily_hour(),
            "weekly_hour": server_settings.digest_weekly_hour(),
            "from_env": server_settings.digest_hours_from_env(),
        },
        "calendar": {
            "allowed_hosts": server_settings.caldav_allowed_hosts(),
            "from_env": server_settings.caldav_from_env(),
        },
    }


def _tokens_view() -> dict:
    api = server_settings.tokens()
    return {
        "issuer": api.issuer,
        "client_id": api.client_id,
        "read_groups": list(api.read_groups),
        "write_groups": list(api.write_groups),
        # Whether a token gets in at all
        "on": api.ready,
    }


def _for_log(text: str) -> str:
    """For the log: what came in with a request can't start a line of its own there."""
    return "".join(c if c.isprintable() else " " for c in str(text).replace("\r", " ").replace("\n", " "))[:300]


def _editable(from_env: bool) -> None:
    if from_env:
        raise HTTPException(409, _FROM_ENV)


@router.get("")
async def get_settings(_admin: str = Depends(require_admin)):
    return _view()


# --- Single sign-on ---------------------------------------------------------------

# Tests put an httpx.MockTransport here.
discovery_transport: httpx.AsyncBaseTransport | None = None


async def _discovered_issuer(address: str, what: str = "sign-in provider", slug: str = "nesto") -> str:
    """Ask the provider at this address who it is; the issuer exactly as it names itself.

    Nothing is saved until it answers: a typing mistake must not leave a sign-in
    button that leads nowhere. Tokens are checked against this exact name.
    """
    wrong = HTTPException(400, f"Enter the address of the {what}, such as https://auth.example.com/application/o/{slug}/.")
    try:
        parts = httpx.URL(address.strip())
    except httpx.InvalidURL:
        raise wrong from None
    if parts.scheme not in ("http", "https") or not parts.host or parts.userinfo or parts.query or parts.fragment:
        raise wrong
    if parts.scheme != "https" and settings.environment != "development":
        raise HTTPException(400, f"The {what} must be on https.")
    base = str(parts).rstrip("/")
    away = HTTPException(400, f"The {what} did not answer at this address. Check it and try again.")
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=False, transport=discovery_transport) as client:
            response = await client.get(f"{base}/.well-known/openid-configuration")
        document = response.json() if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        raise away from None
    if not isinstance(document, dict) or not isinstance(document.get("issuer"), str) or not document.get("jwks_uri"):
        raise away
    if document["issuer"].rstrip("/") != base:
        raise HTTPException(400, f"This address answers as another provider: {document['issuer'][:200]}. Enter that address.")
    return document["issuer"]


class SignInChange(BaseModel):
    issuer: str = Field(max_length=500)
    client_id: str = Field(max_length=300)
    # Where people open Nesto, such as https://nesto.example.com
    public_url: str = Field(default="", max_length=300)


@router.put("/sign-in")
async def save_sign_in(body: SignInChange, actor: str = Depends(require_named), db: AsyncSession = Depends(get_db)):
    _editable(server_settings.sign_in().from_env)
    client_id = body.client_id.strip()
    if not client_id or not client_id.isprintable() or any(c.isspace() for c in client_id):
        raise HTTPException(400, "Enter the client ID the provider gave for Nesto.")
    public_url = ""
    if body.public_url.strip():
        public_url = server_settings.clean_origin(body.public_url) or ""
        if not public_url:
            raise HTTPException(400, "Enter Nesto's own address, such as https://nesto.example.com, with no path.")
    issuer = await _discovered_issuer(body.issuer)
    await server_settings.save(db, {
        "sign_in": {"issuer": issuer, "client_id": client_id, "public_url": public_url},
    }, actor)
    logger.warning("Single sign-on was changed by %s: %s", _for_log(actor), _for_log(issuer))
    return _view()


@router.delete("/sign-in")
async def remove_sign_in(actor: str = Depends(require_named), db: AsyncSession = Depends(get_db)):
    before = server_settings.sign_in()
    _editable(before.from_env)
    await server_settings.save(db, {"sign_in": None}, actor)
    if before.ready:
        logger.warning("Single sign-on was removed by %s", _for_log(actor))
        # Nobody can sign in as themselves now: the code is the way in again
        announce_if_enabled()
    return _view()


# --- Access tokens: how another service (Céleste) asks for a person ---------------

class TokensChange(BaseModel):
    # The provider in Authentik that is for access tokens alone: its address and client ID
    issuer: str = Field(max_length=500)
    client_id: str = Field(max_length=300)
    # Group names, with commas or new lines between them
    read_groups: str = Field(max_length=2000)
    write_groups: str = Field(default="", max_length=2000)


@router.put("/tokens")
async def save_tokens(body: TokensChange, actor: str = Depends(require_named), db: AsyncSession = Depends(get_db)):
    """Name the provider access tokens come from, and the groups that may read and change with one.

    Never the provider people sign in with: the app in the browser sends a
    token of that one with every request, so such a token can do everything a
    person can and no list would hold it.
    """
    client_id = body.client_id.strip()
    if not client_id or not client_id.isprintable() or any(c.isspace() for c in client_id):
        raise HTTPException(400, "Enter the client ID of the provider for access tokens.")
    read_groups = server_settings.clean_groups(body.read_groups)
    write_groups = server_settings.clean_groups(body.write_groups)
    if read_groups is None or write_groups is None:
        raise HTTPException(400, "Enter group names as Authentik has them, with commas between them.")
    if not read_groups:
        raise HTTPException(400, "Name at least one group that may read. Without one no token is accepted.")
    issuer = await _discovered_issuer(body.issuer, "provider for access tokens", "nesto-celeste")
    provider = server_settings.sign_in()
    if (issuer.rstrip("/"), client_id) == (provider.issuer.rstrip("/"), provider.client_id):
        raise HTTPException(
            400,
            "This is the provider people sign in with. A token for it is a person signed in, and may do "
            "everything. Make a second provider in Authentik for access tokens and enter that one.",
        )
    await server_settings.save(db, {"tokens": {
        "issuer": issuer, "client_id": client_id, "read_groups": read_groups, "write_groups": write_groups,
    }}, actor)
    logger.warning("Access tokens were set up by %s: %s", _for_log(actor), _for_log(issuer))
    return _view()


@router.delete("/tokens")
async def remove_tokens(actor: str = Depends(require_named), db: AsyncSession = Depends(get_db)):
    """No access token is accepted any more."""
    await server_settings.save(db, {"tokens": None}, actor)
    logger.warning("Access tokens were switched off by %s", _for_log(actor))
    return _view()


# --- Avizo -------------------------------------------------------------------

class AvizoChange(BaseModel):
    url: str = Field(max_length=300)
    # Empty: keep the saved key
    key: str = Field(default="", max_length=300)


@router.put("/avizo")
async def connect_avizo(
    body: AvizoChange,
    admin: str = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Check the address and the key with Avizo, tell it who Nesto is, then save both."""
    current = server_settings.avizo()
    _editable(current.from_env)
    url = server_settings.clean_origin(body.url)
    if not url:
        raise HTTPException(400, "Enter Avizo's address, such as https://avizo.example.com.")
    key = body.key.strip() or current.key
    try:
        await avizo.check(url, key)
    except avizo.AvizoError as exc:
        raise HTTPException(400, str(exc)) from None
    await server_settings.save(db, {"avizo_url": url, "avizo_key": key}, admin)
    return _view()


@router.delete("/avizo")
async def disconnect_avizo(admin: str = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    _editable(server_settings.avizo().from_env)
    await server_settings.save(db, {"avizo_url": None, "avizo_key": None}, admin)
    return _view()


class AvizoSystems(BaseModel):
    # Names as Avizo knows them, with commas between them. Empty: only people are told
    systems: str = Field(max_length=700)


@router.put("/avizo/systems")
async def save_avizo_systems(body: AvizoSystems, admin: str = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Which other systems in Avizo also hear what Nesto tells a person."""
    systems = server_settings.clean_systems(body.systems)
    if systems is None:
        raise HTTPException(400, "Enter the names Avizo has for the systems, such as celeste, with commas between them.")
    await server_settings.save(db, {"avizo_systems": systems or None}, admin)
    return _view()


@router.post("/avizo/test")
async def test_avizo(admin: str = Depends(require_admin)):
    """Send the person asking a notification through Avizo."""
    if admin == SETUP:
        raise HTTPException(409, "A test goes to a person. Sign in as yourself to send one.")
    if not avizo.is_configured():
        raise HTTPException(409, "Avizo is not connected yet.")
    sent = await avizo.notify(
        [admin], "Test from Nesto", "Nesto can reach you through Avizo.", "/settings", "low", kind="nesto.test",
    )
    if not sent:
        raise HTTPException(409, "Avizo did not take the test notification. Check the address and the key.")
    return {"ok": True}


# --- Céleste and Sekura: only an address ---------------------------------------

class AddressChange(BaseModel):
    # Empty: not used
    url: str = Field(max_length=300)


@router.put("/celeste")
async def save_celeste(body: AddressChange, admin: str = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    _editable(server_settings.celeste_from_env())
    url = None
    if body.url.strip():
        url = server_settings.clean_origin(body.url)
        if not url:
            raise HTTPException(400, "Enter Céleste's address, such as https://celeste.example.com, with no path.")
    await server_settings.save(db, {"celeste_url": url}, admin)
    return _view()


@router.put("/sekura")
async def save_sekura(body: AddressChange, admin: str = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    _editable(server_settings.sekura_from_env())
    url = None
    if body.url.strip():
        url = server_settings.clean_base_url(body.url)
        if not url:
            raise HTTPException(400, "Enter Sekura's address, such as https://sekura.example.com.")
    await server_settings.save(db, {"sekura_url": url}, admin)
    return _view()


# --- Email ---------------------------------------------------------------------

_HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")


def _one_line(text: str) -> bool:
    return text.isprintable()


class EmailChange(BaseModel):
    # Empty host: no email
    host: str = Field(max_length=253)
    port: int = Field(default=server_settings.DEFAULT_SMTP_PORT, ge=1, le=65535)
    user: str = Field(default="", max_length=200)
    # Empty: keep the saved password
    password: str = Field(default="", max_length=500)
    remove_password: bool = False
    sender: str = Field(default="", max_length=200)
    use_tls: bool = False


@router.put("/email")
async def save_email(body: EmailChange, admin: str = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    _editable(server_settings.smtp().from_env)
    host = body.host.strip()
    if not host:
        await server_settings.save(db, dict.fromkeys(
            ("smtp_host", "smtp_port", "smtp_user", "smtp_password", "smtp_from", "smtp_use_tls")
        ), admin)
        return _view()
    if not _HOST.match(host):
        raise HTTPException(400, "Enter the name of the mail server, such as smtp.example.com.")
    user, sender = body.user.strip(), body.sender.strip()
    if not _one_line(user) or not _one_line(body.password):
        raise HTTPException(400, "The user name and password can't contain line breaks.")
    if sender and (not _one_line(sender) or "@" not in sender):
        raise HTTPException(400, "Enter the address the mail comes from, such as nesto@example.com.")
    values: dict[str, object] = {
        "smtp_host": host, "smtp_port": body.port, "smtp_user": user or None,
        "smtp_from": sender or None, "smtp_use_tls": body.use_tls,
    }
    if body.password:
        values["smtp_password"] = body.password
    elif body.remove_password:
        values["smtp_password"] = None
    await server_settings.save(db, values, admin)
    return _view()


class DigestHours(BaseModel):
    daily_hour: int = Field(ge=0, le=23)
    weekly_hour: int = Field(ge=0, le=23)


@router.put("/digests")
async def save_digest_hours(body: DigestHours, admin: str = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    _editable(server_settings.digest_hours_from_env())
    await server_settings.save(db, {"digest_daily_hour": body.daily_hour, "digest_weekly_hour": body.weekly_hour}, admin)
    return _view()


# --- Calendar servers on the home network -----------------------------------------

class CalendarHosts(BaseModel):
    allowed_hosts: str = Field(max_length=2000)


@router.put("/calendar")
async def save_calendar_hosts(body: CalendarHosts, admin: str = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    _editable(server_settings.caldav_from_env())
    hosts = server_settings.clean_allowed_hosts(body.allowed_hosts)
    if hosts is None:
        raise HTTPException(400, "Enter host names or ranges, such as nextcloud.lan or 192.168.1.0/24, with commas between them.")
    await server_settings.save(db, {"caldav_allowed_hosts": hosts or None}, admin)
    return _view()


# --- Kluzo, the household's authorisation service ---------------------------------
#
# For a person only, never a set-up session: there is no sign-in yet for Kluzo to
# take over, and the list of differences names the people of the viewer's household.

async def require_person(admin: str = Depends(require_named)) -> str:
    if admin == SETUP:
        raise HTTPException(409, "Kluzo takes over your sign-in provider's client. Sign in as yourself first.")
    return admin


@router.get("/kluzo")
async def get_kluzo(admin: str = Depends(require_person)):
    return await kluzo.view(admin)


class KluzoConnection(BaseModel):
    url: str = Field(max_length=300)
    # Ask again although Nesto was connected to a Kluzo before
    again: bool = False


@router.put("/kluzo/connection")
async def connect_kluzo(body: KluzoConnection, admin: str = Depends(require_person)):
    """Save Kluzo's address and ask to enrol. The answer has the fingerprint to
    compare in Kluzo once Kluzo has the request.

    The address is an administrator's setting, not something a person using the
    app can steer: an http(s) host and port, nothing else, and Nesto follows no
    redirect from it. It is usually on the home network, so private addresses
    are meant to work.
    """
    url = server_settings.clean_origin(body.url)
    if not url:
        raise HTTPException(400, "Enter Kluzo's address, such as https://kluzo.example.com, with no path.")
    if kluzo.manifest() is None:
        raise HTTPException(409, "Set Nesto's own https address under Single sign-on first: Kluzo is told it.")
    asks = url != server_settings.kluzo_url() or not kluzo.connected()
    if asks and server_settings.saved("kluzo_enrolled_at") and not body.again:
        raise HTTPException(409, "Nesto was connected to Kluzo before. Confirm that you want to ask again.")
    await kluzo.connect(url, body.again, admin)
    logger.warning("Kluzo was set up by %s: %s", _for_log(admin), _for_log(url))
    return await kluzo.view(admin)


@router.delete("/kluzo/connection")
async def disconnect_kluzo(admin: str = Depends(require_person)):
    await kluzo.disconnect()
    logger.warning("Kluzo was disconnected by %s", _for_log(admin))
    return await kluzo.view(admin)


class KluzoMode(BaseModel):
    mode: Literal["off", "shadow"]


@router.put("/kluzo/mode")
async def set_kluzo_mode(body: KluzoMode, admin: str = Depends(require_person)):
    if body.mode == "shadow" and not kluzo.connected():
        raise HTTPException(409, "Connect Kluzo first.")
    await kluzo.set_mode(body.mode, admin)
    return await kluzo.view(admin)


@router.post("/kluzo/tell")
async def tell_kluzo(admin: str = Depends(require_person)):
    """Tell Kluzo about the households again, now."""
    try:
        await kluzo.tell_again()
    except kluzo.NotConnected:
        raise HTTPException(409, "Connect Kluzo and switch comparing on first.") from None
    except KluzoError as exc:
        raise HTTPException(502, f"Kluzo could not be told ({exc.code}). Try again later.") from None
    return await kluzo.view(admin)


@router.delete("/kluzo/mismatches")
async def clear_kluzo_mismatches(admin: str = Depends(require_person)):
    await kluzo.clear_mismatches()
    return await kluzo.view(admin)
