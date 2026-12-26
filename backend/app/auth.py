import asyncio
import logging
import threading
import time
from typing import Any

import httpx
import jwt
from jwt import PyJWKClient, PyJWTError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app import kluzo_gate, token_auth
from app.services import server_settings
from app.services.setup_session import SETUP, backup

from app.database import get_db as _get_db

logger = logging.getLogger(__name__)

security = HTTPBearer(auto_error=False)

# One for each provider: the one people sign in with, and the one for access tokens.
# Another issuer (changed in Settings) gets its own.
_jwks_clients: dict[str, PyJWKClient] = {}
_jwks_lock = asyncio.Lock()


async def _get_jwks_client(issuer_url: str) -> PyJWKClient:
    """Return a cached PyJWKClient, discovering the JWKS URI on first call.

    Uses an asyncio.Lock to prevent concurrent initialization races, and
    runs the blocking httpx.get in a thread so the event loop is not blocked.
    """
    global _last_jwks_refresh
    if issuer_url in _jwks_clients:
        return _jwks_clients[issuer_url]

    async with _jwks_lock:
        # Re-check after acquiring the lock — another coroutine may have
        # already completed initialization while we were waiting.
        if issuer_url in _jwks_clients:
            return _jwks_clients[issuer_url]

        issuer = issuer_url.rstrip("/")
        discovery_url = f"{issuer}/.well-known/openid-configuration"

        def _fetch_jwks_uri() -> str:
            resp = httpx.get(discovery_url, follow_redirects=True, timeout=10.0)
            resp.raise_for_status()
            return resp.json()["jwks_uri"]

        jwks_uri = await asyncio.to_thread(_fetch_jwks_uri)
        client = PyJWKClient(
            jwks_uri,
            cache_jwk_set=True,
            lifespan=86400,  # 24 hours
        )
        if len(_jwks_clients) >= 4:
            _jwks_clients.clear()  # providers that are no longer set
        _jwks_clients[issuer_url] = client
        _last_jwks_refresh = 0.0
    return client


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


async def _checked(token: str) -> tuple[dict[str, Any], bool]:
    """The claims of a token whose signature, issuer, audience and times hold, and
    whether it is an access token (from the provider for those) or a person signed in."""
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
        # Only to choose whose key it is checked with; what it says counts after that
        for_tokens = token_auth.meant_for_tokens(jwt.decode(token, options={"verify_signature": False}))
        issuer, audience = provider.issuer, provider.client_id
        if for_tokens:
            api = server_settings.tokens()
            issuer, audience = api.issuer, api.client_id
        client = await _get_jwks_client(issuer)
        # The key lookup can hit the network: keep it off the event loop
        signing_key = await asyncio.to_thread(_find_signing_key, client, kid)
        if signing_key is None:
            raise PyJWTError("unknown signing key")
        payload = jwt.decode(
            token,
            key=signing_key.key,
            algorithms=["RS256"],
            audience=audience,
            issuer=issuer,
            options={"require": ["exp", "iat", "sub"]},
        )
    except (PyJWTError, httpx.HTTPError, KeyError) as e:
        logger.warning("Token decode failed: %s: %s", type(e).__name__, e)
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return payload, for_tokens


async def access_token(token: str) -> dict[str, Any]:
    """The claims of an access token for a person in a group that may read, with
    ``can_write``. 401 for anything else, a person's own sign-in included: for ``/mcp``."""
    payload, for_tokens = await _checked(token)
    if not for_tokens:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return token_auth.admit(payload)


async def decode_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    request: Request = None,  # type: ignore[assignment]  (FastAPI fills it in; None when called by hand)
) -> dict[str, Any]:
    """The claims of a person signed in, or of an access token on a route that is open to it.

    Two providers can have made the token. The one people sign in with: that
    is the app in the browser, and it may do what a person may. Or the one for
    access tokens (see app/token_auth.py): then ``via_token`` is set, and the
    route must be on one of the two token lists or this answers 403.
    """
    if credentials is None:
        raise HTTPException(status_code=401, detail="Not authenticated")

    provider = server_settings.sign_in()
    payload, for_tokens = await _checked(credentials.credentials)
    if for_tokens:
        payload = token_auth.admit(payload)
        token_auth.check_route(request, payload)
    elif token_auth.acts_for_someone(payload, provider.client_id):
        # Made for another service to act with, on the provider people sign in
        # with: that would be a person signed in, with everything open.
        logger.warning("Refused a token for the sign-in provider that was made for another party to act with")
        raise HTTPException(
            status_code=403,
            detail="This token was made for another service. Give it the provider for access tokens (Settings).",
        )
    return payload


async def get_current_user_id(
    token: dict[str, Any] = Depends(decode_token),
    db=Depends(_get_db),
) -> str:
    sub = token.get("sub")
    if not sub:
        raise HTTPException(status_code=401, detail="Token missing subject")
    kluzo_gate.signed_in(sub, token)
    if token.get("via_token"):
        # A token makes nobody known here and leaves no trace of having asked:
        # someone who never opened Nesto has no household, so there is nothing to read.
        return sub
    # Ensure user record exists for FK constraints
    from app.services.user_service import upsert_user
    email = token.get("email", "")
    name = token.get("preferred_username", token.get("name", email))
    avatar = token.get("picture")
    await upsert_user(db, sub=sub, email=email, name=name, avatar=avatar)
    return sub


async def settings_actor(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db=Depends(_get_db),
) -> str:
    """Who asks for the settings of Nesto as a whole: a person's id, or SETUP
    for a set-up session (signed in with the backup code, which only works
    while no sign-in provider is in effect). Only the settings routes take
    this; everything else wants a person."""
    if credentials is not None and backup.accepts(credentials.credentials):
        return SETUP
    return await get_current_user_id(await decode_token(credentials, request), db)
