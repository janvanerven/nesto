from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.database import get_db
from app.schemas.household import HouseholdCreate, HouseholdUpdate, HouseholdResponse, InviteResponse, JoinRequest, MemberResponse, TransferRequest
from app.services import kluzo, live, search_service
from app.services.household_service import (
    get_household,
    create_household, create_invite, join_household, leave_household, list_household_members,
    list_invites, list_user_households, remove_member, revoke_invite, transfer_ownership, update_household,
)

router = APIRouter(prefix="/api/households", tags=["households"])


def _invite_response(inv) -> InviteResponse:
    return InviteResponse(
        code=inv.id, expires_at=inv.expires_at, created_at=inv.created_at, created_by=inv.created_by
    )


@router.get("", response_model=list[HouseholdResponse])
async def list_households(
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    return await list_user_households(db, user_id)


@router.post("", response_model=HouseholdResponse, status_code=201)
async def create(
    body: HouseholdCreate,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    household = await create_household(db, name=body.name, user_id=user_id, timezone=body.timezone)
    kluzo.changed()
    return household


@router.patch("/{household_id}", response_model=HouseholdResponse)
async def update(
    household_id: str,
    body: HouseholdUpdate,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    return await update_household(
        db, household_id, user_id, name=body.name, timezone=body.timezone, currency=body.currency,
    )


@router.post("/{household_id}/invite", response_model=InviteResponse)
async def invite(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    inv = await create_invite(db, household_id, user_id)
    return _invite_response(inv)


@router.get("/{household_id}/invites", response_model=list[InviteResponse])
async def invites(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    return [_invite_response(inv) for inv in await list_invites(db, household_id, user_id)]


@router.delete("/{household_id}/invites/{code}", status_code=204)
async def revoke(
    household_id: str,
    code: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await revoke_invite(db, household_id, user_id, code)


@router.post("/{household_id}/leave", status_code=204)
async def leave(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await leave_household(db, household_id, user_id)
    kluzo.changed()


@router.post("/{household_id}/owner", status_code=204)
async def transfer(
    household_id: str,
    body: TransferRequest,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await transfer_ownership(db, household_id, user_id, body.user_id)
    kluzo.changed()


@router.delete("/{household_id}/members/{member_id}", status_code=204)
async def remove(
    household_id: str,
    member_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await remove_member(db, household_id, user_id, member_id)
    kluzo.changed()


@router.post("/join", response_model=HouseholdResponse)
async def join(
    body: JoinRequest,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    household = await join_household(db, code=body.code, user_id=user_id)
    kluzo.changed()
    return household


class SearchHit(BaseModel):
    kind: str
    id: str
    title: str
    subtitle: str
    url: str


@router.get("/{household_id}/search", response_model=list[SearchHit])
async def search_household(
    household_id: str,
    q: str = Query(min_length=2, max_length=100),
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await search_service.search(db, household_id, q)


@router.get("/{household_id}/stream")
async def live_stream(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Server-sent events naming what changed in the household (see services/live.py)."""
    await get_household(db, household_id, user_id)
    # The stream stays open for minutes: give the database connection back first
    await db.close()
    if live.subscriber_count(household_id) >= live.MAX_SUBSCRIBERS_PER_HOUSEHOLD:
        raise HTTPException(status_code=429, detail="Too many open connections for this household")
    return StreamingResponse(
        live.stream(household_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/{household_id}/members", response_model=list[MemberResponse])
async def members(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    return await list_household_members(db, household_id, user_id)
