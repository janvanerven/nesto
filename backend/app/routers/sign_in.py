"""Signing in: what the app needs to start single sign-on, and the backup code.

Both are open to anyone, as a sign-in page is. The app does the OIDC flow
itself in the browser (a public client with PKCE), so all it needs from here is
which provider and which client id; they are set on the Settings page.
"""
import logging

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.services import server_settings
from app.services.setup_session import SESSION_MINUTES, backup, client_address, enabled, throttle

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/sign-in", tags=["sign-in"])


@router.get("")
async def how_to_sign_in():
    provider = server_settings.sign_in()
    return {
        "oidc": {"authority": provider.issuer, "client_id": provider.client_id} if provider.ready else None,
        # The backup code is only a way in while there is no provider
        "code": enabled(),
    }


class CodeSignIn(BaseModel):
    code: str = Field(max_length=200)


@router.post("/code")
async def sign_in_with_code(body: CodeSignIn, request: Request):
    """Start a set-up session with the backup code from the log."""
    address = client_address(request)
    if not enabled():
        raise HTTPException(403, "Single sign-on is set up, so the backup code is not in use. Sign in as yourself.")
    if throttle.blocked(address):
        raise HTTPException(429, "Too many wrong codes. Wait 15 minutes and try again.")
    if not backup.matches(body.code):
        throttle.fail(address)
        logger.warning("A wrong backup code was tried from %s", address)
        if not backup.valid:
            raise HTTPException(401, "The backup code has run out. Restart Nesto for a new one, and look in its log.")
        raise HTTPException(401, "That is not the backup code. It is in Nesto's log, and new after every start.")
    throttle.clear(address)
    logger.warning("Signed in with the backup code from %s: a set-up session", address)
    return {"token": backup.new_session(), "expires_in": SESSION_MINUTES * 60}
