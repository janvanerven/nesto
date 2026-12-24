import logging
import os
import secrets
import tempfile
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """What the environment says.

    Only sign-in (OIDC_*) has to be here. Everything in the second half is set
    in the app, on the Settings page, and kept in the database (see
    services/server_settings.py). A value given here still wins over the saved
    one and makes it read-only there. Don't add a setting that has to be here.
    """

    database_url: str = "sqlite+aiosqlite:///./data/nesto.db"
    oidc_issuer_url: str = ""
    oidc_client_id: str = ""
    # Not used for sign-in by the backend: it tells where people open Nesto.
    oidc_redirect_uri: str = ""
    # Anything other than "development" keeps API docs and SQL logging off
    environment: str = "production"
    # Only for an app on another origin than the API. Behind the nginx image
    # (and the Vite dev server) both are one origin and this is not used.
    cors_origins: list[str] = ["http://localhost:5173"]

    # --- Set in the app. Here only for setups that already have them. -------

    # Made at first start and kept in the data folder (see secret_key()).
    secret_key: str = ""

    sekura_url: str = ""
    celeste_url: str = ""

    # Avizo, the notification center the household's apps share.
    avizo_url: str = ""
    avizo_key: str = ""
    # Where people open Nesto in the browser. Empty: taken from OIDC_REDIRECT_URI.
    nesto_url: str = ""

    # SMTP for email reminders and digests
    smtp_host: str = ""
    smtp_port: int | None = None
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_tls: bool | None = None

    # Hour of day (0-23) in the household's own time zone
    digest_daily_hour: int | None = None
    digest_weekly_hour: int | None = None

    # Web Push keys. Made at first start when not given.
    vapid_private_key: str = ""
    vapid_public_key: str = ""

    # CalDAV servers on the home network that calendar sync may connect to:
    # comma-separated host names and/or CIDR ranges.
    caldav_allowed_hosts: str = ""

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key(cls, v: str) -> str:
        if v and len(v) < 32:
            raise ValueError(
                "SECRET_KEY must be at least 32 characters. Remove the line and Nesto makes "
                "its own key at first start."
            )
        return v

    @field_validator("smtp_port", "smtp_use_tls", "digest_daily_hour", "digest_weekly_hour", mode="before")
    @classmethod
    def empty_is_unset(cls, v):
        # "SMTP_PORT=" in an .env file means not given, not an error
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("avizo_url")
    @classmethod
    def validate_avizo_url(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if v and not v.startswith(("https://", "http://")):
            raise ValueError("AVIZO_URL must be the address of Avizo, such as https://avizo.example.com")
        return v

    @field_validator("oidc_issuer_url")
    @classmethod
    def validate_oidc_issuer(cls, v: str) -> str:
        if not v:
            raise ValueError("OIDC_ISSUER_URL must be set")
        return v

    @field_validator("oidc_client_id")
    @classmethod
    def validate_oidc_client_id(cls, v: str) -> str:
        if not v:
            raise ValueError("OIDC_CLIENT_ID must be set")
        return v

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()


# ---------------------------------------------------------------------------
# The key that seals stored credentials (CalDAV, Sekura, OpenRouter, Avizo, SMTP)
# ---------------------------------------------------------------------------

_generated: str | None = None


def data_dir() -> Path:
    """The data folder: where the SQLite file is, or ./data."""
    marker = ":///"
    url = settings.database_url
    if url.startswith("sqlite") and marker in url:
        path = url.split(marker, 1)[1].split("?", 1)[0]
        if path and ":memory:" not in path:
            return Path(path).parent
    return Path("data")


def secret_key_file() -> Path:
    return data_dir() / "secret_key"


def _read_key_file() -> str:
    try:
        # Exactly as written: this key opens what is already sealed
        return secret_key_file().read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _write_key_file(value: str) -> None:
    path = secret_key_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".secret_key-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(value)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def secret_key() -> str:
    """SECRET_KEY from the environment, or else the one kept in the data folder.

    Made at first start when there is neither. It can't be kept only in memory:
    what it seals would be unreadable after a restart, so a data folder that
    can't be written stops the start.
    """
    global _generated
    if settings.secret_key:
        return settings.secret_key
    if _generated:
        return _generated
    saved = _read_key_file()
    if len(saved) < 32:
        saved = secrets.token_urlsafe(64)
        try:
            _write_key_file(saved)
        except OSError as exc:
            raise RuntimeError(
                f"Nesto can't keep its key in {secret_key_file()} ({exc}). "
                "Give the backend a writable volume at its data folder."
            ) from exc
        logger.info("Made a new key and kept it in %s. Keep a copy of that file somewhere else.", secret_key_file())
    _generated = saved
    return saved


def adopt_secret_key() -> bool:
    """Keeps a SECRET_KEY from the environment in the data folder too.

    The file always holds the key in use, so the line can be removed from the
    environment at any time without losing what is sealed with it. True when
    the file was written.
    """
    saved = _read_key_file()
    if not settings.secret_key or saved == settings.secret_key:
        return False
    try:
        if saved:
            # Another key was in use before. Keep it beside the new one, in
            # case something is still sealed with it.
            os.replace(secret_key_file(), secret_key_file().with_name("secret_key.previous"))
            logger.warning(
                "SECRET_KEY in the environment is not the key Nesto kept in %s. The environment "
                "wins; the earlier key is now in secret_key.previous.", secret_key_file(),
            )
        _write_key_file(settings.secret_key)
    except OSError as exc:
        logger.warning("SECRET_KEY could not be kept in %s (%s): leave it in the environment.", secret_key_file(), exc)
        return False
    return True
