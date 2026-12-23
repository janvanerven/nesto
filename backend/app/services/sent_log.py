"""Persistent "already sent" log (reminders_sent table).

Used for reminders and digests so a restart cannot send the same thing twice.
"""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.reminder_sent import ReminderSent


async def already_sent(db: AsyncSession, entity_type: str, entity_id: str,
                       occurrence_date: date, channel: str = "email") -> bool:
    result = await db.execute(
        select(ReminderSent.id).where(
            ReminderSent.entity_type == entity_type,
            ReminderSent.entity_id == entity_id,
            ReminderSent.occurrence_date == occurrence_date,
            ReminderSent.channel == channel,
        )
    )
    return result.first() is not None


async def record_sent(db: AsyncSession, entity_type: str, entity_id: str,
                      occurrence_date: date, channel: str = "email") -> bool:
    """Stamp as sent. Returns False if someone else already stamped it."""
    db.add(ReminderSent(
        id=str(uuid.uuid4()),
        entity_type=entity_type,
        entity_id=entity_id,
        occurrence_date=occurrence_date,
        channel=channel,
    ))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return False
    return True
