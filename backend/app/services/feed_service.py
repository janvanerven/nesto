import secrets
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from icalendar import Calendar, Event as ICalEvent
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contact import Person
from app.models.event import Event
from app.models.household import HouseholdMember
from app.services.recurrence import RULES, rrule_for




def _dtstamp(row) -> datetime:
    """Last-modified time as UTC (DB timestamps are naive UTC)."""
    stamp = getattr(row, "updated_at", None) or getattr(row, "created_at", None)
    if not isinstance(stamp, datetime):
        return datetime.now(timezone.utc)
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _event_to_vevent(event: Event) -> ICalEvent:
    vevent = ICalEvent()
    vevent.add("uid", f"{event.id}@nesto")
    # Required by RFC 5545; strict clients reject VEVENTs without it
    vevent.add("dtstamp", _dtstamp(event))
    vevent.add("summary", event.title)
    if event.description:
        vevent.add("description", event.description)

    if event.all_day:
        vevent.add("dtstart", event.start_time.date())
        # For all-day events, DTEND is exclusive (day after)
        end_date = event.end_time.date()
        vevent.add("dtend", end_date + timedelta(days=1))
    else:
        vevent.add("dtstart", event.start_time)
        vevent.add("dtend", event.end_time)

    if event.recurrence_rule and event.recurrence_rule in RULES:
        until = event.recurrence_end
        if isinstance(until, datetime):
            until = until.date()
        vevent.add("rrule", rrule_for(
            event.start_time.date(), event.recurrence_rule, event.recurrence_interval,
            until=until, all_day=bool(event.all_day),
        ))
        # Single occurrences that were removed from the series
        for day in sorted(event.excluded() if hasattr(event, "excluded") else ()):
            vevent.add("exdate", day if event.all_day else datetime.combine(day, event.start_time.time()))
    if getattr(event, "location", None):
        vevent.add("location", event.location)

    return vevent


def _birthday_to_vevent(birthday: Person) -> ICalEvent:
    vevent = ICalEvent()
    vevent.add("uid", f"birthday-{birthday.id}@nesto")
    vevent.add("dtstamp", _dtstamp(birthday))

    # Summary: include birth year if known (static, doesn't go stale in cached feeds)
    # Don't embed "turns N" — it bakes a specific age into the RRULE'd event summary
    # that becomes wrong in subsequent years when the calendar app caches the feed.
    if getattr(birthday, "deceased_on", None):
        years = f" ({birthday.birth_year}–{birthday.deceased_on.year})" if birthday.birth_year else ""
        vevent.add("summary", f"In memory of {birthday.name}{years}: birthday")
    elif birthday.birth_year:
        vevent.add("summary", f"\U0001f382 {birthday.name}'s Birthday (born {birthday.birth_year})")
    else:
        vevent.add("summary", f"\U0001f382 {birthday.name}'s Birthday")

    # Use 2000 as reference year when birth_year is unknown.
    # MUST be a leap year so Feb 29 birthdays don't raise ValueError.
    # (1900 is NOT a leap year — date(1900, 2, 29) crashes.)
    ref_year = birthday.birth_year or 2000
    start = date(ref_year, birthday.birth_month, birthday.birth_day)
    vevent.add("dtstart", start)
    # DTEND is required by RFC 5545; exclusive, so day after for all-day events
    vevent.add("dtend", start + timedelta(days=1))
    # 29 Feb birthdays fall on 28 Feb in non-leap years instead of vanishing
    vevent.add("rrule", rrule_for(start, "yearly", 1))

    return vevent


def _passing_to_vevent(person: Person) -> ICalEvent:
    """Yearly day of remembrance on the date a person passed away."""
    vevent = ICalEvent()
    vevent.add("uid", f"passing-{person.id}@nesto")
    vevent.add("dtstamp", _dtstamp(person))
    vevent.add("summary", f"In memory of {person.name} (passed away {person.deceased_on.year})")
    vevent.add("dtstart", person.deceased_on)
    vevent.add("dtend", person.deceased_on + timedelta(days=1))
    vevent.add("rrule", rrule_for(person.deceased_on, "yearly", 1))
    return vevent


async def generate_feed(db: AsyncSession, user_id: str, household_id: str) -> str:
    result = await db.execute(
        select(Event).where(
            Event.household_id == household_id,
            (Event.assigned_to == user_id) | (Event.assigned_to.is_(None)),
        )
    )
    events = result.scalars().all()

    from app.services.birthday_service import get_birthdays_for_feed
    birthdays = await get_birthdays_for_feed(db, household_id)

    cal = Calendar()
    cal.add("prodid", "-//Nesto//Calendar//EN")
    cal.add("version", "2.0")
    cal.add("x-wr-calname", "Nesto")

    for event in events:
        cal.add_component(_event_to_vevent(event))

    for birthday in birthdays:
        cal.add_component(_birthday_to_vevent(birthday))
        if birthday.deceased_on:
            cal.add_component(_passing_to_vevent(birthday))

    return cal.to_ical().decode()


async def get_or_create_feed_token(db: AsyncSession, user_id: str, household_id: str) -> str:
    result = await db.execute(
        select(HouseholdMember).where(
            HouseholdMember.user_id == user_id,
            HouseholdMember.household_id == household_id,
        )
    )
    member = result.scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=404, detail="Household membership not found")

    if not member.feed_token:
        member.feed_token = secrets.token_urlsafe(48)
        await db.commit()
        await db.refresh(member)

    return member.feed_token


async def regenerate_feed_token(db: AsyncSession, user_id: str, household_id: str) -> str:
    result = await db.execute(
        select(HouseholdMember).where(
            HouseholdMember.user_id == user_id,
            HouseholdMember.household_id == household_id,
        )
    )
    member = result.scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=404, detail="Household membership not found")

    member.feed_token = secrets.token_urlsafe(48)
    await db.commit()
    await db.refresh(member)
    return member.feed_token


async def resolve_feed_token(db: AsyncSession, token: str) -> tuple[str, str] | None:
    """Returns (user_id, household_id) for the given feed token, or None."""
    result = await db.execute(
        select(HouseholdMember).where(HouseholdMember.feed_token == token)
    )
    member = result.scalar_one_or_none()
    if not member:
        return None
    return member.user_id, member.household_id
