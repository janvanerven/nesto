"""The cache of allows and permission lists, and briefly of `no_grant` denies.

A higher epoch empties it. No other deny goes in."""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import threading
import time
from collections.abc import Callable
from dataclasses import replace

from .models import Decision

MAX_ENTRIES = 10_000


def key_of(request: dict) -> str:
    """A hash of everything that was asked, so no token or secret is kept."""
    return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()


def jwt_expiry(token: object) -> float | None:
    """`exp` of a JWT, unverified. Only ever used to shorten how long an allow is kept."""
    if not isinstance(token, str):
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        claims = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
        exp = claims["exp"]
        return float(exp) if type(exp) in (int, float) else None
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
        return None


class AllowCache:
    def __init__(self, seconds: float, clock: Callable[[], float] = time.monotonic,
                 deny_seconds: float = 0):
        self.seconds = seconds
        self.deny_seconds = deny_seconds
        self.clears = 0  # times everything was thrown away
        self.clock = clock
        self.epoch: int | None = None
        self.writes = 0  # changes made through this client
        self._entries: dict[str, tuple[float, Decision | dict]] = {}
        self._lock = threading.Lock()

    def snapshot(self) -> tuple[int | None, int]:
        """Taken before a request is sent."""
        with self._lock:
            return self.epoch, self.writes

    def observe(self, epoch: int, epoch_at_send: int | None) -> None:
        with self._lock:
            higher = self.epoch is None or epoch > self.epoch
            # Lower than what was already known when the request left: the server's counter
            # went back (a restored database). A merely late answer does not match this.
            reset = epoch_at_send is not None and epoch < epoch_at_send
            if higher or reset:
                self.epoch = epoch
                self.clears += 1
                self._entries.clear()

    def invalidate(self) -> None:
        with self._lock:
            self.writes += 1
            self.clears += 1
            self._entries.clear()

    def get(self, key: str) -> Decision | dict | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if self.clock() >= entry[0]:
                del self._entries[key]
                return None
            value = entry[1]
            if isinstance(value, Decision):
                return replace(value, cached=True)
            return copy.deepcopy(value)

    def drop(self, key: str) -> None:
        with self._lock:
            self._entries.pop(key, None)

    def put(
        self,
        key: str,
        value: Decision | dict,
        *,
        epoch: int | None,
        writes: int,
        sent_at: float,
        token_expiry: float | None,
    ) -> None:
        seconds = self.seconds
        if isinstance(value, Decision) and value.allow is not True:
            if value.reason != "no_grant":
                return
            seconds = self.deny_seconds
        if seconds <= 0 or epoch is None:
            return
        expires = sent_at + seconds
        if token_expiry is not None:
            expires = min(expires, self.clock() + (token_expiry - time.time()))
        with self._lock:
            # An answer from before a newer epoch or a local change must not be kept.
            if epoch != self.epoch or writes != self.writes or expires <= self.clock():
                return
            if len(self._entries) >= MAX_ENTRIES:
                self._entries.clear()
            self._entries[key] = (expires, value if isinstance(value, Decision)
                                  else copy.deepcopy(value))
