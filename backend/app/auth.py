import asyncio
import logging
import threading
import time
from typing import Any

import httpx
import jwt
from jwt import PyJWKClient, PyJWTError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.services import server_settings
from app.services.setup_session import SETUP, backup

from app.database import get_db as _get_db

logger = logging.getLogger(__name__)

security = HTTPBearer(auto_error=False)

_jwks_client: PyJWKClient | None = None
# The issuer _jwks_client was made for. Another one (changed in Settings) gets its own.
_jwks_issuer: str | None = None
_jwks_lock = asyncio.Lock()


async def _get_jwks_client(issuer_url: str) -> PyJWKClient:
    """Return a cached PyJWKClient, discovering the JWKS URI on first call.

    Uses an asyncio.Lock to prevent concurrent initialization races, and
    runs the blocking httpx.get in a thread so the event loop is not blocked.
    """
    global _jwks_client, _jwks_issuer, _last_jwks_refresh
    if _jwks_client is not None and _jwks_issuer == issuer_url:
        return _jwks_client

    async with _jwks_lock:
        # Re-check after acquiring the lock — another coroutine may have
        # already completed initialization while we were waiting.
        if _jwks_client is not None and _jwks_issuer == issuer_url:
            return _jwks_client

        issuer = issuer_url.rstrip("/")
        discovery_url = f"{issuer}/.well-known/openid-configuration"

        def _fetch_jwks_uri() -> str:
            resp = httpx.get(discovery_url, follow_redirects=True, timeout=10.0)
            resp.raise_for_status()
            return resp.json()["jwks_uri"]

        jwks_uri = await asyncio.to_thread(_fetch_jwks_uri)
        _jwks_client = PyJWKClient(
            jwks_uri,
            cache_jwk_set=True,
            lifespan=86400,  # 24 hours
        )
        _jwks_issuer = issuer_url
        _last_jwks_refresh = 0.0
    return _jwks_client


# After a key id is not found, the key set is fetched again at most this often.
# Without it, anyone can make the server call the identity provider on every
# request by sending tokens with made-up key ids.
JWKS_REFRESH_COOLDOWN_SECONDS = 60
_last_jwks_refresh = 0.0
_jwks_refresh_lock = threading.Lock()


def _find_signing_key(client: PyJWKClient, kid: str):
    """Signing key for a key id, or None. Blocking: run in a thread."""
    global _last_jwks_refresh
    for key in client.get_signing_keys():  # cached for 24 hours
        if key.key_id == kid:
            return key
    with _jwks_refresh_lock:
        now = time.monotonic()
        if _last_jwks_refresh and now - _last_jwks_refresh < JWKS_REFRESH_COOLDOWN_SECONDS:
            return None
        _last_jwks_refresh = now
    # Keys rotate: look once more before giving up
    for key in client.get_signing_keys(refresh=True):
        if key.key_id == kid:
            return key
    return None


async def decode_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict[str, Any]:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Not authenticated")

    token = credentials.credentials
    provider = server_settings.sign_in()
    if not provider.ready:
        # Single sign-on is not set up yet: nobody is a person here
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    try:
        # Before anything is asked of the provider: a token without a key id
        # (a set-up session's, or junk) is never one of its tokens
        kid = jwt.get_unverified_header(token).get("kid")
        if not kid:
            raise PyJWTError("token has no key id")
        client = await _get_jwks_client(provider.issuer)
        # The key lookup can hit the network: keep it off the event loop
        signing_key = await asyncio.to_thread(_find_signing_key, client, kid)
        if signing_key is None:
            raise PyJWTError("unknown signing key")
        payload = jwt.decode(
            token,
            key=signing_key.key,
            algorithms=["RS256"],
            audience=provider.client_id,
            issuer=provider.issuer,
            options={"require": ["exp", "iat", "sub"]},
        )
        return payload
    except (PyJWTError, httpx.HTTPError, KeyError) as e:
        logger.warning("Token decode failed: %s: %s", type(e).__name__, e)
        raise HTTPException(status_code=401, detail="Invalid or expired token")


async def get_current_user_id(
    token: dict[str, Any] = Depends(decode_token),
    db=Depends(_get_db),
) -> str:
    sub = token.get("sub")
    if not sub:
        raise HTTPException(status_code=401, detail="Token missing subject")
    # Ensure user record exists for FK constraints
    from app.services.user_service import upsert_user
    email = token.get("email", "")
    name = token.get("preferred_username", token.get("name", email))
    avatar = token.get("picture")
    await upsert_user(db, sub=sub, email=email, name=name, avatar=avatar)
    return sub


async def settings_actor(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db=Depends(_get_db),
) -> str:
    """Who asks for the settings of Nesto as a whole: a person's id, or SETUP
    for a set-up session (signed in with the backup code, which only works
    while no sign-in provider is in effect). Only the settings routes take
    this; everything else wants a person."""
    if credentials is not None and backup.accepts(credentials.credentials):
        return SETUP
    return await get_current_user_id(await decode_token(credentials), db)
