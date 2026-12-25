"""The way in before there is any other: the backup code.

It only exists while no sign-in provider is in effect (none saved, none in the
environment): see ``enabled()``. Then a new code is made at every start and
printed in the log, so only someone who can read the container's log can use
it. It is never written anywhere else and works for a day; after that Nesto
has to be started again for a new one. It is how single sign-on gets set up.
Once a provider is in effect the code is not printed, signing in with it is
refused and set-up sessions end; the settings are then in the hands of the
person who set Nesto up (household_service.is_server_admin).

When the saved provider is wrong and nobody can sign in, the way back is
``python -m app.reset_sign_in`` in the backend container and a restart: with
no provider saved, the code is printed again. No setting and no environment
variable switches the code on beside a provider, or off without one.

Signing in with the code gives a SET-UP session, not a person. It may read and
change the settings of Nesto as a whole (routers/server_settings.py) and
nothing else: every route with household or personal data asks for a person's
token from the sign-in provider (auth.decode_token: RS256, with a key id),
which a set-up token never is. Set-up sessions end with this run of Nesto,
because the key that signs them lives in memory only.
"""
import ipaddress
import logging
import secrets
import time

import jwt
from fastapi import Request

logger = logging.getLogger(__name__)

BACKUP_CODE_HOURS = 24
SESSION_MINUTES = 120
# What a set-up session is called where a person's id would stand
SETUP = "backup-code"

_TYPE = "nesto-setup"


class BackupCode:
    def __init__(self) -> None:
        self.renew()

    def renew(self) -> None:
        self.value = secrets.token_urlsafe(12)
        self.expires_at = time.time() + BACKUP_CODE_HOURS * 3600
        # Signs set-up sessions. New with every code, so they end with it.
        self._signing_key = secrets.token_bytes(32)

    @property
    def valid(self) -> bool:
        return time.time() < self.expires_at

    def matches(self, given: str) -> bool:
        return enabled() and self.valid and secrets.compare_digest(given.strip().encode(), self.value.encode())

    def announce(self) -> None:
        logger.warning(
            "\n-------------------------------------\n"
            " Nesto's backup code, for signing in without single sign-on:\n\n"
            "   %s\n\n"
            " It opens the settings of Nesto, not anyone's household.\n"
            " It works for %d hours. Restart Nesto for a new one.\n"
            "-------------------------------------",
            self.value, BACKUP_CODE_HOURS,
        )

    def new_session(self) -> str:
        now = int(time.time())
        return jwt.encode(
            {"sub": SETUP, "typ": _TYPE, "iat": now, "exp": now + SESSION_MINUTES * 60},
            self._signing_key, algorithm="HS256",
        )

    def accepts(self, token: str) -> bool:
        """Is this a set-up session made in this run of Nesto, and is set-up still on?"""
        if not enabled():
            return False
        try:
            claims = jwt.decode(
                token, self._signing_key, algorithms=["HS256"],
                options={"require": ["exp", "iat", "sub"]},
            )
        except jwt.PyJWTError:
            return False
        return claims.get("typ") == _TYPE and claims.get("sub") == SETUP


backup = BackupCode()


def enabled() -> bool:
    """The code and its sessions only work while no sign-in provider is in effect."""
    from app.services import server_settings

    return not server_settings.sign_in().ready


def announce_if_enabled() -> None:
    """At start, and when single sign-on is removed in Settings: a new code in the log."""
    if enabled():
        backup.renew()
        backup.announce()
    else:
        logger.info(
            "Single sign-on is set up, so there is no backup code. If nobody can sign in because the "
            "saved provider is wrong: run 'python -m app.reset_sign_in' in this container and restart."
        )


class Throttle:
    """Five wrong codes from one address lock it out for fifteen minutes."""

    def __init__(self, attempts: int = 5, window: int = 900):
        self.attempts = attempts
        self.window = window
        self._failures: dict[str, list[float]] = {}

    def _recent(self, key: str) -> list[float]:
        cutoff = time.monotonic() - self.window
        recent = [t for t in self._failures.get(key, []) if t > cutoff]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)
        return recent

    def blocked(self, key: str) -> bool:
        return len(self._recent(key)) >= self.attempts

    def fail(self, key: str) -> None:
        self._failures.setdefault(key, []).append(time.monotonic())
        if len(self._failures) > 10000:
            for other in list(self._failures):
                self._recent(other)

    def clear(self, key: str) -> None:
        self._failures.pop(key, None)


throttle = Throttle()


def client_address(request: Request) -> str:
    """The visitor's address, for the lockout.

    The backend is reached through the nginx container, which puts the
    visitor's address in X-Real-IP (after its own handling of a TLS proxy in
    front). That header is only believed when the request itself comes from a
    private address, which is where nginx is; anyone else is taken as they come.
    """
    peer = request.client.host if request.client else ""
    try:
        inside = ipaddress.ip_address(peer).is_private
    except ValueError:
        inside = False
    if inside:
        named = request.headers.get("x-real-ip", "").strip()
        try:
            return str(ipaddress.ip_address(named))
        except ValueError:
            pass
    return peer or "unknown"
