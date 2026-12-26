"""The settings of this Nesto as a whole, set on the Settings page.

Where Avizo, Céleste and Sekura are, the mail server, the hours of the
digests, the calendar servers on the home network and the Web Push keys. They
are kept in the database (``server_settings``, secrets sealed) and read from
memory: ``load()`` fills that at start and ``save()`` keeps it in step, so a
change works at once and nothing here needs a restart. One backend process is
assumed, as everywhere else.

An environment variable of the old name still wins over the saved value; the
Settings page then shows it as read-only. ``adopt_environment()`` copies what
the environment holds into the database at start, so the lines can be removed
from ``.env`` afterwards.
"""
import base64
import ipaddress
import json
import logging
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from cryptography.fernet import InvalidToken
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.server_setting import ServerSetting
from app.services import crypto_service

logger = logging.getLogger(__name__)

# Sealed in the database and never sent to the browser
SECRETS = frozenset({"avizo_key", "smtp_password", "vapid_private_key", "kluzo_credentials"})

DEFAULT_SMTP_PORT = 587
DEFAULT_DAILY_HOUR = 6
DEFAULT_WEEKLY_HOUR = 18

_saved: dict[str, object] = {}


# ---------------------------------------------------------------------------
# Saved values
# ---------------------------------------------------------------------------

def saved(key: str, default=None):
    return _saved.get(key, default)


def forget_all() -> None:
    """Empty the memory (tests; the database is not touched)."""
    _saved.clear()


async def load(db: AsyncSession) -> None:
    """Read everything saved into memory. Called once, at start."""
    rows = (await db.execute(select(ServerSetting))).scalars().all()
    values: dict[str, object] = {}
    for row in rows:
        text = row.value
        try:
            if row.key in SECRETS:
                text = crypto_service.decrypt_password(text)
            values[row.key] = json.loads(text)
        except (InvalidToken, ValueError):
            logger.warning("The saved setting %s can't be read with this key: enter it again in Settings.", row.key)
    _saved.clear()
    _saved.update(values)


async def save(db: AsyncSession, values: dict[str, object], user_id: str | None = None) -> None:
    """Save these settings; ``None`` removes one. Commits."""
    for key, value in values.items():
        row = await db.get(ServerSetting, key)
        if value is None:
            if row is not None:
                await db.delete(row)
            continue
        text = json.dumps(value)
        if key in SECRETS:
            text = crypto_service.encrypt_password(text)
        if row is None:
            db.add(ServerSetting(key=key, value=text, updated_by=user_id))
        else:
            row.value = text
            row.updated_by = user_id
    await db.commit()
    for key, value in values.items():
        if value is None:
            _saved.pop(key, None)
        else:
            _saved[key] = value


# ---------------------------------------------------------------------------
# Addresses
# ---------------------------------------------------------------------------

_ORIGIN = re.compile(r"^https?://[a-z\d]([a-z\d.-]*[a-z\d])?(:[1-9]\d{0,4})?$", re.ASCII)


def clean_origin(raw: str) -> str | None:
    """A web address cut down to scheme and host (and port), or None when it is not one.

    Strict on purpose: the result goes into a Content-Security-Policy header.
    """
    try:
        parts = urlsplit(raw.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc:
        return None
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        return None
    origin = f"{parts.scheme}://{parts.hostname.lower()}" + (f":{port}" if port else "")
    return origin if _ORIGIN.match(origin) else None


def clean_base_url(raw: str) -> str | None:
    """An http(s) address that may have a path (Sekura behind a prefix), or None."""
    try:
        parts = urlsplit(raw.strip())
        parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc:
        return None
    if parts.query or parts.fragment or any(c.isspace() for c in raw.strip()):
        return None
    return f"{parts.scheme}://{parts.netloc}{parts.path}".rstrip("/")


def clean_allowed_hosts(raw: str) -> str | None:
    """Host names and CIDR ranges, comma-separated, tidied; None when an entry is neither."""
    entries = []
    for entry in re.split(r"[,\s]+", raw.strip().lower()):
        if not entry:
            continue
        try:
            ipaddress.ip_network(entry, strict=False)
        except ValueError:
            if not re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?", entry):
                return None
        if entry not in entries:
            entries.append(entry)
    return ",".join(entries)


# ---------------------------------------------------------------------------
# What is in force: the environment first, then what is saved
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Avizo:
    url: str
    key: str
    from_env: bool


def avizo() -> Avizo:
    if settings.avizo_url or settings.avizo_key:
        url = clean_origin(settings.avizo_url) or settings.avizo_url
        return Avizo(url, settings.avizo_key, True)
    return Avizo(str(saved("avizo_url") or ""), str(saved("avizo_key") or ""), False)


def avizo_systems() -> tuple[str, ...]:
    """The other systems in Avizo that also hear what Nesto tells a person, by the
    names Avizo knows them under. Only ever what was saved on the Settings page."""
    kept = saved("avizo_systems")
    return tuple(name for name in kept if isinstance(name, str) and name) if isinstance(kept, list) else ()


_SYSTEM = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")


def clean_systems(raw: str) -> list[str] | None:
    """Names of systems, separated by commas or spaces; None when one is no such name."""
    names: list[str] = []
    for name in re.split(r"[,\s]+", raw.strip().lower()):
        if not name:
            continue
        if not _SYSTEM.fullmatch(name):
            return None
        if name not in names:
            names.append(name)
    return names[:10]


def kluzo_url() -> str:
    """Where Kluzo, the household's authorisation service, is. Only ever what was
    saved on the Settings page: no environment variable names it."""
    return str(saved("kluzo_url") or "")


def kluzo_mode() -> str:
    """``off`` (Kluzo is asked nothing) or ``shadow`` (asked after Nesto has decided)."""
    return "shadow" if saved("kluzo_mode") == "shadow" else "off"


def celeste_from_env() -> bool:
    return bool(settings.celeste_url.strip())


def celeste_url() -> str:
    if celeste_from_env():
        return clean_origin(settings.celeste_url) or ""
    return str(saved("celeste_url") or "")


def sekura_from_env() -> bool:
    return bool(settings.sekura_url.strip())


def sekura_url() -> str:
    if sekura_from_env():
        return settings.sekura_url.strip().rstrip("/")
    return str(saved("sekura_url") or "")


@dataclass(frozen=True)
class Smtp:
    host: str
    port: int
    user: str
    password: str
    sender: str
    use_tls: bool
    from_env: bool


def smtp() -> Smtp:
    if settings.smtp_host:
        return Smtp(
            host=settings.smtp_host,
            port=settings.smtp_port or DEFAULT_SMTP_PORT,
            user=settings.smtp_user,
            password=settings.smtp_password,
            sender=settings.smtp_from,
            use_tls=bool(settings.smtp_use_tls),
            from_env=True,
        )
    return Smtp(
        host=str(saved("smtp_host") or ""),
        port=int(saved("smtp_port") or DEFAULT_SMTP_PORT),
        user=str(saved("smtp_user") or ""),
        password=str(saved("smtp_password") or ""),
        sender=str(saved("smtp_from") or ""),
        use_tls=bool(saved("smtp_use_tls")),
        from_env=False,
    )


def digest_hours_from_env() -> bool:
    return settings.digest_daily_hour is not None or settings.digest_weekly_hour is not None


def _hour(from_env: int | None, key: str, default: int) -> int:
    value = from_env if from_env is not None else saved(key)
    return value if isinstance(value, int) and 0 <= value <= 23 else default


def digest_daily_hour() -> int:
    return _hour(settings.digest_daily_hour, "digest_daily_hour", DEFAULT_DAILY_HOUR)


def digest_weekly_hour() -> int:
    return _hour(settings.digest_weekly_hour, "digest_weekly_hour", DEFAULT_WEEKLY_HOUR)


def caldav_from_env() -> bool:
    return bool(settings.caldav_allowed_hosts.strip())


def caldav_allowed_hosts() -> str:
    if caldav_from_env():
        return settings.caldav_allowed_hosts
    return str(saved("caldav_allowed_hosts") or "")


def vapid_from_env() -> bool:
    return bool(settings.vapid_private_key and settings.vapid_public_key)


def vapid_private_key() -> str:
    if vapid_from_env():
        return settings.vapid_private_key
    return str(saved("vapid_private_key") or "") if saved("vapid_public_key") else ""


def vapid_public_key() -> str:
    if vapid_from_env():
        return settings.vapid_public_key
    return str(saved("vapid_public_key") or "") if saved("vapid_private_key") else ""


@dataclass(frozen=True)
class SignIn:
    """Single sign-on: the provider people sign in with, and where Nesto itself is."""
    issuer: str
    client_id: str
    public_url: str
    from_env: bool

    @property
    def ready(self) -> bool:
        return bool(self.issuer and self.client_id)


def _https_origin(*addresses: str) -> str:
    for address in addresses:
        parts = urlsplit(address.strip())
        if parts.scheme == "https" and parts.netloc:
            return f"https://{parts.netloc}"
    return ""


def sign_in() -> SignIn:
    """When the environment names any part of the provider, it wins for all of it."""
    if settings.oidc_issuer_url or settings.oidc_client_id:
        return SignIn(
            issuer=settings.oidc_issuer_url,
            client_id=settings.oidc_client_id,
            # The address sign-in returns to, as every older setup has it
            public_url=_https_origin(settings.nesto_url, settings.oidc_redirect_uri, *settings.cors_origins),
            from_env=True,
        )
    kept = saved("sign_in")
    kept = kept if isinstance(kept, dict) else {}
    return SignIn(
        issuer=str(kept.get("issuer") or ""),
        client_id=str(kept.get("client_id") or ""),
        public_url=_https_origin(settings.nesto_url) or str(kept.get("public_url") or ""),
        from_env=False,
    )


@dataclass(frozen=True)
class Tokens:
    """Access tokens: how another service (Céleste) asks Nesto for a person.

    They come from a provider of their own in Authentik, never the one people
    sign in with: the app in the browser sends a token of that one with every
    request, so a token for it is a person signed in and can't be told from
    one. ``read_groups`` may read what is on the token read list; a group from
    ``write_groups`` as well may change what is on the token change list. Only
    ever what was saved on the Settings page: see app/token_auth.py.
    """
    issuer: str
    client_id: str
    read_groups: tuple[str, ...]
    write_groups: tuple[str, ...]

    @property
    def ready(self) -> bool:
        """Off until a provider and a group that may read are named."""
        provider = sign_in()
        own = (self.issuer.rstrip("/"), self.client_id) == (provider.issuer.rstrip("/"), provider.client_id)
        return bool(self.issuer and self.client_id and self.read_groups) and not own


def clean_groups(raw: str) -> list[str] | None:
    """Group names as Authentik sends them, one a line or with commas between; None when one can't be a name."""
    names: list[str] = []
    for name in re.split(r"[,\n]+", raw):
        name = name.strip()
        if not name:
            continue
        if len(name) > 200 or not name.isprintable():
            return None
        if name not in names:
            names.append(name)
    return names[:20]


def tokens() -> Tokens:
    kept = saved("tokens")
    kept = kept if isinstance(kept, dict) else {}

    def groups(key: str) -> tuple[str, ...]:
        found = kept.get(key)
        return tuple(g for g in found if isinstance(g, str) and g) if isinstance(found, list) else ()

    return Tokens(
        issuer=str(kept.get("issuer") or ""), client_id=str(kept.get("client_id") or ""),
        read_groups=groups("read_groups"), write_groups=groups("write_groups"),
    )


def public_url() -> str:
    """Where people open Nesto in the browser, when that is an https address.

    Set with sign-in on the Settings page. For a setup with sign-in in the
    environment: NESTO_URL, else the address sign-in returns to
    (OIDC_REDIRECT_URI), else the first https origin in CORS_ORIGINS, as before.
    """
    return _https_origin(sign_in().public_url)


def connect_sources() -> list[str]:
    """Origins the app's pages talk to besides Nesto itself: the sign-in provider."""
    issuer = sign_in().issuer
    if not issuer:
        return []
    try:
        origin = clean_origin(urlsplit(issuer)._replace(path="", query="", fragment="").geturl())
    except ValueError:
        return []
    return [origin] if origin else []


def frame_sources() -> list[str]:
    """The only origins the app may show in a frame: Céleste's page and Avizo's bell."""
    found = []
    for address in (celeste_url(), avizo().url):
        origin = clean_origin(address) if address else None
        if origin and origin not in found:
            found.append(origin)
    return found


# ---------------------------------------------------------------------------
# At start
# ---------------------------------------------------------------------------

def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def new_vapid_keys() -> tuple[str, str]:
    """A Web Push key pair as browsers and pywebpush take it: (private, public), base64url."""
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_numbers().private_value.to_bytes(32, "big")
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return _b64url(private), _b64url(public)


def _adopt_sign_in() -> tuple[dict, list[str]]:
    provider = sign_in()
    if not (provider.from_env and provider.ready) or saved("sign_in"):
        return {}, []
    names = ["OIDC_ISSUER_URL", "OIDC_CLIENT_ID"] + (["OIDC_REDIRECT_URI"] if provider.public_url else [])
    return {"sign_in": {
        "issuer": provider.issuer, "client_id": provider.client_id, "public_url": provider.public_url,
    }}, names


def _adopt_avizo() -> tuple[dict, list[str]]:
    env = avizo()
    if not (env.from_env and env.url and env.key) or saved("avizo_url"):
        return {}, []
    return {"avizo_url": env.url, "avizo_key": env.key}, ["AVIZO_URL", "AVIZO_KEY"]


def _adopt_addresses() -> tuple[dict, list[str]]:
    values: dict[str, object] = {}
    names: list[str] = []
    if celeste_from_env() and not saved("celeste_url"):
        if celeste_url():
            values["celeste_url"] = celeste_url()
            names.append("CELESTE_URL")
        else:
            logger.warning("CELESTE_URL is not an address such as https://celeste.example.com: not used.")
    if sekura_from_env() and not saved("sekura_url") and clean_base_url(settings.sekura_url):
        values["sekura_url"] = sekura_url()
        names.append("SEKURA_URL")
    return values, names


def _adopt_mail() -> tuple[dict, list[str]]:
    values: dict[str, object] = {}
    names: list[str] = []
    mail = smtp()
    if mail.from_env and not saved("smtp_host"):
        values.update(
            smtp_host=mail.host, smtp_port=mail.port, smtp_user=mail.user,
            smtp_from=mail.sender, smtp_use_tls=mail.use_tls,
            smtp_password=mail.password or None,
        )
        names.append("SMTP_*")
    if settings.digest_daily_hour is not None and saved("digest_daily_hour") is None:
        values["digest_daily_hour"] = digest_daily_hour()
        names.append("DIGEST_DAILY_HOUR")
    if settings.digest_weekly_hour is not None and saved("digest_weekly_hour") is None:
        values["digest_weekly_hour"] = digest_weekly_hour()
        names.append("DIGEST_WEEKLY_HOUR")
    return values, names


def _adopt_calendar_and_push() -> tuple[dict, list[str]]:
    values: dict[str, object] = {}
    names: list[str] = []
    if caldav_from_env() and not saved("caldav_allowed_hosts"):
        tidy = clean_allowed_hosts(settings.caldav_allowed_hosts)
        if tidy:
            values["caldav_allowed_hosts"] = tidy
            names.append("CALDAV_ALLOWED_HOSTS")
    if vapid_from_env() and not saved("vapid_private_key"):
        values.update(vapid_private_key=settings.vapid_private_key, vapid_public_key=settings.vapid_public_key)
        names += ["VAPID_PRIVATE_KEY", "VAPID_PUBLIC_KEY"]
    return values, names


async def adopt_environment(db: AsyncSession) -> list[str]:
    """Copy what an older setup has in the environment into the saved settings.

    Only where nothing is saved yet. After one start the lines can be removed
    from ``.env``. Returns the names that were taken over. The sealing key is
    not part of this: it stays in the environment.
    """
    adopted: list[str] = []
    values: dict[str, object] = {}
    for part in (_adopt_sign_in, _adopt_avizo, _adopt_addresses, _adopt_mail, _adopt_calendar_and_push):
        found, names = part()
        values.update(found)
        adopted += names
    if values:
        await save(db, values)
    return adopted


async def ensure_vapid_keys(db: AsyncSession) -> bool:
    """Make the Web Push keys at first start. True when a new pair was made."""
    if vapid_private_key() and vapid_public_key():
        return False
    private, public = new_vapid_keys()
    await save(db, {"vapid_private_key": private, "vapid_public_key": public})
    return True
