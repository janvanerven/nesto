import json
import uuid
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import Event
from app.models.household import HouseholdMember
from app.services.comment_service import comment_count_subquery
from app.schemas.event import EventCreate, EventResponse, EventUpdate


async def _verify_household_member(db: AsyncSession, household_id: str, user_id: str) -> None:
    result = await db.execute(
        select(HouseholdMember).where(
            HouseholdMember.household_id == household_id,
            HouseholdMember.user_id == user_id,
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Assigned user is not a member of this household")

_UPDATABLE_FIELDS = {
    "title", "description", "start_time", "end_time", "all_day",
    "assigned_to", "recurrence_rule", "recurrence_interval", "recurrence_end", "location",
}
# An explicit null for these is ignored rather than written (they are NOT NULL)
_NOT_NULLABLE = {"title", "start_time", "end_time", "all_day", "recurrence_interval"}


async def list_events(
    db: AsyncSession,
    household_id: str,
    start: "date | None" = None,
    end: "date | None" = None,
) -> list[EventResponse]:
    from datetime import datetime, time
    query = select(
        Event, comment_count_subquery("event", Event.id).label("comment_count")
    ).where(Event.household_id == household_id)
    if start and end:
        range_start = datetime.combine(start, time.min)
        range_end = datetime.combine(end, time.max)
        # Include events that overlap the range OR have recurrence (need client expansion)
        query = query.where(
            (Event.recurrence_rule.isnot(None)) | (
                (Event.end_time >= range_start) & (Event.start_time <= range_end)
            )
        )
    query = query.order_by(Event.start_time.asc())
    result = await db.execute(query)
    rows = result.all()
    return [
        EventResponse.model_validate(event).model_copy(update={"comment_count": count})
        for event, count in rows
    ]


async def create_event(db: AsyncSession, household_id: str, user_id: str, data: EventCreate) -> Event:
    if data.assigned_to:
        await _verify_household_member(db, household_id, data.assigned_to)

    fields = data.model_dump()
    client_id = fields.pop("id", None)
    if client_id:
        # Same create sent twice (offline replay, retry): hand back the first one
        existing = await db.get(Event, client_id)
        if existing is not None:
            if existing.household_id != household_id:
                raise HTTPException(status_code=409, detail="That id is already in use")
            return existing

    event = Event(
        id=client_id or str(uuid.uuid4()),
        household_id=household_id,
        created_by=user_id,
        **fields,
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    return event


async def update_event(db: AsyncSession, event_id: str, household_id: str, data: EventUpdate) -> Event:
    result = await db.execute(
        select(Event).where(Event.id == event_id, Event.household_id == household_id)
    )
    event = result.scalar_one_or_none()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    updates = {
        k: v for k, v in data.model_dump(exclude_unset=True).items()
        if not (v is None and k in _NOT_NULLABLE)
    }

    if updates.get("assigned_to") is not None:
        await _verify_household_member(db, household_id, updates["assigned_to"])

    for key, value in updates.items():
        if key in _UPDATABLE_FIELDS:
            setattr(event, key, value)

    await db.commit()
    await db.refresh(event)
    return event


async def delete_event(db: AsyncSession, event_id: str, household_id: str) -> None:
    result = await db.execute(
        select(Event).where(Event.id == event_id, Event.household_id == household_id)
    )
    event = result.scalar_one_or_none()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    await db.delete(event)
    await db.commit()


async def exclude_occurrence(db: AsyncSession, event_id: str, household_id: str, day: date) -> Event:
    """Remove one occurrence of a recurring event; the rest of the series stays."""
    result = await db.execute(
        select(Event).where(Event.id == event_id, Event.household_id == household_id)
    )
    event = result.scalar_one_or_none()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    if not event.recurrence_rule:
        raise HTTPException(status_code=409, detail="This event does not repeat")
    excluded = event.excluded()
    excluded.add(day)
    # Bounded: a series cannot collect exclusions for ever
    event.excluded_dates = json.dumps(sorted(d.isoformat() for d in excluded)[-500:])
    await db.commit()
    await db.refresh(event)
    return event
