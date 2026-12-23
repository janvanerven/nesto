"""In-app inbox: everything Nesto told you, whether or not a push reached you."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.database import get_db
from app.models.notification import Notification
from app.schemas.common import UtcDatetime

router = APIRouter(prefix="/api/auth/me/notifications", tags=["inbox"])


class NotificationResponse(BaseModel):
    id: str
    title: str
    body: str
    url: str
    created_at: UtcDatetime
    read_at: UtcDatetime | None

    model_config = {"from_attributes": True}


class InboxResponse(BaseModel):
    unread: int
    items: list[NotificationResponse]


class MarkRead(BaseModel):
    # Omit to mark everything read
    ids: list[str] | None = Field(default=None, max_length=200)


@router.get("", response_model=InboxResponse)
async def list_notifications(
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.execute(
        select(Notification).where(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc(), Notification.id).limit(50)
    )).scalars().all()
    unread = (await db.execute(
        select(func.count()).select_from(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
    )).scalar_one()
    return InboxResponse(unread=unread, items=rows)


@router.post("/read", status_code=204)
async def mark_read(
    body: MarkRead,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    stmt = update(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None))
    if body.ids is not None:
        stmt = stmt.where(Notification.id.in_(body.ids))
    await db.execute(stmt.values(read_at=datetime.now(timezone.utc).replace(tzinfo=None)))
    await db.commit()
