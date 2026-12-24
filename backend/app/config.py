from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "sqlite+aiosqlite:///./data/nesto.db"
    oidc_issuer_url: str = ""
    oidc_client_id: str = ""
    secret_key: str = ""
    # Anything other than "development" keeps API docs and SQL logging off
    environment: str = "production"
    cors_origins: list[str] = ["http://localhost:5173"]
    sekura_url: str = ""

    # SMTP for email digests
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_tls: bool = False

    # Digest scheduling: hour of day (0-23) in the household's own time zone
    digest_daily_hour: int = 6
    digest_weekly_hour: int = 18

    # VAPID keys for Web Push (how to generate: see .env.example)
    vapid_private_key: str = ""
    vapid_public_key: str = ""

    # Avizo, the notification center the household's apps share (optional).
    # The key comes from registering Nesto under Systems in Avizo.
    avizo_url: str = ""
    avizo_key: str = ""
    # Where people open Nesto in the browser, e.g. https://nesto.example.com.
    # Empty: the first https origin in CORS_ORIGINS.
    nesto_url: str = ""

    # CalDAV servers on the home network that calendar sync may connect to:
    # comma-separated host names and/or CIDR ranges, e.g. "nextcloud.lan,192.168.1.0/24".
    # Everything else must resolve to a public address.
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

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
