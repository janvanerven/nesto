from pydantic import Field, field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """What the environment says.

    Only SECRET_KEY has to be here: the key that seals stored credentials
    lives in the environment and never beside the data it seals (the owner's
    rule). Everything in the second half is set in the app, on the Settings
    page, and kept in the database (see services/server_settings.py), sign-in
    included. A value given here still wins over the saved one and makes it
    read-only there. Don't add another setting that has to be here.
    """

    # Seals stored credentials (CalDAV, Sekura, OpenRouter, Avizo, mail, the
    # push key). Required. Never written to, or read from, the data folder.
    secret_key: str = Field(default="", validate_default=True)

    database_url: str = "sqlite+aiosqlite:///./data/nesto.db"
    # Anything other than "development" keeps API docs and SQL logging off
    environment: str = "production"
    # Only for an app on another origin than the API. Behind the nginx image
    # (and the Vite dev server) both are one origin and this is not used.
    cors_origins: list[str] = ["http://localhost:5173"]

    # --- Set in the app. Here only for setups that already have them. -------

    # Single sign-on. When the environment names either, it wins for all of it.
    oidc_issuer_url: str = ""
    oidc_client_id: str = ""
    # Not used for sign-in by the backend: it tells where people open Nesto.
    oidc_redirect_uri: str = ""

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
        if not v or len(v) < 32:
            raise ValueError(
                "SECRET_KEY must be set to a random string of at least 32 characters. "
                "Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(64))\""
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

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()
