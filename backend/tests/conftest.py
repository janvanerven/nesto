import os

# Env vars must be set before importing app modules
os.environ.setdefault("SECRET_KEY", "a" * 64)
os.environ.setdefault("OIDC_ISSUER_URL", "https://auth.example.com")
os.environ.setdefault("OIDC_CLIENT_ID", "test-client")

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base
from app.models.household import Household, HouseholdMember
from app.models.user import User

# ---------------------------------------------------------------------------
# Shared fixtures. Older test modules still define their own db_session/client,
# which take precedence over these.
# ---------------------------------------------------------------------------

USER_ID = "test-user-001"
HOUSEHOLD_ID = "test-household-001"
OTHER_HOUSEHOLD_ID = "test-household-002"


@pytest.fixture(autouse=True)
def no_saved_settings():
    """Saved server settings live in memory between requests: start every test without any."""
    from app.services import server_settings

    server_settings.forget_all()
    yield
    server_settings.forget_all()


@pytest.fixture
def extra_seed():
    """Override in a test module to add rows before the seed is committed."""
    return lambda session: None


@pytest.fixture
async def db_session(extra_seed):
    """In-memory database with a user, their household and a household they are not in."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        session.add(User(id=USER_ID, email="test@example.com", display_name="Test User"))
        session.add(Household(id=HOUSEHOLD_ID, name="Test Home", created_by=USER_ID))
        session.add(HouseholdMember(household_id=HOUSEHOLD_ID, user_id=USER_ID, role="owner"))
        session.add(Household(id=OTHER_HOUSEHOLD_ID, name="Other Home", created_by=USER_ID))
        extra_seed(session)
        await session.commit()
        yield session

    await engine.dispose()


@pytest.fixture
async def client(db_session: AsyncSession):
    """HTTPX client wired to the app with auth + DB overrides."""
    from app.auth import get_current_user_id, settings_actor
    from app.database import get_db
    from app.main import app

    async def override_get_db():
        yield db_session

    async def override_get_current_user_id():
        return USER_ID

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user_id] = override_get_current_user_id
    app.dependency_overrides[settings_actor] = override_get_current_user_id
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
        yield ac
    app.dependency_overrides.clear()


def add_ai_settings(session, household_id: str = HOUSEHOLD_ID) -> None:
    """Seed a stored (encrypted) OpenRouter key for a household."""
    from app.models.ai_settings import HouseholdAiSettings
    from app.services import crypto_service

    session.add(HouseholdAiSettings(
        household_id=household_id,
        encrypted_api_key=crypto_service.encrypt_password("sk-or-secret"),
        key_label="k",
        model="m/x",
        updated_by=USER_ID,
    ))


# ---------------------------------------------------------------------------
# Access tokens: a provider of their own beside the one people sign in with.
# ---------------------------------------------------------------------------

SIGN_IN_ISSUER = os.environ["OIDC_ISSUER_URL"]
SIGN_IN_CLIENT = os.environ["OIDC_CLIENT_ID"]
TOKEN_ISSUER = "https://auth.example.com/application/o/nesto-celeste/"
TOKEN_CLIENT = "nesto-celeste"
READ_GROUP = "household"
WRITE_GROUP = "household-changes"


@pytest.fixture
def authentik(monkeypatch):
    """Authentik with its two providers, each signing with a key of its own.

    ``authentik.session()`` is what the app in the browser sends, ``authentik.token()``
    what Céleste traded for a person (in the group that may read), and
    ``authentik.writer()`` the same for someone who may also change things.
    """
    import time
    from types import SimpleNamespace

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    from app import auth

    keys = {issuer: rsa.generate_private_key(public_exponent=65537, key_size=2048) for issuer in (SIGN_IN_ISSUER, TOKEN_ISSUER)}

    async def keys_for(issuer):
        key = keys[issuer]
        return SimpleNamespace(get_signing_keys=lambda refresh=False: [SimpleNamespace(key_id="k1", key=key.public_key())])

    monkeypatch.setattr(auth, "_get_jwks_client", keys_for)
    monkeypatch.setattr(auth, "_last_jwks_refresh", 0.0)

    def make(issuer, audience, sub, claims, signed_by=None):
        now = int(time.time())
        body = {"sub": sub, "iss": issuer, "aud": audience, "iat": now, "exp": now + 600, **claims}
        return jwt.encode(body, keys[signed_by or issuer], algorithm="RS256", headers={"kid": "k1"})

    def session(sub=USER_ID, **claims):
        return make(SIGN_IN_ISSUER, SIGN_IN_CLIENT, sub, {"email": "test@example.com", **claims})

    def token(sub=USER_ID, groups=(READ_GROUP,), **claims):
        return make(TOKEN_ISSUER, TOKEN_CLIENT, sub, {"email": "test@example.com", "groups": list(groups), **claims})

    def writer(sub=USER_ID, **claims):
        return token(sub, (READ_GROUP, WRITE_GROUP), **claims)

    return SimpleNamespace(make=make, session=session, token=token, writer=writer)


@pytest.fixture
def tokens_on():
    """Access tokens as Settings would have saved them: the provider and both groups."""
    from app.services import server_settings

    server_settings._saved["tokens"] = {
        "issuer": TOKEN_ISSUER, "client_id": TOKEN_CLIENT, "read_groups": [READ_GROUP], "write_groups": [WRITE_GROUP],
    }


def bearer(credentials: str) -> dict:
    return {"Authorization": f"Bearer {credentials}"}


@pytest.fixture
async def door(db_session: AsyncSession, authentik):
    """The app as it is reached from outside: every request is judged by the token it brings."""
    from app.database import get_db
    from app.main import app

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
        yield ac
    app.dependency_overrides.clear()
