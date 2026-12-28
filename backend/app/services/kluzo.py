"""Nesto's connection to Kluzo, the household's authorisation service.

Kluzo is optional: Nesto's own rules answer every request. One thing Kluzo adds:
it can make someone an administrator of Nesto as a whole (``administers``). Nesto tells Kluzo which households there are, who owns and belongs to
each, and who looks after Nesto as a whole, asks it the same questions in the
background (app/kluzo_gate.py) and writes down where Kluzo says no to what
Nesto allowed. See docs/plans/2026-12-26-kluzo.md.

Connecting is by request only: Nesto asks, the Settings page shows a
fingerprint, and whoever runs Kluzo approves the request that has the same one.
Nesto asks Kluzo to take over the client people already sign in with and never
changes its sign-in from the answer: one with another issuer or client ID is
refused and nothing of it is kept. Approving the request leaves who may sign in
as it was; an administrator of Kluzo can later have Kluzo decide that.

That client is public (the browser signs in with PKCE and no secret), so the
secret Kluzo gives Nesto is one Kluzo makes itself (``secret_for: kluzo``). It
is for calls from this server to Kluzo and nothing else: never for sign-in,
never to the browser, in no answer and no log.

The vendored client talks with blocking httpx, so it is only ever called from a
thread of its own or through ``asyncio.to_thread``, never on the event loop.
``guard`` in shadow mode is the exception: it only puts the question in a queue.
Everything saved goes through services/server_settings.py, the credentials and
the request's secret sealed, and bound to the one address of Kluzo they are
from. All that leaves Nesto is ids, the permission names, the profile titles,
two fixed group names and Nesto's own address.
"""
import asyncio
import collections
import logging
import threading
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, func, or_, select

from app.database import async_session
from app.models.household import Household, HouseholdMember
from app.models.kluzo_mismatch import KluzoMismatch
from app.services import server_settings
from app.vendor.kluzo_client import Kluzo, KluzoError, Mismatch, State

logger = logging.getLogger(__name__)

HOUSEHOLD = "household"
HOUSEHOLD_PREFIX = "nesto:household/"
INSTALLATION_ID = "nesto"
INSTALLATION = f"nesto:installation/{INSTALLATION_ID}"
ADMINISTER = "administer"
ADMINISTRATORS = "nesto-administrators"
# What every member may do. ``manage`` is the owner's alone: Kluzo gives it,
# with the rest, to the registered owner of the household.
MEMBER_PERMISSIONS = ("read", "write", "delete")


def _grants(*permissions: str) -> list[dict]:
    return [{"type": HOUSEHOLD, "permission": p, "instances": "own"} for p in permissions]


RESOURCE_TYPES = {
    HOUSEHOLD: {
        "owned": True,
        "permissions": [
            "read", "write",
            {"name": "delete", "destructive": True},
            {"name": "manage", "destructive": True},
        ],
        "profiles": [
            {"name": "member", "title": "Member", "description": "Everything a member of the household does.",
             "permissions": list(MEMBER_PERMISSIONS)},
            {"name": "owner", "title": "Owner",
             "description": "A member who may also remove members and hand the household over.",
             "permissions": [*MEMBER_PERMISSIONS, "manage"]},
        ],
    },
    # Not destructive: that would ask for a sign-in of minutes ago at every setting.
    "installation": {"permissions": [ADMINISTER]},
}

PROFILES = [
    {"name": "member", "title": "Household member", "default_for_approver": True,
     "description": "See and change your own household. Deletes nothing.",
     "grants": _grants("read", "write")},
    {"name": "owner", "title": "Household owner",
     "description": "Your own household, with deleting and looking after its members.",
     "grants": _grants("read", "write", "delete", "manage")},
    {"name": "administrator", "title": "Nesto administrator",
     "description": "The settings of Nesto as a whole. Gives nothing on any household.",
     "grants": [{"type": "installation", "permission": ADMINISTER, "instances": "all"}]},
]

# The saved settings that belong to one address of Kluzo
_CONNECTION = ("kluzo_credentials", "kluzo_asking", "kluzo_problem")
_MAX_MISMATCHES = 500
# For this long after a change, a difference would only say that Kluzo has not heard yet
_SETTLE_SECONDS = 60
# A change is told a moment later, so that several go together
_DEBOUNCE_SECONDS = 3
_IDLE_SECONDS = 30
_ASKING_SECONDS = 5
_RETRY_SECONDS = (5, 300)

# For the tests: an ``httpx`` transport in place of the network, shadow checks
# that run at once, how soon a waiting request is looked at again, and where
# sessions on the database come from.
transport = None
shadow_sync = False
poll_seconds = 5.0
sessions = async_session

_client: Kluzo | None = None
_client_key: tuple | None = None
_started: Kluzo | None = None
_epoch = 0  # raised when what was saved is forgotten: a client from before saves nothing more
_dirty = True
_generation = 0
_settle_until = 0.0
_not_before = 0.0
_retry = 0.0
_wake: asyncio.Event | None = None
_lock: asyncio.Lock | None = None
# Filled from the library's thread, emptied on the event loop
_found: collections.deque = collections.deque(maxlen=1000)
_could_not_ask = 0
_fresh_login = 0
_dropped_before = 0
_told_at: datetime | None = None
_tell_problem = ""


class NotConnected(Exception):
    """There is no Kluzo to tell."""


def reset() -> None:
    """Forget everything held in memory (tests)."""
    global _client, _client_key, _started, _dirty, _generation, _settle_until, _not_before, _retry
    global _wake, _lock, _could_not_ask, _fresh_login, _dropped_before, _told_at, _tell_problem
    if _client is not None:
        _client.close()
    _client = _client_key = _started = _wake = _lock = _told_at = None
    _dirty = True
    _generation = 0
    _settle_until = _not_before = _retry = 0.0
    _could_not_ask = _fresh_login = _dropped_before = 0
    _tell_problem = ""
    _found.clear()


# --- The switch ---------------------------------------------------------------

def _held() -> dict:
    """What is saved for the address in use: credentials, or the secret of a waiting request."""
    kept = server_settings.saved("kluzo_credentials")
    url = server_settings.kluzo_url()
    return kept if url and isinstance(kept, dict) and kept.get("for") == url else {}


def _foreign(data: dict) -> str | None:
    """Why an enrolment answer is not about Nesto's own sign-in, or None."""
    provider = server_settings.sign_in()
    if str(data.get("issuer") or "").rstrip("/") != provider.issuer.rstrip("/"):
        return "Kluzo named another sign-in provider than the one Nesto uses. Nothing was saved."
    if data.get("client_id") != provider.client_id:
        return (
            "Kluzo named another client ID than the one people sign in to Nesto with. Nothing was saved. "
            "Kluzo has to take over Nesto's own client."
        )
    return None


def sign_in_changed() -> bool:
    held = _held()
    return "client_secret" in held and _foreign(held) is not None


def connected() -> bool:
    held = _held()
    return "client_secret" in held and _foreign(held) is None


def active() -> bool:
    """Whether Kluzo is asked anything: connected, and in shadow mode."""
    return server_settings.kluzo_mode() == "shadow" and connected()


async def administers(user_id: str, *, acting: bool) -> bool:
    """Whether Kluzo makes this person an administrator of Nesto as a whole. Only a clear yes is
    one: no answer is a no.

    It only adds: the owner of the first household are never asked about, so Kluzo can't lock them out.
    ``acting``: the person is doing something with it. Kluzo logs that; to know what to show it is only
    listed, which Kluzo logs nothing for. Waits on the network."""
    current = client() if user_id and active() else None
    if current is None:
        return False
    who = {"external_id": user_id}

    def ask() -> bool:
        listed = current.permissions(who)["permissions"]
        if not any(row.get("resource") in (INSTALLATION, "nesto:installation/*")
                   and ADMINISTER in row.get("permissions", []) for row in listed):
            return False
        return not acting or current.check(ADMINISTER, INSTALLATION, subject=who).allow is True

    try:
        return await asyncio.to_thread(ask)
    except KluzoError as exc:
        logger.info("Kluzo did not say who administers (%s)", exc.code)
        return False


def settling() -> bool:
    return time.monotonic() < _settle_until


def changed() -> None:
    """Something Kluzo is told about has changed. Call after the commit.

    Only sets flags and wakes the loop: never blocks, never raises.
    """
    global _dirty, _generation, _settle_until
    _generation += 1
    _dirty = True
    _settle_until = time.monotonic() + _SETTLE_SECONDS
    if _wake is not None:
        _wake.set()


# --- What Nesto says about itself ----------------------------------------------

def manifest() -> dict | None:
    """None while Nesto doesn't know its own https address: Kluzo is told where
    sign-in returns to, and a wrong or missing one must never be sent."""
    provider = server_settings.sign_in()
    base = server_settings.public_url()
    if not provider.ready or not base:
        return None
    return {
        "app": "nesto",
        "name": "Nesto",
        "redirect_uris": [f"{base}/callback"],
        "adopt_client_id": provider.client_id,
        "addresses": {"browser": base, "mcp": f"{base}/mcp"},
        "resource_types": RESOURCE_TYPES,
        "profiles": PROFILES,
    }


# --- The client ------------------------------------------------------------------

async def _save(values: dict[str, object], user_id: str | None = None) -> None:
    async with sessions() as db:
        await server_settings.save(db, values, user_id)


class _Store:
    """What the library keeps, sealed in Nesto's settings. Every key it gives is
    kept and given back (``secret_for`` among them). Called from a thread other
    than the event loop's, which does the writing."""

    def __init__(self, url: str, loop: asyncio.AbstractEventLoop):
        self.url = url
        self.loop = loop
        self.epoch = _epoch

    def load(self) -> dict | None:
        kept = server_settings.saved("kluzo_credentials")
        if not isinstance(kept, dict) or kept.get("for") != self.url:
            return None
        return {k: v for k, v in kept.items() if k != "for"}

    def save(self, data: dict) -> None:
        asyncio.run_coroutine_threadsafe(self._keep(dict(data)), self.loop).result(10)

    async def _keep(self, data: dict) -> None:
        if self.epoch != _epoch or self.url != server_settings.kluzo_url():
            raise ValueError("the connection has changed")
        problem = _foreign(data) if "client_secret" in data else None
        if problem:
            # Keep nothing of it. The request is used up, so it goes too.
            await _save({"kluzo_credentials": None, "kluzo_asking": None, "kluzo_problem": problem})
            logger.error("Kluzo's answer to the request was refused: %s", problem)
            raise ValueError("refused")
        values: dict[str, object] = {"kluzo_credentials": data | {"for": self.url}, "kluzo_problem": None}
        if "client_secret" in data:
            values |= {"kluzo_asking": None, "kluzo_enrolled_at": self.url}
        await _save(values)


def client() -> Kluzo | None:
    """The one client, built when first needed and again when an address or the
    sign-in changes. Only from the event loop. Building it calls nobody."""
    global _client, _client_key
    url = server_settings.kluzo_url()
    if not url:
        return None
    key = (url, server_settings.public_url(), server_settings.sign_in().client_id)
    if _client is None or _client_key != key:
        _retire()
        _client = Kluzo(
            url,
            store=_Store(url, asyncio.get_running_loop()),
            manifest=manifest(),
            mode=server_settings.kluzo_mode,
            on_mismatch=_on_mismatch,
            shadow_sync=shadow_sync,
            poll_seconds=poll_seconds,
            transport=transport,
        )
        _client_key = key
    return _client


def _retire() -> None:
    """Let go of the client. Closing waits for its threads, so not on the loop."""
    global _client, _client_key, _started
    old, _client, _client_key, _started = _client, None, None, None
    if old is None:
        return

    def close() -> None:
        global _dropped_before
        old.close()
        _dropped_before += old.shadow_dropped

    threading.Thread(target=close, daemon=True, name="kluzo-close").start()


def dropped() -> int:
    """Checks given up since Nesto started, because too many were waiting."""
    return _dropped_before + (_client.shadow_dropped if _client else 0)


# --- Asking, in shadow -----------------------------------------------------------

def ask(user_id: str, permission: str, resource: str, route: str, auth_time: int | None = None) -> None:
    """Ask Kluzo, later, about something Nesto has just allowed. Never waits,
    raises or changes anything."""
    try:
        if not active() or settling():
            return
        current = client()
        if current is None:
            return
        current.guard(
            permission, resource,
            legacy=lambda: True,
            subject={"external_id": user_id},
            auth_time=auth_time,
            context={"user_id": user_id, "route": route, "generation": _generation},
        )
    except Exception as exc:
        logger.warning("A check for Kluzo was left out: %s", type(exc).__name__)


def _on_mismatch(found: Mismatch) -> None:
    """Runs on the library's thread."""
    global _could_not_ask, _fresh_login
    context = found.context or {}
    if found.could_not_ask:
        _could_not_ask += 1
    elif found.reason == "fresh_login_required":
        # Kluzo only asks this once the grants allow: the two agree on who may
        _fresh_login += 1
    elif context.get("generation") == _generation and not settling():
        _found.append((
            str(context.get("user_id") or ""), found.permission, found.resource,
            str(context.get("route") or ""), found.reason, found.decision_id,
        ))


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def write_mismatches() -> None:
    """Put what was found into the log; the same difference counts on one line."""
    if not _found:
        return
    batch = []
    while _found:
        batch.append(_found.popleft())
    async with sessions() as db:
        for user_id, permission, resource, route, reason, decision_id in batch:
            row = (await db.execute(select(KluzoMismatch).where(
                KluzoMismatch.user_id == user_id, KluzoMismatch.permission == permission,
                KluzoMismatch.resource == resource, KluzoMismatch.route == route,
                KluzoMismatch.reason == reason,
            ))).scalar_one_or_none()
            now = _now()
            if row is None:
                db.add(KluzoMismatch(
                    id=str(uuid.uuid4()), user_id=user_id, permission=permission, resource=resource,
                    route=route, reason=reason, decision_id=decision_id, count=1, first_at=now, last_at=now,
                ))
                logger.info("Kluzo would not allow what Nesto did: user %s, %s on %s (%s)",
                            user_id, permission, resource, reason)
            else:
                row.count += 1
                row.last_at = now
                row.decision_id = decision_id
            await db.flush()
        old = select(KluzoMismatch.id).order_by(KluzoMismatch.last_at.desc()).offset(_MAX_MISMATCHES)
        await db.execute(delete(KluzoMismatch).where(KluzoMismatch.id.in_(old)))
        await db.commit()


async def clear_mismatches() -> None:
    global _could_not_ask, _fresh_login
    _found.clear()
    _could_not_ask = _fresh_login = 0
    async with sessions() as db:
        await db.execute(delete(KluzoMismatch))
        await db.commit()


# --- Telling Kluzo -----------------------------------------------------------------

async def _facts() -> tuple[list[tuple[str, str | None, list[str]]], str | None]:
    """Every household as (id, owner, members), and who looks after Nesto: the
    owner of the first household made (household_service.is_server_admin)."""
    async with sessions() as db:
        households = (await db.execute(
            select(Household.id).order_by(Household.created_at, Household.id)
        )).scalars().all()
        rows = (await db.execute(
            select(HouseholdMember.household_id, HouseholdMember.user_id, HouseholdMember.role)
            .order_by(HouseholdMember.household_id, HouseholdMember.user_id)
        )).all()
    members: dict[str, list[str]] = {}
    owners: dict[str, str] = {}
    for household_id, user_id, role in rows:
        members.setdefault(household_id, []).append(user_id)
        if role == "owner":
            owners[household_id] = user_id
    found = [(h, owners.get(h), members.get(h, [])) for h in households]
    return found, owners.get(households[0]) if households else None


def _put_group(current: Kluzo, name: str, display_name: str, subjects: list[str], unknown: set[str]) -> None:
    """Set a group's members. Someone the sign-in provider doesn't know is left
    out, so that one such person doesn't keep a whole group from Kluzo."""
    def put(chosen: list[str]) -> None:
        current.put_group(name, display_name=display_name, members=[{"external_id": s} for s in chosen])

    try:
        put(subjects)
    except KluzoError as exc:
        if exc.code != "unknown_principal":
            raise
        taken: list[str] = []
        put(taken)
        for subject in subjects:
            try:
                put([*taken, subject])
                taken.append(subject)
            except KluzoError as inner:
                if inner.code != "unknown_principal":
                    raise
                unknown.add(subject)


def _tell(current: Kluzo, households: list, administrator: str | None) -> int:
    """Blocking. Safe to repeat. Returns how many people Kluzo does not know."""
    unknown: set[str] = set()
    for household_id, owner, members in households:
        try:
            current.put_instance(HOUSEHOLD, household_id, owner={"external_id": owner} if owner else None)
        except KluzoError as exc:
            if exc.code != "unknown_principal" or not owner:
                raise
            unknown.add(owner)
            current.put_instance(HOUSEHOLD, household_id)
        name = f"nesto-household-{household_id}"
        _put_group(current, name, f"Nesto household {household_id}", members, unknown)
        for permission in MEMBER_PERMISSIONS:
            current.grant(f"group:{name}", permission, HOUSEHOLD_PREFIX + household_id)
    current.put_instance("installation", INSTALLATION_ID)
    _put_group(current, ADMINISTRATORS, "Nesto administrators",
               [administrator] if administrator else [], unknown)
    current.grant(f"group:{ADMINISTRATORS}", ADMINISTER, INSTALLATION)
    return len(unknown)


async def tell() -> int:
    """Make Kluzo match Nesto now. Raises NotConnected or KluzoError."""
    global _dirty, _settle_until, _told_at, _tell_problem
    current = client()
    if current is None or not active():
        raise NotConnected
    generation = _generation
    households, administrator = await _facts()
    try:
        unknown = await asyncio.to_thread(_tell, current, households, administrator)
    except KluzoError as exc:
        _tell_problem = exc.code
        raise
    _told_at, _tell_problem = datetime.now(timezone.utc), ""
    if generation == _generation:
        _dirty, _settle_until = False, 0.0
    return unknown


# --- The loop ------------------------------------------------------------------------

async def round() -> float:
    """One step: ask to enrol if told to, tell Kluzo what changed, keep what was
    found. Returns how long until the next."""
    global _lock
    if _lock is None:
        _lock = asyncio.Lock()
    async with _lock:
        return await _round()


async def _round() -> float:
    global _started, _not_before, _retry
    await write_mismatches()
    url = server_settings.kluzo_url()
    asking = bool(url) and server_settings.saved("kluzo_asking") == url and "client_secret" not in _held()
    # Nothing asked for and switched off: not a word to Kluzo
    if not asking and not active():
        return _IDLE_SECONDS
    current = client()
    if current is None:
        return _IDLE_SECONDS
    if current is not _started and (not asking or manifest() is not None):
        _started = current
        await asyncio.to_thread(current.start)
        changed()
    if asking and "client_secret" not in _held():
        if current.state in (State.REJECTED, State.REFUSED):
            said = current.rejection_reason if current.state is State.REJECTED else current.last_error
            word = "Kluzo rejected the request" if current.state is State.REJECTED else "Kluzo refused what Nesto sent"
            await _save({"kluzo_asking": None, "kluzo_problem": f"{word}: {said}" if said else f"{word}."})
        return _ASKING_SECONDS
    if not active() or not _dirty:
        return _IDLE_SECONDS
    left = _not_before - time.monotonic()
    if left > 0:
        return left
    try:
        await tell()
        _retry = 0.0
    except Exception as exc:
        _retry = min(max(_retry * 2, _RETRY_SECONDS[0]), _RETRY_SECONDS[1])
        _not_before = time.monotonic() + _retry
        logger.warning("Kluzo could not be told (%s); trying again in %.0fs",
                       exc.code if isinstance(exc, KluzoError) else type(exc).__name__, _retry)
        return _retry
    return _IDLE_SECONDS


async def run() -> None:
    """The background loop, started with the app."""
    global _wake
    _wake = asyncio.Event()
    wait = 0.0
    while True:
        try:
            try:
                await asyncio.wait_for(_wake.wait(), wait)
                _wake.clear()
                await asyncio.sleep(_DEBOUNCE_SECONDS)
            except asyncio.TimeoutError:
                pass
            wait = await round()
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("The round for Kluzo failed; it is tried again later")
            wait = _IDLE_SECONDS


async def stop() -> None:
    try:
        await write_mismatches()
    except Exception:
        logger.exception("Kluzo differences could not be saved")
    if _client is not None:
        await asyncio.to_thread(_client.close)


# --- What the Settings page does -----------------------------------------------------

async def _forget(*also: str) -> None:
    global _epoch
    _epoch += 1
    _retire()
    await _save(dict.fromkeys(also))


async def connect(url: str, again: bool, user_id: str) -> None:
    """Ask the Kluzo at this address to enrol Nesto. ``url`` is checked by the caller."""
    global _tell_problem, _told_at
    moved = url != server_settings.kluzo_url()
    if not moved and connected() and not again:
        return
    drop = ["kluzo_asking", "kluzo_problem"]
    # A request still waiting at this address keeps its secret, and so its fingerprint
    if moved or again or "client_secret" in _held():
        drop.append("kluzo_credentials")
    await _forget(*drop)
    if moved:
        await clear_mismatches()
        _told_at, _tell_problem = None, ""
    await _save({"kluzo_url": url, "kluzo_asking": url}, user_id)
    changed()
    await round()


async def disconnect() -> None:
    """Forget the address and the credentials. What Kluzo holds stays there."""
    global _told_at, _tell_problem
    await _forget(*_CONNECTION, "kluzo_url", "kluzo_mode")
    await clear_mismatches()
    _told_at, _tell_problem = None, ""


async def set_mode(mode: str, user_id: str) -> None:
    await _save({"kluzo_mode": mode}, user_id)
    if mode == "shadow":
        changed()


async def tell_again() -> int:
    current = client()
    if current is None or not active():
        raise NotConnected
    # Sends the manifest again too, which is how an approval of a wider one is noticed
    await asyncio.to_thread(current.start)
    return await tell()


def _state() -> tuple[str, str, str | None, list[str]]:
    """(state, problem, fingerprint, what waits for approval). Calls nobody."""
    url = server_settings.kluzo_url()
    problem = str(server_settings.saved("kluzo_problem") or "")
    current = client() if url else None
    if connected():
        if current is not None and current.state is State.MANIFEST_PENDING:
            return "manifest_pending", "", None, current.widened
        if current is not None and current.state in (State.APP_DISABLED, State.INVALID_CLIENT):
            return current.state.value, "", None, []
        return "connected", "", None, []
    if sign_in_changed():
        return "sign_in_changed", "", None, []
    if problem:
        return "rejected", problem, None, []
    if url and server_settings.saved("kluzo_asking") == url:
        if current is not None and current.state is State.REQUESTED:
            return "requested", "", current.fingerprint, []
        return "asking", (current.last_error or "") if current else "", None, []
    return "not_connected", "", None, []


async def view(viewer: str) -> dict:
    """What the Settings page shows to this person. No secret is in it.

    Differences are listed line by line for the viewer's own household and for
    Nesto as a whole. Of other households there is only a number per permission
    and route: no person, no household and nothing to tell one from another.
    """
    await write_mismatches()
    state, problem, fingerprint, widened = _state()
    async with sessions() as db:
        household = (await db.execute(
            select(HouseholdMember.household_id).where(HouseholdMember.user_id == viewer)
        )).scalar_one_or_none()
        mine = KluzoMismatch.resource == INSTALLATION
        if household is not None:
            mine = or_(mine, KluzoMismatch.resource == HOUSEHOLD_PREFIX + household)
        total = (await db.execute(select(func.count()).select_from(KluzoMismatch))).scalar_one()
        own_total = (await db.execute(select(func.count()).select_from(KluzoMismatch).where(mine))).scalar_one()
        rows = (await db.execute(
            select(KluzoMismatch).where(mine)
            .order_by(KluzoMismatch.last_at.desc(), KluzoMismatch.id).limit(10)
        )).scalars().all()
        others = (await db.execute(
            select(KluzoMismatch.permission, KluzoMismatch.route, func.count())
            .where(~mine)
            .group_by(KluzoMismatch.permission, KluzoMismatch.route)
            .order_by(KluzoMismatch.permission, KluzoMismatch.route)
        )).all()
    return {
        "url": server_settings.kluzo_url(),
        "mode": server_settings.kluzo_mode(),
        "state": state,
        "problem": problem[:500],
        "fingerprint": fingerprint,
        "widened": widened,
        # Kluzo is told Nesto's https address, so it has to be known
        "can_connect": manifest() is not None,
        "enrolled_before": bool(server_settings.saved("kluzo_enrolled_at")),
        "told_at": _told_at,
        "tell_problem": _tell_problem,
        "could_not_ask": _could_not_ask,
        "fresh_login": _fresh_login,
        "dropped": dropped(),
        "mismatches": {
            "total": total,
            "own_total": own_total,
            "items": [
                {
                    "user_id": r.user_id, "permission": r.permission, "resource": r.resource,
                    "route": r.route, "reason": r.reason, "count": r.count,
                    "last_at": r.last_at.replace(tzinfo=timezone.utc),
                }
                for r in rows
            ],
            "others": [{"permission": p, "route": route, "count": n} for p, route, n in others],
        },
    }
