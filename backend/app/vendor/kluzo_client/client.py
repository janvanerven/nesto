"""The Kluzo client. One instance per app; safe to share between threads."""

from __future__ import annotations

import copy
import hashlib
import logging
import json
import os
import re
import secrets as randoms
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from urllib.parse import quote

import httpx

from . import store as stores
from .cache import AllowCache, jwt_expiry, key_of
from .kept import Kept
from .models import (
    NO_ANSWER,
    OIDC,
    Decision,
    Denied,
    Device,
    Directory,
    FreshLoginRequired,
    KluzoError,
    KluzoUnavailable,
    Mismatch,
    NotEnrolled,
    Preferences,
    State,
)
from .shadow import ShadowQueue
from .transport import Answer, Transport, Unreachable

log = logging.getLogger("kluzo_client")

MODES = ("off", "shadow", "enforce")
BATCH_SIZE = 200
# How many askers' directories and how many principals' preferences are kept for an outage.
KEPT_DIRECTORIES = 200
KEPT_PREFERENCES = 1000
# Collecting the client secret works once, so give that answer longer to arrive.
COLLECT_TIMEOUT = 15.0
_NAME = re.compile(r"[a-z][a-z0-9_]{0,30}")
_INSTANCE = re.compile(r"[A-Za-z0-9._~@-]{1,200}")
# The answers that say Kluzo will not listen to this app at all. Not an outage.
_SHUT_OUT = {
    (403, "app_disabled"): "this app is disabled in Kluzo",
    (401, "invalid_client"): "Kluzo does not accept this app's client id and secret",
}
# The statuses with which Kluzo judges a posted manifest: the same one gets the same answer.
_REFUSED = (400, 403, 409, 413, 422)

Principal = str | Mapping[str, str]  # "user:jan" or {"external_id": "<sub>"}


def _hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def poll_key(secret: str) -> str:
    """Reads the state of a request. Sent while the request waits, so that the secret itself,
    which collects the credentials, is sent only once, after approval."""
    return hashlib.sha256(f"kluzo-poll-v1\n{secret}".encode()).hexdigest()


def fingerprint(secret_hash: str, poll_hash: str, kind: str, body: bytes) -> str:
    """What the app and Kluzo's administrator compare: 64 bits of a hash over the two hashes
    and the manifest as sent. `kind` is "json" or "yaml"."""
    head = f"kluzo-fingerprint-v1\n{secret_hash}\n{poll_hash}\n{kind}\n".encode()
    digest = hashlib.sha256(head + body).hexdigest()
    return "-".join(digest[i:i + 4] for i in range(0, 16, 4)).upper()


def log_mismatch(record: Mismatch) -> None:
    what = "could not be asked" if record.reason in NO_ANSWER else "mismatch"
    log.warning(
        "Kluzo %s: permission=%s resource=%s legacy=%s kluzo=%s reason=%s decision=%s "
        "subject=%s context=%s",
        what, record.permission, record.resource, record.legacy, record.kluzo,
        record.reason, record.decision_id, record.subject, record.context,
    )


class Kluzo:
    def __init__(
        self,
        hub_url: str | None,
        *,
        data_dir: str | os.PathLike | None = None,
        store: stores.Store | None = None,
        enrol_token: str | None = None,
        manifest: Mapping | str | os.PathLike | None = None,
        mode: str | Callable[[], str] = "enforce",
        cache_seconds: float = 30,
        deny_cache_seconds: float = 5,
        timeout: float = 3.0,
        on_mismatch: Callable[[Mismatch], None] | None = None,
        shadow_sync: bool = False,
        shadow_queue_size: int = 1000,
        poll_seconds: float = 5.0,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        """`manifest` is a dict, or the path of a .json, .yaml or .yml file. Without an
        `enrol_token` an app that has no credentials asks to enrol by itself: show
        `fingerprint` to whoever administers the app while `state` is `requested`.

        The credentials are kept by `store`, or else in `data_dir`; give one of the two.
        `deny_cache_seconds` keeps a `no_grant` answer that long; 0 switches that off.
        `shadow_sync` makes `guard` wait for Kluzo in shadow mode, for tests."""
        if not callable(mode) and mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        self.hub_url = (hub_url or "").rstrip("/")
        if store is None and data_dir is None:
            raise ValueError("give data_dir or store")
        self.data_dir = None if data_dir is None else Path(data_dir)
        self._store = stores.FileStore(data_dir) if store is None else store
        self._shadow_sync = shadow_sync
        self._shadow = ShadowQueue(shadow_queue_size)
        self.on_mismatch = on_mismatch or log_mismatch
        self._enrol_token = enrol_token or None
        self._manifest = manifest
        self._mode = mode
        self._timeout = timeout
        self._poll_seconds = poll_seconds
        self._http = Transport(timeout, transport)
        self._cache = AllowCache(cache_seconds, clock, deny_cache_seconds)
        self._directories = Kept(
            self._store, "directory", size=KEPT_DIRECTORIES, value="apps", owner=self._owner,
            valid=lambda e: isinstance(e.get("apps"), list) and all(_is_app(a) for a in e["apps"]),
            lasting=lambda asker: not asker.startswith("token:"))
        self._preferences = Kept(
            self._store, "preferences", size=KEPT_PREFERENCES, value="values", owner=self._owner,
            valid=lambda e: _are_preferences(e.get("values"), e.get("own")))

        self._credentials: stores.Credentials | None = None
        self._state = State.NOT_ENROLLED
        self._widened: list[str] = []
        self.rejection_reason: str | None = None
        self.last_error: str | None = None

        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._first_round = threading.Event()
        self._settled = threading.Event()
        self._stop = threading.Event()
        self._posted = False
        self._refusal: str | None = None  # why the posted manifest was not taken
        self._request_secret: str | None = None  # for enrolment by request
        self._fingerprint: str | None = None
        self._collecting = False  # the secret was sent to collect with
        self._shut_out: State | None = None

    @classmethod
    def from_env(cls, *, data_dir: str | os.PathLike | None = None, **kwargs) -> Kluzo:
        """Reads HUB_URL and HUB_ENROL_TOKEN. Without HUB_URL every check denies."""
        return cls(os.environ.get("HUB_URL"), data_dir=data_dir,
                   enrol_token=os.environ.get("HUB_ENROL_TOKEN"), **kwargs)

    def __repr__(self) -> str:
        return f"<Kluzo {self.hub_url or '(no address)'} state={self.state}>"

    def __enter__(self) -> Kluzo:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        """Gives waiting shadow checks about a second, then stops. For good: a later `start`
        does nothing."""
        self._shadow.close()
        # Under the lock of `start`: the thread it makes is either running by now or never made.
        with self._lock:
            self._stop.set()
            thread = self._thread
        if thread:
            thread.join(timeout=1)
        self._http.close()

    # -- enrolment and manifest -------------------------------------------------

    @property
    def state(self) -> State:
        if self._shut_out:
            return self._shut_out
        if self._state in (State.NOT_ENROLLED, State.PENDING, State.REQUESTED, State.REFUSED):
            if self._load_credentials():
                return State.READY
        return self._state

    @property
    def fingerprint(self) -> str | None:
        """Of the request to enrol, such as `4F2A-91C3-7B0E-D5A8`: Kluzo shows the same beside
        the request. None once enrolled, with an enrolment token, and before `start`."""
        return None if self._load_credentials() else self._fingerprint

    @property
    def widened(self) -> list[str]:
        """What the waiting manifest asks for on top of the one in force."""
        return list(self._widened)

    @property
    def secret_for(self) -> str | None:
        """What the client secret is for: `sign_in` (the app's sign-in client's own, also good
        towards Kluzo) or `kluzo` (made by Kluzo for an app whose sign-in client is public:
        good for Kluzo only). None before enrolment."""
        c = self._load_credentials()
        return c.secret_for if c else None

    @property
    def oidc(self) -> OIDC | None:
        """For the app's own login. `client_secret` is None for a public client."""
        c = self._load_credentials()
        if c is None:
            return None
        return OIDC(c.issuer, c.client_id, c.client_secret if c.secret_for == "sign_in" else None)

    def start(self) -> State:
        """Enrol or re-post the manifest. Waits at most about twice `timeout`;
        anything unfinished carries on in a background thread."""
        with self._lock:
            if self._stop.is_set():  # closed: there is no round to wait for
                return self.state
            if not (self._thread and self._thread.is_alive()):
                self._first_round.clear()
                self._settled.clear()
                self._posted, self._refusal = False, None
                if self._state is State.REFUSED:
                    self._state = State.NOT_ENROLLED
                thread = threading.Thread(target=self._run, name="kluzo", daemon=True)
                thread.start()
                self._thread = thread  # only one that runs: `close` joins it
        self._first_round.wait(2 * self._timeout)
        return self.state

    def wait_until_ready(self, timeout: float | None = None) -> bool:
        """True once the app has credentials. False on timeout, rejection or a dead end."""
        end = None if timeout is None else time.monotonic() + timeout
        if self._thread is None and not self._load_credentials():
            self.start()
        while True:
            if self._load_credentials():
                return True
            if self._settled.is_set() or self._stop.is_set():
                return False
            left = 0.2 if end is None else min(0.2, end - time.monotonic())
            if left <= 0:
                return False
            self._settled.wait(left)

    def _load_credentials(self) -> stores.Credentials | None:
        if self._credentials is None:
            try:
                data = self._store.load()
            except Exception as error:
                # The app's own store may quote what it holds: keep only the kind of error.
                own = isinstance(self._store, stores.FileStore)
                self.last_error = (str(error) if own
                                   else f"credentials could not be read: {type(error).__name__}")
                return None
            self._credentials = stores.parse(data)
            asking = isinstance(data, dict) and stores.REQUEST_KEY in data
            if data is not None and self._credentials is None and not asking:
                self.last_error = "the stored credentials are not usable"
        return self._credentials

    def _run(self) -> None:
        delay = self._poll_seconds
        try:
            while not self._stop.is_set():
                try:
                    done = self._round()
                except Exception as error:  # the thread must survive a bad round
                    self.last_error = type(error).__name__
                    if isinstance(error, Unreachable):
                        self.last_error = f"Kluzo unreachable: {error}"
                    log.warning("Kluzo start-up failed: %s", self.last_error)
                    done = False
                self._first_round.set()
                if done:
                    return
                self._stop.wait(delay)
                delay = min(delay * 2, max(30.0, self._poll_seconds))
        finally:
            self._first_round.set()
            self._settled.set()

    def _round(self) -> bool:
        """One step of start-up. True when there is nothing left to try."""
        if not self.hub_url:
            self._state = State.READY if self._load_credentials() else State.NOT_ENROLLED
            return True
        if self._load_credentials():
            return self._post_manifest()
        if self._enrol_token:
            return self._enrol()
        if self._manifest is None:
            self._state = State.NOT_ENROLLED
            return True
        return self._request()

    def _manifest_body(self) -> dict:
        if isinstance(self._manifest, Mapping):
            return {"json": dict(self._manifest)}
        path = Path(self._manifest)
        kind = "yaml" if path.suffix in (".yaml", ".yml") else "json"
        return {"content": path.read_bytes(), "headers": {"Content-Type": f"application/{kind}"}}

    # -- enrolment by request -----------------------------------------------------

    def _secret_of_request(self) -> str:
        """The one in the store, else the one in memory, else a new one that is stored."""
        data = self._store.load()  # raises: never replace what cannot be read
        found = data.get(stores.REQUEST_KEY) if isinstance(data, dict) else None
        if isinstance(found, str) and len(found) >= 32:
            self._request_secret = found
        elif self._request_secret is None:
            self._new_secret()
        return self._request_secret

    def _new_secret(self) -> None:
        secret = randoms.token_urlsafe(32)
        try:
            data = self._store.load()
            if stores.parse(data) is None:  # never over credentials another process just saved
                self._store.save(dict(data or {}) | {stores.REQUEST_KEY: secret})
        except Exception as error:
            log.warning("Kluzo: the request secret could not be stored (%s); after a restart the "
                        "app asks again, with another fingerprint", type(error).__name__)
        self._request_secret = secret

    def _request(self) -> bool:
        """Ask to enrol, or see how the request stands, and collect once it is approved."""
        secret = self._secret_of_request()
        key = poll_key(secret)
        body = self._manifest_body()
        if "content" in body:
            content, content_type = body["content"], body["headers"]["Content-Type"]
        else:
            content, content_type = json.dumps(body["json"]).encode(), "application/json"
        kind = "yaml" if "yaml" in content_type else "json"
        self._fingerprint = fingerprint(_hex(secret), _hex(key), kind, content)
        url = f"{self.hub_url}/v1/enrol/requests"

        if not self._posted:
            answer = self._http.send("POST", url, retry=True, content=content, headers={
                "Content-Type": content_type, "Kluzo-Secret-Hash": _hex(secret), "Kluzo-Poll-Hash": _hex(key)})
            if answer.status != 202:
                self._state = State.NOT_ENROLLED
                self.last_error = f"request not accepted: {self._describe(answer)}"
                log.warning("Kluzo: %s", self.last_error)
                if answer.status in (400, 413, 422):  # the same manifest gets the same answer
                    self._state = State.REFUSED
                    return True
                return False
            self._posted, self.last_error = True, None
            log.info("Kluzo: asked to enrol; approve the request with fingerprint %s", self._fingerprint)

        answer = self._http.send("GET", url, retry=False, headers={"Authorization": f"Bearer {key}"})
        data = answer.body if isinstance(answer.body, dict) else {}
        status = data.get("status") if answer.status == 200 else None
        if status == "pending":
            self._state, self.last_error = State.REQUESTED, None
            return False
        if status == "rejected":
            self._state = State.REJECTED
            self.rejection_reason = str(data.get("reason") or "")
            log.warning("Kluzo rejected the request: %s", self._scrub(self.rejection_reason))
            self._new_secret()  # for the next start: a rejected request stays rejected
            return True
        if status == "approved":
            return self._collect(url, secret)
        # Another process sharing the store may have collected in the meantime.
        if self._load_credentials():
            self._state = State.READY
            return True
        self._state = State.NOT_ENROLLED
        if answer.status == 404 and _code(answer) == "nothing_to_collect":
            if self._collecting:  # the answer to the collection was lost: it works once
                self._collecting = False
                self._new_secret()
            self._posted = False  # expired or gone: ask again
        self.last_error = self._describe(answer)
        return False

    def _collect(self, url: str, secret: str) -> bool:
        # Kluzo hands the secret out once: do not collect into a store that does not work.
        if isinstance(self._store, stores.FileStore):
            self._store.ensure_writable()
        else:
            self._store.load()
        self._collecting = True
        answer = self._http.send("POST", f"{url}/collect", retry=False,
                                 headers={"Authorization": f"Bearer {secret}"},
                                 timeout=max(COLLECT_TIMEOUT, self._timeout))
        credentials = stores.parse(answer.body) if answer.status == 200 else None
        if credentials is None:
            self.last_error = f"the approved request could not be collected: {self._describe(answer)}"
            log.error("Kluzo: %s", self.last_error)
            return False
        self._collecting = False
        return self._keep_credentials(credentials, "ask to enrol again")

    def _keep_credentials(self, credentials: stores.Credentials, again: str) -> bool:
        self._credentials = credentials  # usable even if saving fails
        self._state, self.last_error = State.READY, None
        try:
            self._store.save(credentials.as_dict())
        except Exception as error:
            self.last_error = f"credentials could not be saved: {type(error).__name__}"
            log.error("Kluzo: %s; after a restart the app has to %s", self.last_error, again)
        return True

    def _enrol(self) -> bool:
        # Kluzo hands the secret out once: do not collect into a store that does not work.
        if isinstance(self._store, stores.FileStore):
            self._store.ensure_writable()
        else:
            self._store.load()
        bearer = {"Authorization": f"Bearer {self._enrol_token}"}
        url = f"{self.hub_url}/v1/enrol"
        if not self._posted and self._manifest is not None:
            body = self._manifest_body()
            answer = self._http.send(
                "POST", url, retry=True, json=body.get("json"), content=body.get("content"),
                headers=bearer | body.get("headers", {}),
            )
            if answer.status == 202:
                self._posted, self.last_error = True, None
            else:
                # Not the end: the GET below may still hand out an approval made earlier.
                self.last_error = f"manifest not accepted: {self._describe(answer)}"
                if answer.status in _REFUSED and _code(answer):
                    self._posted, self._refusal = True, self.last_error
                    log.warning("Kluzo: %s", self.last_error)

        answer = self._http.send(
            "GET", url, retry=False, headers=bearer,
            timeout=max(COLLECT_TIMEOUT, self._timeout),
        )
        data = answer.body if isinstance(answer.body, dict) else {}
        status = data.get("status") if answer.status == 200 else None
        if status == "approved":
            credentials = stores.parse(data)
            if credentials is None:
                self.last_error = "approved, but the answer held no usable credentials"
                log.error("Kluzo: %s", self.last_error)
                return False
            return self._keep_credentials(credentials, "enrol with a new token")
        if status == "pending":
            self._state, self.last_error = State.PENDING, self._refusal
            return False
        if status == "rejected":
            self._state, self.last_error = State.REJECTED, self._refusal
            self.rejection_reason = str(data.get("reason") or "")
            log.warning("Kluzo rejected the enrolment: %s", self._scrub(self.rejection_reason))
            return True
        # Another process sharing the store may have collected in the meantime.
        if self._load_credentials():
            self._state = State.READY
            return True
        if answer.status == 404 and _code(answer) == "nothing_posted" and self._manifest is not None:
            # Kluzo holds no manifest, so the answer to the POST is what says why.
            if self._refusal:
                # Stop: only a restart, or `start` again, brings another manifest.
                self._state, self.last_error = State.REFUSED, self._refusal
                return True
            if not self._posted:
                self._state = State.NOT_ENROLLED
                return False
        self._state = State.NOT_ENROLLED
        self.last_error = self._describe(answer)
        log.warning("Kluzo enrolment failed: %s", self.last_error)
        return answer.status in (401, 403, 410)

    def _post_manifest(self) -> bool:
        if self._state is not State.MANIFEST_PENDING:
            self._state = State.READY
        if self._manifest is None:
            return True
        body = self._manifest_body()
        try:
            answer = self._http.send(
                "PUT", f"{self.hub_url}/v1/manifest", retry=True, auth=self._auth(),
                **body,
            )
        except Unreachable as error:
            self.last_error = f"manifest not posted: {error}"
            return False
        data = answer.body if isinstance(answer.body, dict) else {}
        self._observe(answer, None)
        self._heard(answer)
        if answer.status == 200 and data.get("status") == "active":
            self._state, self._widened, self.last_error = State.READY, [], None
            return True
        if answer.status == 202 and data.get("status") == "pending":
            widened = data.get("widened")
            self._widened = [str(w) for w in widened] if isinstance(widened, list) else []
            self._state, self.last_error = State.MANIFEST_PENDING, None
            log.warning("Kluzo: the wider manifest waits for approval: %s",
                        ", ".join(self._widened))
            return True
        self.last_error = f"manifest not accepted: {self._describe(answer)}"
        log.warning("Kluzo: %s", self.last_error)
        return answer.status < 500

    # -- decisions --------------------------------------------------------------

    def check(self, permission: str, resource: str, *, token: str | None = None,
              actor_token: str | None = None, subject: Principal | None = None,
              auth_time: int | None = None, device=None, fresh: bool = False) -> Decision:
        """Never raises. No clear allow from Kluzo is a deny."""
        who = dict(token=token, actor_token=actor_token, subject=subject,
                   auth_time=auth_time, device=device)
        return self.check_many([(permission, resource)], fresh=fresh, _single=True, **who)[0]

    def check_many(self, checks: Iterable[tuple[str, str]], *, token: str | None = None,
                   actor_token: str | None = None, subject: Principal | None = None,
                   auth_time: int | None = None, device=None, fresh: bool = False,
                   _single: bool = False) -> list[Decision]:
        """One decision per (permission, resource), in order. Never raises.

        Kluzo is asked only about those the cache cannot answer."""
        items: list = []
        try:
            items = list(checks)
            if not items:
                return []
            who = self._who(token, actor_token, subject, auth_time, device)
            asked = [{"permission": p, "resource": r} for p, r in items]
            keys = [key_of(who | one) for one in asked]
            clears = self._cache.clears
            results = [None if fresh else self._cache.get(key) for key in keys]
            missing = [i for i, hit in enumerate(results) if hit is None]
            if not missing:
                return results
            expiries = [e for e in (jwt_expiry(token), jwt_expiry(actor_token)) if e is not None]
            expiry = min(expiries, default=None)
            size = 1 if _single else BATCH_SIZE

            def ask(wanted: list[int]) -> None:
                for start in range(0, len(wanted), size):
                    chunk = wanted[start:start + size]
                    answered = self._ask(who, [asked[i] for i in chunk], [keys[i] for i in chunk],
                                         _single, fresh, expiry)
                    for i, decision in zip(chunk, answered, strict=True):
                        results[i] = decision

            kept = [i for i, hit in enumerate(results) if hit is not None]
            ask(missing)
            # The answers showed that something changed: what came from the cache is out of date.
            if kept and self._cache.clears != clears:
                ask(kept)
            return results
        except Exception as error:  # includes bad arguments: deny, never raise
            log.warning("Kluzo check could not be made: %s", type(error).__name__)
            return [Decision(False, "kluzo_error") for _ in items or [None]]

    def _ask(self, who, asked, keys, single, fresh, expiry) -> list[Decision]:
        def denied(reason: str, why: str) -> list[Decision]:
            log.warning("Kluzo check denied for want of an answer: %s", why)
            for key in keys:
                self._cache.drop(key)
            return [Decision(False, reason) for _ in asked]

        credentials = self._load_credentials()
        if credentials is None or not self.hub_url:
            return denied("kluzo_error", "not enrolled or no address")
        path, body = "/v1/check", who | asked[0]
        if not single:
            path, body = "/v1/check/batch", who | {"checks": asked}
        epoch_at_send, writes = self._cache.snapshot()
        sent_at = self._cache.clock()
        try:
            answer = self._http.send("POST", self.hub_url + path, retry=True, json=body,
                                     auth=self._auth())
        except Unreachable as error:
            return denied("kluzo_unavailable", str(error))
        data = answer.body if isinstance(answer.body, dict) else {}
        body_epoch = data.get("epoch") if type(data.get("epoch")) is int else None
        self._observe(answer, epoch_at_send, body_epoch)
        shut_out = self._heard(answer)
        if answer.status != 200:
            reason = shut_out or ("kluzo_unavailable" if answer.status >= 500 else "kluzo_error")
            # Not the detail: it could quote the forwarded token.
            return denied(reason, f"HTTP {answer.status} {self._error_parts(answer)[0]}")
        rows = [data] if single else data.get("results")
        if not isinstance(rows, list) or len(rows) != len(asked):
            return denied("kluzo_error", "unexpected answer")

        decisions = []
        for row, key in zip(rows, keys, strict=True):
            decision = _decision(row)
            seen = [e for e in (answer.epoch, body_epoch, _row_epoch(row)) if e is not None]
            self._cache.drop(key)
            if not fresh:  # `put` keeps allows, and `no_grant` for a short while
                self._cache.put(key, decision, epoch=min(seen, default=None), writes=writes,
                                sent_at=sent_at, token_expiry=expiry)
            decisions.append(decision)
        return decisions

    def require(self, permission: str, resource: str, *, fresh: bool = False,
                **who) -> Decision:
        """Like `check`, but raises `Denied` or `FreshLoginRequired`."""
        decision = self.check(permission, resource, fresh=fresh, **who)
        if decision.allow is True:
            return decision
        kind = FreshLoginRequired if decision.reason == "fresh_login_required" else Denied
        raise kind(decision, permission, resource)

    @property
    def mode(self) -> str:
        """The switch as it stands now. If it cannot be read: enforce."""
        try:
            mode = self._mode() if callable(self._mode) else self._mode
            if mode in MODES:
                return mode
            log.error("Kluzo mode is not one of %s; enforcing", MODES)
        except Exception as error:
            log.error("Kluzo mode could not be read (%s); enforcing", type(error).__name__)
        return "enforce"

    def guard(self, permission: str, resource: str, *, legacy: Callable[[], bool],
              fresh: bool = False, context: Mapping | None = None, **who) -> bool:
        """The per-app switch: off uses `legacy`, shadow compares, enforce asks Kluzo.

        In shadow mode the legacy answer comes back at once and Kluzo is asked in the
        background. `context` goes into the mismatch record and is never sent."""
        mode = self.mode
        if mode == "off":
            return bool(legacy())
        if mode == "enforce":
            return self.check(permission, resource, fresh=fresh, **who).allow is True
        old = bool(legacy())
        try:
            # Copies: the caller may change its own dicts before the worker gets to them.
            who = {k: dict(v) if isinstance(v, Mapping) else v for k, v in who.items()}
            context = None if context is None else dict(context)

            def compare():
                self._compare(permission, resource, old, fresh, context, who)

            if self._shadow_sync:
                compare()
            else:
                self._shadow.put(compare)
        except Exception as error:  # shadow mode never changes the outcome
            log.warning("Kluzo shadow check failed: %s", type(error).__name__)
        return old

    def _compare(self, permission, resource, old: bool, fresh: bool, context, who) -> None:
        decision = self.check(permission, resource, fresh=fresh, **who)
        # A check cut off by `close` says nothing about the two answers.
        if self._shadow.stopped.is_set() and decision.reason.startswith("kluzo_"):
            return
        if decision.allow != old:
            self.on_mismatch(Mismatch(permission, resource, old, decision.allow,
                                      decision.reason, decision.decision_id,
                                      decision.subject, decision.actor, context))

    @property
    def shadow_dropped(self) -> int:
        """Shadow checks given up because the queue was full or the client closed."""
        return self._shadow.dropped

    def flush(self, timeout: float | None = None) -> bool:
        """For tests: wait for the queued shadow checks. False on timeout."""
        return self._shadow.flush(timeout)

    # -- registry ---------------------------------------------------------------

    def put_instance(self, type: str, instance_id: str, *,
                     owner: Principal | None = None) -> dict:
        body = {} if owner is None else _principal("owner", owner)
        return self._call("PUT", _instance_path(type, instance_id), json=body, writes=True)

    def delete_instance(self, type: str, instance_id: str) -> bool:
        """False when there was no such instance."""
        return self._delete(_instance_path(type, instance_id))

    def grant(self, principal: Principal, permission: str, resource: str) -> dict:
        body = _principal("principal", principal)
        body |= {"permission": permission, "resource": resource}
        return self._call("POST", "/v1/grants", json=body, ok=(200, 201), writes=True)

    def revoke(self, grant_id: str) -> bool:
        return self._delete(f"/v1/grants/{_segment(grant_id)}")

    def list_grants(self, *, resource: str | None = None,
                    principal: str | None = None) -> list[dict]:
        params = {k: v for k, v in (("resource", resource), ("principal", principal)) if v}
        data = self._call("GET", "/v1/grants", params=params, expect=(list, dict))
        if isinstance(data, dict):
            data = data.get("items", data.get("grants"))
        if not isinstance(data, list):
            raise KluzoError("unexpected answer")
        return data

    def put_group(self, name: str, *, display_name: str | None = None,
                  members: Iterable[Principal]) -> dict:
        """Make the group if missing and set its members exactly: {"id", "members", "created"}.
        The name starts with `<app>-`; members are users."""
        body: dict = {"members": [m if isinstance(m, str) else {"external_id": m["external_id"]}
                                  for m in members]}
        if display_name is not None:
            body["display_name"] = display_name
        return self._call("PUT", f"/v1/groups/{_segment(name)}", json=body, writes=True)

    def delete_group(self, name: str) -> bool:
        """Removes the group and its grants. False when there was no such group."""
        return self._delete(f"/v1/groups/{_segment(name.removeprefix('group:'))}")

    def list_groups(self) -> list[dict]:
        """The groups this app manages: [{"id", "display_name", "members"}]."""
        data = self._call("GET", "/v1/groups")
        if not isinstance(data.get("items"), list):
            raise KluzoError("unexpected answer")
        return data["items"]

    def create_device(self, owner: str, name: str, display_name: str | None = None) -> Device:
        """The secret is shown once: give it to the person, do not log it."""
        body = {"owner": owner, "name": name, "display_name": display_name or name}
        data = self._call("POST", "/v1/devices", json=body, ok=(201,), retry=False, writes=True)
        if not isinstance(data.get("id"), str) or not isinstance(data.get("secret"), str):
            raise KluzoError("unexpected answer")
        return Device(data["id"], data["secret"])

    def delete_device(self, name: str) -> bool:
        return self._delete(f"/v1/devices/{_segment(name.removeprefix('device:'))}")

    def permissions(self, principal: Principal | None = None, *, token: str | None = None,
                    scope_all: bool = False, fresh: bool = False) -> dict:
        """What someone may do on this app's types: {"principal", "epoch", "permissions"}.

        Kept for at most `cache_seconds`, and dropped like an allow when the epoch rises;
        `fresh=True` asks again. `principal` is None for an external id Kluzo has never seen."""
        if (principal is None) == (token is None):
            raise ValueError("give exactly one of principal or token")
        params = {"scope": "all"} if scope_all else {}
        if token is not None:
            method, kwargs = "POST", {"params": params, "json": {"token": token}}
        else:
            if isinstance(principal, str):
                params["principal"] = principal
            else:
                params["principal_external_id"] = principal["external_id"]
            method, kwargs = "GET", {"params": params}
        key = key_of({"permissions": kwargs})
        if fresh:
            self._cache.drop(key)
        else:
            hit = self._cache.get(key)
            if hit is not None:
                return hit
        _, writes = self._cache.snapshot()
        sent_at = self._cache.clock()
        data = self._call(method, "/v1/permissions", **kwargs)
        if not isinstance(data.get("permissions"), list):
            raise KluzoError("unexpected answer")
        if not fresh and type(data.get("epoch")) is int:
            self._cache.put(key, data, epoch=data["epoch"], writes=writes, sent_at=sent_at,
                            token_expiry=jwt_expiry(token))
        return data

    def apps_for(self, principal: str) -> list[dict]:
        return self._call("GET", "/v1/apps", params={"principal": principal}, expect=(list,))

    # -- where the apps are -----------------------------------------------------

    def directory(self, *, token: str | None = None, actor_token: str | None = None,
                  principal: Principal | None = None) -> Directory:
        """The apps for this app; or for the person whose token is forwarded; or, with
        `kluzo:directory read`, for a named principal.

        When Kluzo gives no answer, the last one for the same asker comes back with
        `kept=True`. Raises `KluzoUnavailable` when there is none."""
        if token is not None and principal is not None:
            raise ValueError("give token or principal, not both")
        if token is None and actor_token is not None:
            raise ValueError("actor_token goes with token")
        if token is not None:
            body = {"token": token} | ({} if actor_token is None else {"actor_token": actor_token})
            method, kwargs = "POST", {"json": body}
            # A hash, kept in memory only: nothing about a token is written anywhere.
            asker = "token:" + hashlib.sha256(f"{token} {actor_token}".encode()).hexdigest()
        elif principal is None:
            method, kwargs, asker = "GET", {}, "self"
        else:
            params = _principal("principal", principal)
            method, kwargs = "GET", {"params": params}
            asker = "&".join(f"{k}={v}" for k, v in params.items())
        try:
            data = self._call(method, "/v1/directory", **kwargs)
        except KluzoUnavailable:
            kept = self._directories.get(asker)
            if kept is None:
                raise
            log.warning("Kluzo cannot be asked for the directory: using the kept one")
            return Directory(kept["apps"], kept.get("principal"), True, kept["seen_at"])
        except NotEnrolled:
            raise
        except KluzoError as error:
            # Kluzo answered and said no: what it said before no longer stands.
            self._directories.put(asker, None, everything=(error.status, error.code) in _SHUT_OUT)
            raise
        apps = data.get("apps")
        if not isinstance(apps, list) or not all(_is_app(a) for a in apps):
            raise KluzoError("unexpected answer")
        who = data.get("principal") if isinstance(data.get("principal"), str) else None
        now = time.time()
        self._directories.put(asker, {"apps": copy.deepcopy(apps), "principal": who, "seen_at": now})
        return Directory(apps, who, False, now)

    def _owner(self) -> list[str]:
        """Whose directory a kept copy is: another Kluzo or enrolment never gets it."""
        credentials = self._load_credentials()
        return [self.hub_url, credentials.client_id if credentials else ""]

    # -- what the person chose --------------------------------------------------

    def preferences(self, subject: Principal, *, fresh: bool = False) -> Preferences:
        """A person's shared preferences, or an agent's: its owner's with its own on top.
        For someone who may open this app. Never raises for want of an answer.

        Kept for at most `cache_seconds`, and dropped when the epoch rises; `fresh=True` asks
        again. When Kluzo cannot be reached the last answer comes back with `kept=True`. With no
        answer at all, or a refusal, nothing is chosen and `known` is False: use your defaults."""
        params = _principal("subject", subject)
        asker = _asker(params)
        key = key_of({"preferences": params})
        if fresh:
            self._cache.drop(key)
        else:
            hit = self._cache.get(key)
            if hit is not None:
                return _preferences(hit, time.time())
        _, writes = self._cache.snapshot()
        sent_at = self._cache.clock()
        try:
            data = self._call("GET", "/v1/preferences", params=params)
            if not _are_preferences(data.get("preferences"), data.get("own")):
                raise KluzoError("unexpected answer")
        except NotEnrolled:
            return Preferences(known=False)  # nothing kept is this app's before enrolment
        except KluzoUnavailable as error:
            return self._kept_preferences(asker, error)
        except KluzoError as error:
            # Kluzo answered and said no: what it said before no longer stands.
            if error.status:
                self._preferences.put(asker, None, everything=(error.status, error.code) in _SHUT_OUT)
                log.warning("Kluzo gives no preferences: %s", error.code)
                return Preferences(known=False)
            return self._kept_preferences(asker, error)
        now = time.time()
        if not fresh and type(data.get("epoch")) is int:
            self._cache.put(key, data, epoch=data["epoch"], writes=writes, sent_at=sent_at,
                            token_expiry=None)
        if self._cache.snapshot()[1] == writes:  # not older than a change made meanwhile
            self._keep_preferences(asker, data, now)
        return _preferences(data, now)

    def set_preferences(self, subject: Principal, changes: Mapping[str, str | None]) -> Preferences:
        """Change what the person using your app chose: only the keys given, None unsets. For a
        person who may open this app; never for an agent. Raises `KluzoError`, with the code
        `invalid_preference` for a key or value Kluzo does not take."""
        params = _principal("subject", subject)
        wire = subject if isinstance(subject, str) else {"external_id": subject["external_id"]}
        data = self._call("PATCH", "/v1/preferences",
                          json={"subject": wire, "preferences": dict(changes)}, writes=True)
        if not _are_preferences(data.get("preferences"), data.get("own")):
            raise KluzoError("unexpected answer")
        now = time.time()
        self._keep_preferences(_asker(params), data, now)
        return _preferences(data, now)

    def _keep_preferences(self, asker: str, data: dict, now: float) -> None:
        who = data.get("subject") if isinstance(data.get("subject"), str) else None
        self._preferences.put(asker, {"values": dict(data["preferences"]), "own": list(data["own"]),
                                      "subject": who, "seen_at": now})

    def _kept_preferences(self, asker: str, error: KluzoError) -> Preferences:
        kept = self._preferences.get(asker)
        log.warning("Kluzo cannot be asked for preferences (%s)%s", error.code,
                    ": using the kept ones" if kept else "")
        if kept is None:
            return Preferences(known=False)
        return Preferences(kept["values"], frozenset(kept["own"]), kept.get("subject"),
                           kept=True, seen_at=kept["seen_at"])

    # -- plumbing ---------------------------------------------------------------

    def _auth(self) -> httpx.BasicAuth:
        return httpx.BasicAuth(self._credentials.client_id, self._credentials.client_secret)

    def _observe(self, answer: Answer, at_send: int | None, body_epoch: int | None = None):
        seen = [e for e in (answer.epoch, body_epoch) if e is not None]
        if seen:
            self._cache.observe(max(seen), at_send)

    def _heard(self, answer: Answer) -> str | None:
        """Notes whether Kluzo listens to this app. The reason code when it does not."""
        code = _code(answer)
        why = _SHUT_OUT.get((answer.status, code))
        if why:
            self._shut_out = State(code)
            # Our own words: Kluzo's detail could quote what was sent.
            self.last_error = f"HTTP {answer.status} {code}: {why}"
            self._cache.invalidate()
            return code
        if self._shut_out and 200 <= answer.status < 300:
            self._shut_out, self.last_error = None, None
        return None

    def _scrub(self, text: str) -> str:
        secrets = [self._enrol_token, self._request_secret]
        if self._request_secret:
            secrets.append(poll_key(self._request_secret))
        if self._credentials:
            secrets.append(self._credentials.client_secret)
        for secret in secrets:
            if secret:
                text = text.replace(secret, "***")
        return text[:300]

    def _error_parts(self, answer: Answer) -> tuple[str, str]:
        data = answer.body if isinstance(answer.body, dict) else {}
        code, detail = data.get("code"), data.get("detail")
        code = code if isinstance(code, str) else "kluzo_error"
        detail = detail if isinstance(detail, str) else "unexpected answer"
        return self._scrub(code), self._scrub(detail)

    def _describe(self, answer: Answer) -> str:
        code, detail = self._error_parts(answer)
        return f"HTTP {answer.status} {code}: {detail}"

    def _delete(self, path: str) -> bool:
        try:
            self._call("DELETE", path, ok=(204,), expect=None, writes=True)
        except KluzoError as error:
            if error.status == 404:
                return False
            raise
        return True

    def _call(self, method: str, path: str, *, ok=(200,), expect=(dict,), retry=True,
              writes=False, **kwargs):
        if self._load_credentials() is None or not self.hub_url:
            raise NotEnrolled("no credentials or no address", code="not_enrolled")
        at_send, _ = self._cache.snapshot()
        if writes:
            self._cache.invalidate()
        try:
            answer = self._http.send(method, self.hub_url + path, retry=retry,
                                     auth=self._auth(), **kwargs)
        except Unreachable as error:
            answer, failure = None, str(error)
        finally:
            if writes:  # again, for checks that ran while the change was being made
                self._cache.invalidate()
        if answer is None:
            raise KluzoUnavailable(failure, code="kluzo_unavailable")
        body = answer.body if isinstance(answer.body, dict) else {}
        self._observe(answer, at_send, body.get("epoch") if type(body.get("epoch")) is int else None)
        self._heard(answer)
        if answer.status not in ok:
            code, detail = self._error_parts(answer)
            kind = KluzoUnavailable if answer.status >= 500 else KluzoError
            raise kind(detail, code=code, status=answer.status)
        if expect is None:
            return None
        if not isinstance(answer.body, expect):
            raise KluzoError("unexpected answer")
        return answer.body

    def _who(self, token, actor_token, subject, auth_time, device) -> dict:
        """The credential part of a check. Raises on anything doubtful."""
        if sum(v is not None for v in (token, subject, device)) != 1:
            raise ValueError("give exactly one of token, subject or device")
        who: dict = {}
        for name, value in (("token", token), ("actor_token", actor_token)):
            # An empty actor token must not quietly become "no actor".
            if value is not None:
                if not isinstance(value, str) or not value:
                    raise ValueError(f"empty {name}")
                who[name] = value
        if subject is not None:
            if isinstance(subject, str):
                who["subject"] = subject
            else:
                who["subject"] = {"external_id": subject["external_id"]}
        if auth_time is not None:
            who["auth_time"] = int(auth_time)
        if device is not None:
            if isinstance(device, Device):
                who["device"] = {"id": device.id, "secret": device.secret}
            elif isinstance(device, Mapping):
                who["device"] = {"id": device["id"], "secret": device["secret"]}
            else:
                device_id, secret = device
                who["device"] = {"id": device_id, "secret": secret}
        return who


def _code(answer: Answer) -> str | None:
    code = answer.body.get("code") if isinstance(answer.body, dict) else None
    return code if isinstance(code, str) else None


def _decision(row: object) -> Decision:
    """Only an exact boolean true is an allow."""
    if not isinstance(row, dict) or type(row.get("allow")) is not bool:
        return Decision(False, "kluzo_error")

    def text(name: str) -> str | None:
        value = row.get(name)
        return value if isinstance(value, str) else None

    allow = row["allow"]
    reason = text("reason") or ("granted" if allow else "kluzo_error")
    return Decision(allow, reason, text("subject"), text("actor"), text("decision_id"))


def _row_epoch(row: object) -> int | None:
    value = row.get("epoch") if isinstance(row, dict) else None
    return value if type(value) is int else None


def _principal(field: str, value: Principal) -> dict:
    if isinstance(value, str):
        return {field: value}
    return {f"{field}_external_id": value["external_id"]}


def _is_app(entry: object) -> bool:
    return (isinstance(entry, dict) and isinstance(entry.get("app"), str)
            and isinstance(entry.get("addresses"), dict))


def _asker(params: dict) -> str:
    return "&".join(f"{k}={v}" for k, v in params.items())


def _are_preferences(values: object, own: object) -> bool:
    return (isinstance(values, dict) and all(isinstance(v, str) for v in values.values())
            and isinstance(own, list) and all(isinstance(k, str) for k in own))


def _preferences(data: dict, seen_at: float) -> Preferences:
    who = data.get("subject") if isinstance(data.get("subject"), str) else None
    return Preferences(dict(data["preferences"]), frozenset(data["own"]), who, seen_at=seen_at)


def _segment(value: str) -> str:
    # "." and ".." would be folded away by URL normalisation and reach another endpoint.
    if not isinstance(value, str) or value in ("", ".", ".."):
        raise ValueError("not usable in a URL path")
    return quote(value, safe="@~")


def _instance_path(type: str, instance_id: str) -> str:
    if not _NAME.fullmatch(type) or not _INSTANCE.fullmatch(instance_id):
        raise ValueError("invalid resource type or instance id")
    return f"/v1/instances/{type}/{_segment(instance_id)}"
