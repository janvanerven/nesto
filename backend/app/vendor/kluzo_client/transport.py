"""HTTP to Kluzo: bounded in time, one quick retry, and no secrets in any error."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass

import httpx

MAX_BODY = 5 * 1024 * 1024
CONNECTION_ERRORS = (httpx.ConnectError, httpx.ReadError, httpx.WriteError,
                     httpx.RemoteProtocolError)


@dataclass(frozen=True)
class Answer:
    status: int
    body: object  # parsed JSON, or None
    epoch: int | None  # the Kluzo-Epoch header


class Unreachable(Exception):
    """Carries the kind of failure only, never the request."""


class Transport:
    def __init__(self, timeout: float, transport: httpx.BaseTransport | None = None):
        self.timeout = timeout
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def close(self) -> None:
        self._client.close()

    def send(self, method: str, url: str, *, retry: bool, timeout: float | None = None,
             **kwargs) -> Answer:
        timeout = timeout or self.timeout
        started = time.monotonic()
        deadline = started + 2 * timeout
        attempts = 2 if retry else 1
        while True:
            attempts -= 1
            try:
                return self._once(method, url, min(timeout, deadline - time.monotonic()),
                                  deadline, kwargs)
            except Exception as error:  # anything at all means there is no answer
                kind = type(error).__name__
                quick = time.monotonic() - started < timeout
                if not (attempts and quick and isinstance(error, CONNECTION_ERRORS)):
                    break
        # Raised outside the except block so the httpx request is not chained to it.
        raise Unreachable(kind)

    def _once(self, method, url, timeout, deadline, kwargs) -> Answer:
        chunks, size = [], 0
        with self._client.stream(method, url, timeout=timeout, **kwargs) as response:
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > MAX_BODY or time.monotonic() > deadline:
                    raise httpx.ReadTimeout("answer too slow or too large")
                chunks.append(chunk)
        try:
            body = json.loads(b"".join(chunks))
        except (ValueError, RecursionError):
            body = None
        header = response.headers.get("Kluzo-Epoch", "")
        epoch = int(header) if header.isascii() and header.isdigit() and len(header) < 20 else None
        return Answer(response.status_code, body, epoch)
