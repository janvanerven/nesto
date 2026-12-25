"""What a changing call takes beside its own arguments, and what it answers.

``dry_run`` changes nothing and answers with a preview. ``request_id`` makes a
change happen once: the same id from the same caller is never carried out
twice, also after a restart. ``expect`` holds, for each thing, the ``state`` a
preview gave; a thing whose state is another by now is left alone and named
under ``skipped``.

A call with ``request_id`` or ``expect`` is answered by item: ``done``,
``failed`` and ``skipped``. Without them a route answers as it always did.
The routes that take them are the ones on ``token_auth.TOKEN_WRITE_ROUTES``;
what each would change is looked up in services/previews.py.
See docs/celeste-contract.md.
"""
import hashlib
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import errors, token_auth
from app.models.handled_request import HandledRequest

logger = logging.getLogger(__name__)

NAMES = ("dry_run", "request_id", "expect")
KEEP_HOURS = 48
MAX_EXPECTED = 500
_MAX_STATE_CHARS = 200
_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"

# Not kept for a request_id: nothing was changed, and the same id may be sent again.
_FORGOTTEN = frozenset({"busy", "upstream"})


@dataclass(frozen=True)
class Asked:
    dry_run: bool = False
    request_id: str | None = None
    expect: dict[str, str] | None = None
    # The call's own arguments: what is left of the body without the three
    own: Any = None

    @property
    def by_item(self) -> bool:
        """Whether the answer says how each thing ended, or is the one the route always gave."""
        return self.dry_run or self.request_id is not None or self.expect is not None


async def take(request: Request) -> Asked:
    """The three, read from the body of a changing request. As a dependency."""
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return Asked(own=body)
    dry_run, request_id, expect = (body.get(name) for name in NAMES)
    if dry_run is not None and not isinstance(dry_run, bool):
        raise HTTPException(422, "dry_run is true or false.")
    if request_id is not None and not (isinstance(request_id, str) and re.fullmatch(_UUID, request_id)):
        raise HTTPException(422, "request_id is a UUID, such as 3f2b8c1e-5d47-4a90-b6e2-9c1d7f08a3b5.")
    if expect is not None and not (
            isinstance(expect, dict) and len(expect) <= MAX_EXPECTED
            and all(isinstance(state, str) and len(state) <= _MAX_STATE_CHARS for state in expect.values())):
        raise HTTPException(422, "expect is an object of id to state, as a dry run gave them.")
    own = {key: value for key, value in body.items() if key not in NAMES}
    return Asked(bool(dry_run), request_id.lower() if request_id else None, expect, own)


def state_of(*parts: Any) -> str:
    """A state: says nothing by itself, and is another as soon as one of ``parts`` is."""
    text = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


@dataclass
class Seen:
    """What a call would change, as it is now. Looking changes nothing."""
    # Each: id, lines (in the app's own words), state, alike, and the thing itself
    items: list[dict] = field(default_factory=list)
    # What can't be changed: {id, reason}. ``gone``: it, or what it belongs to, is no longer there
    failed: list[dict] = field(default_factory=list)
    # What needs no change: {id, reason}. ``exists``: a new thing whose id is there already
    skipped: list[dict] = field(default_factory=list)
    # Whether the person can undo it in the app
    undoable: bool = True


def gone(thing_id: str) -> Seen:
    return Seen(failed=[{"id": thing_id, "reason": "gone"}])


def new_id_of(asked: Asked, given: str | None) -> str:
    """The id of a new thing, which is the caller's: made with the card, and the key in ``expect``."""
    if not given:
        raise HTTPException(422, "With dry_run, request_id or expect, send the id of the new thing: a UUID you make.")
    return given


def _caller(request: Request, user_id: str) -> str:
    return f"token:{user_id}" if token_auth.via_token(request) else f"session:{user_id}"


def _fingerprint(tool: str, where: dict, asked: Asked) -> str:
    said = json.dumps([tool, where, asked.own, asked.expect], ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(said.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _first_answer(db: AsyncSession, caller: str, request_id: str, tool: str, print_: str) -> JSONResponse | None:
    """The answer this caller's ``request_id`` got before, or None when it is new."""
    row = await db.get(HandledRequest, (caller, request_id), populate_existing=True)
    if row is None:
        return None
    if row.created_at <= _now() - timedelta(hours=KEEP_HOURS):
        await db.delete(row)  # gone stale: this is a new request. Committed with what follows.
        await db.flush()
        return None
    if row.tool != tool or row.fingerprint != print_:
        raise HTTPException(409, "This request_id was used for another request. Nothing was changed.")
    return JSONResponse({**json.loads(row.answer), "replayed": True}, status_code=row.status)


def _kept(caller: str, request_id: str, tool: str, print_: str, status: int, answer: dict) -> HandledRequest:
    return HandledRequest(caller=caller, request_id=request_id, tool=tool, fingerprint=print_, status=status,
                          answer=json.dumps(answer), created_at=_now())


async def forget_old(db: AsyncSession) -> None:
    await db.execute(delete(HandledRequest).where(HandledRequest.created_at <= _now() - timedelta(hours=KEEP_HOURS)))
    await db.commit()


async def carry_out(
    db: AsyncSession,
    request: Request,
    user_id: str,
    asked: Asked,
    tool: str,
    where: dict,
    see: Callable[[], Awaitable[Seen]],
    run: Callable[[list[str]], Awaitable[Any]],
) -> JSONResponse:
    """Answers a call that came with one of the three.

    ``see`` looks up what would be changed and changes nothing. ``run`` makes
    the change for the ids it is given, through the service that always made
    it, which commits. The ``request_id`` is written in that same transaction:
    there is no request that was carried out and not kept, and none that was
    kept and not carried out.
    """
    if asked.dry_run:
        seen = await see()
        return JSONResponse({"dry_run": True, "items": seen.items, "targets": [], "undoable": seen.undoable,
                             "failed": seen.failed, "skipped": seen.skipped})

    caller, print_ = _caller(request, user_id), _fingerprint(tool, where, asked)
    if asked.request_id:
        first = await _first_answer(db, caller, asked.request_id, tool, print_)
        if first is not None:
            return first
    try:
        seen = await see()
        expect = asked.expect or {}
        todo = [item["id"] for item in seen.items if expect.get(item["id"], item["state"]) == item["state"]]
        skipped = [*seen.skipped,
                   *({"id": item["id"], "reason": "changed"} for item in seen.items if item["id"] not in todo),
                   *(lost for lost in seen.failed if lost["id"] in expect)]
        failed = [lost for lost in seen.failed if lost["id"] not in expect]
        answer = {"done": todo, "failed": failed, "skipped": skipped}
        if asked.request_id:
            db.add(_kept(caller, asked.request_id, tool, print_, 200, answer))
        if todo:
            await run(todo)
        # The service commits with its change. Where there was nothing to change, this keeps the answer.
        await db.commit()
    except IntegrityError:
        # The same request_id at the same moment: the other one was first, and this one changed nothing.
        await db.rollback()
        first = await _first_answer(db, caller, asked.request_id, tool, print_) if asked.request_id else None
        if first is not None:
            return first
        raise HTTPException(409, "That id is already in use") from None
    except HTTPException as refused:
        await db.rollback()
        said = errors.body(refused.detail, refused.status_code, request.method)
        if asked.request_id and said.get("code") not in _FORGOTTEN:
            # An error is an answer too, and comes again for the same request_id.
            db.add(_kept(caller, asked.request_id, tool, print_, refused.status_code, said))
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
        raise
    if token_auth.via_token(request):
        # Who asked for the person, when the token says so. Ids only: never what was added.
        logger.info("A token changed %s for %s (asked by %s): %d done", tool, user_id,
                    getattr(request.state, "token_actor", None) or "the person's own token", len(todo))
    return JSONResponse(answer)
