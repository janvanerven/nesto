import logging
from datetime import date, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import Event
from app.models.household import Household, HouseholdMember
from app.models.reminder_sent import ReminderSent
from app.models.task import Task
from app.models.user import User
from app.services import avizo, mailer
from app.services.push_service import send_push_to_user
from app.services.recurrence import expand_event_occurrences
from app.services.sent_log import already_sent as _already_sent
from app.services.sent_log import record_sent as _record_sent
from app.services.timeutil import local_now

logger = logging.getLogger(__name__)

# Task reminders go out once the household's morning has started.
TASK_REMINDER_HOUR = 7
# Event reminders go out roughly an hour ahead; the scheduler ticks every 15 min.
EVENT_LEAD_MIN = timedelta(minutes=45)
EVENT_LEAD_MAX = timedelta(minutes=75)


async def _households(db: AsyncSession) -> list[Household]:
    return list((await db.execute(select(Household))).scalars().all())


async def _get_user(db: AsyncSession, user_id: str) -> User | None:
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def _notify(db: AsyncSession, user: User, *, subject: str, body: str,
                  push_title: str, push_body: str, url: str, what: str,
                  kind: str = "nesto.other", about: list[dict] | None = None) -> int:
    """Email + push one user. Returns 1 if an email went out."""
    emailed = 0
    if mailer.is_configured():
        try:
            await mailer.send_email(
                to=user.email,
                subject=subject,
                text=f"Hi {user.first_name or user.display_name},\n\n{body}\n\n— Nesto",
            )
            emailed = 1
            logger.info("Reminder email sent: %s user=%s", what, user.id)
        except Exception:
            logger.exception("Failed to send reminder email: %s user=%s", what, user.id)
    try:
        await send_push_to_user(
            db, user.id, title=push_title, body=push_body, url=url, priority="high", kind=kind, about=about)
        await db.commit()
    except Exception:
        logger.exception("Failed to send reminder push: %s user=%s", what, user.id)
    return emailed


async def run_task_reminders(db: AsyncSession, now: datetime | None = None) -> int:
    """Morning-of reminders for tasks due today, in each household's own time zone."""
    sent = 0
    for household in await _households(db):
        local = local_now(household.timezone, now)
        if local.hour < TASK_REMINDER_HOUR:
            continue
        today = local.date()

        result = await db.execute(
            select(Task).where(
                Task.household_id == household.id,
                Task.due_date == today,
                Task.status != "done",
            )
        )
        for task in result.scalars().all():
            if await _already_sent(db, "task", task.id, today):
                continue
            # Stamp before sending: a missed reminder beats a duplicate one
            if not await _record_sent(db, "task", task.id, today):
                continue

            user = await _get_user(db, task.assigned_to or task.created_by)
            if not user or not user.reminders_tasks:
                continue

            sent += await _notify(
                db, user,
                subject=f"Reminder: {task.title}",
                body=f"This is a reminder that '{task.title}' is due today.",
                push_title=f"Due today: {task.title}",
                push_body=f"Your reminder '{task.title}' is due today.",
                url="/tasks",
                what=f"task={task.id}",
                kind="reminder.due",
                about=avizo.about("reminder", task.id),
            )
    return sent


async def run_event_reminders(db: AsyncSession, now: datetime | None = None) -> int:
    """About-an-hour-before reminders, including every occurrence of recurring events.

    Event times are wall-clock times in the household's zone, so the window is
    computed there too.
    """
    sent = 0
    for household in await _households(db):
        local = local_now(household.timezone, now)
        window_start = local + EVENT_LEAD_MIN
        window_end = local + EVENT_LEAD_MAX

        result = await db.execute(
            select(Event).where(
                Event.household_id == household.id,
                Event.all_day.is_(False),
                Event.recurrence_rule.isnot(None)
                | ((Event.start_time >= window_start) & (Event.start_time <= window_end)),
            )
        )
        events = list(result.scalars().all())
        if not events:
            continue

        users: list[User] | None = None
        for event, occ_start, _occ_end in expand_event_occurrences(events, window_start, window_end):
            # expand returns anything overlapping the window; we want starts only
            if not (window_start <= occ_start <= window_end):
                continue
            occurrence_date = occ_start.date()
            if await _already_sent(db, "event", event.id, occurrence_date):
                continue
            if not await _record_sent(db, "event", event.id, occurrence_date):
                continue

            if users is None:
                members = await db.execute(
                    select(User)
                    .join(HouseholdMember, HouseholdMember.user_id == User.id)
                    .where(
                        HouseholdMember.household_id == household.id,
                        User.reminders_events.is_(True),
                    )
                )
                users = list(members.scalars().all())

            start_local = occ_start.strftime("%H:%M")
            for user in users:
                sent += await _notify(
                    db, user,
                    subject=f"Starting soon: {event.title}",
                    body=f"'{event.title}' starts at {start_local} today.",
                    push_title=f"Starting soon: {event.title}",
                    push_body=f"'{event.title}' starts at {start_local} today.",
                    url="/calendar",
                    what=f"event={event.id}",
                    kind="event.soon",
                    about=avizo.about("event", event.id),
                )
    return sent


async def run_reminders(db: AsyncSession, now: datetime | None = None) -> int:
    """Run all reminder types. Called by the scheduler every 15 minutes."""
    task_count = await run_task_reminders(db, now)
    event_count = await run_event_reminders(db, now)
    return task_count + event_count


async def cleanup_old_reminders(db: AsyncSession, days: int = 30) -> None:
    """Delete sent-log records older than `days` days."""
    cutoff = date.today() - timedelta(days=days)
    await db.execute(
        delete(ReminderSent).where(ReminderSent.occurrence_date < cutoff)
    )
    await db.commit()
