import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.database import get_db
from app.models.push_subscription import PushSubscription
from app.services.net_guard import is_push_endpoint_allowed

router = APIRouter(prefix="/api/auth/me/push-subscription", tags=["push"])


MAX_SUBSCRIPTIONS_PER_USER = 20


class PushSubscriptionCreate(BaseModel):
    endpoint: str = Field(max_length=2000)
    p256dh: str = Field(min_length=1, max_length=200)
    auth: str = Field(min_length=1, max_length=100)

    @field_validator('endpoint')
    @classmethod
    def endpoint_must_be_a_push_service(cls, v: str) -> str:
        # The server POSTs to this URL: only real browser push services
        if not is_push_endpoint_allowed(v):
            raise ValueError('endpoint must be a browser push service URL')
        return v


@router.post("", status_code=204)
async def save_push_subscription(
    body: PushSubscriptionCreate,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Upsert a push subscription for the current user."""
    result = await db.execute(
        select(PushSubscription).where(
            PushSubscription.user_id == user_id,
            PushSubscription.endpoint == body.endpoint,
        )
    )
    existing = result.scalar_one_or_none()
    if existing:
        existing.p256dh = body.p256dh
        existing.auth = body.auth
    else:
        new_id = str(uuid.uuid4())
        db.add(PushSubscription(
            id=new_id,
            user_id=user_id,
            endpoint=body.endpoint,
            p256dh=body.p256dh,
            auth=body.auth,
        ))
        # Keep the newest few: old browsers and reinstalled apps leave dead ones behind
        stale = await db.execute(
            select(PushSubscription)
            .where(PushSubscription.user_id == user_id, PushSubscription.id != new_id)
            .order_by(PushSubscription.created_at.desc(), PushSubscription.id)
            .offset(MAX_SUBSCRIPTIONS_PER_USER - 1)
        )
        for old in stale.scalars().all():
            await db.delete(old)
    await db.commit()


@router.delete("", status_code=204)
async def delete_push_subscription(
    endpoint: Annotated[str, Query(description="Push subscription endpoint URL to remove")],
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete a push subscription by endpoint (passed as ?endpoint=... query parameter)."""
    await db.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == user_id,
            PushSubscription.endpoint == endpoint,
        )
    )
    await db.commit()
