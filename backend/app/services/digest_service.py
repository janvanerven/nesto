import html
import logging
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contact import Person
from app.models.event import Event
from app.models.household import Household, HouseholdMember
from app.models.task import Task
from app.models.user import User
from app.services import mailer, server_settings
from app.services.recurrence import expand_event_occurrences, occurrence_date
from app.services.sent_log import already_sent, record_sent
from app.services.timeutil import local_now, local_today

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data gathering
# ---------------------------------------------------------------------------

async def _get_user_households(db: AsyncSession, user_id: str) -> list[Household]:
    result = await db.execute(
        select(Household)
        .join(HouseholdMember, HouseholdMember.household_id == Household.id)
        .where(HouseholdMember.user_id == user_id)
        .order_by(HouseholdMember.joined_at, Household.id)
    )
    return list(result.scalars().all())


async def _event_occurrences(db: AsyncSession, household_id: str, start: datetime, end: datetime):
    result = await db.execute(
        select(Event).where(
            Event.household_id == household_id,
            (Event.recurrence_rule.isnot(None)) | (
                (Event.end_time >= start) & (Event.start_time <= end)
            ),
        )
    )
    return expand_event_occurrences(list(result.scalars().all()), start, end)


async def _birthdays_between(db: AsyncSession, household_id: str, first: date, last: date) -> list[tuple[date, Person]]:
    """Birthdays celebrated within [first, last]; 29 Feb falls on 28 Feb in non-leap years."""
    result = await db.execute(
        select(Person).where(
            Person.household_id == household_id,
            Person.birth_month.isnot(None),
            Person.birth_day.isnot(None),
        )
    )
    found: list[tuple[date, Person]] = []
    for person in result.scalars().all():
        anchor = date(2000, person.birth_month, person.birth_day)  # leap year: 29 Feb is valid
        for year in {first.year, last.year}:
            celebrated = occurrence_date(anchor, "yearly", 1, year - 2000)
            if first <= celebrated <= last:
                found.append((celebrated, person))
    found.sort(key=lambda item: (item[0], item[1].name))
    return found


def _split_remembrance(
    people_days: list[tuple[date, Person]], anniversaries: list[tuple[date, Person]],
) -> tuple[list[tuple[date, Person]], list[tuple[date, Person, str]]]:
    """Birthdays of the living, and days of remembrance (birthday or day of passing)."""
    living = [(d, p) for d, p in people_days if p.deceased_on is None]
    remembered = [(d, p, "birthday") for d, p in people_days if p.deceased_on is not None]
    remembered += [(d, p, "passing") for d, p in anniversaries]
    remembered.sort(key=lambda item: (item[0], item[1].name))
    return living, remembered


async def _passing_days_between(db: AsyncSession, household_id: str, first: date, last: date) -> list[tuple[date, Person]]:
    """Anniversaries of a passing within [first, last] (not the day itself)."""
    result = await db.execute(
        select(Person).where(Person.household_id == household_id, Person.deceased_on.isnot(None))
    )
    found: list[tuple[date, Person]] = []
    for person in result.scalars().all():
        for year in {first.year, last.year}:
            n = year - person.deceased_on.year
            if n < 1:
                continue
            day = occurrence_date(person.deceased_on, "yearly", 1, n)
            if first <= day <= last:
                found.append((day, person))
    return found


async def get_daily_digest_data(db: AsyncSession, user_id: str, today: date | None = None) -> list[dict]:
    """Today's events, reminders due or overdue, birthdays and yesterday's completions."""
    digest_data = []
    for hh in await _get_user_households(db, user_id):
        day = today or local_today(hh.timezone)
        yesterday = day - timedelta(days=1)
        day_start = datetime.combine(day, time.min)
        day_end = datetime.combine(day, time.max)

        today_occurrences = await _event_occurrences(db, hh.id, day_start, day_end)

        tasks_result = await db.execute(
            select(Task).where(
                Task.household_id == hh.id,
                Task.due_date <= day,
                Task.status != "done",
            ).order_by(Task.due_date, Task.priority)
        )
        open_tasks = list(tasks_result.scalars().all())
        tasks_due = [t for t in open_tasks if t.due_date == day]
        overdue = [t for t in open_tasks if t.due_date < day]

        # completed_at / last_completed_at are UTC; close enough for "yesterday"
        y_start = datetime.combine(yesterday, time.min)
        y_end = datetime.combine(yesterday, time.max)
        completed_result = await db.execute(
            select(Task).where(
                Task.household_id == hh.id,
                ((Task.completed_at >= y_start) & (Task.completed_at <= y_end))
                | ((Task.last_completed_at >= y_start) & (Task.last_completed_at <= y_end)),
            )
        )
        completed = list(completed_result.scalars().all())
        birthdays, remembrance = _split_remembrance(
            await _birthdays_between(db, hh.id, day, day), await _passing_days_between(db, hh.id, day, day),
        )

        if today_occurrences or tasks_due or overdue or completed or birthdays or remembrance:
            digest_data.append({
                "household": hh,
                "today": day,
                "events": today_occurrences,
                "tasks_due": tasks_due,
                "overdue": overdue,
                "completed": completed,
                "birthdays": birthdays,
                "remembrance": remembrance,
            })

    return digest_data


async def get_weekly_digest_data(db: AsyncSession, user_id: str, today: date | None = None) -> list[dict]:
    """The coming 7 days of events, reminders and birthdays per household."""
    digest_data = []
    for hh in await _get_user_households(db, user_id):
        day = today or local_today(hh.timezone)
        week_end = day + timedelta(days=7)
        range_start = datetime.combine(day, time.min)
        range_end = datetime.combine(week_end, time.max)

        week_occurrences = await _event_occurrences(db, hh.id, range_start, range_end)

        tasks_result = await db.execute(
            select(Task).where(
                Task.household_id == hh.id,
                Task.due_date <= week_end,
                Task.status != "done",
            ).order_by(Task.due_date, Task.priority)
        )
        open_tasks = list(tasks_result.scalars().all())
        tasks_due = [t for t in open_tasks if t.due_date >= day]
        overdue = [t for t in open_tasks if t.due_date < day]
        birthdays, remembrance = _split_remembrance(
            await _birthdays_between(db, hh.id, day, week_end),
            await _passing_days_between(db, hh.id, day, week_end),
        )

        if week_occurrences or tasks_due or overdue or birthdays or remembrance:
            digest_data.append({
                "household": hh,
                "today": day,
                "events": week_occurrences,
                "tasks_due": tasks_due,
                "overdue": overdue,
                "birthdays": birthdays,
                "remembrance": remembrance,
            })

    return digest_data


# ---------------------------------------------------------------------------
# HTML rendering
# ---------------------------------------------------------------------------

_PRIORITY_LABELS = {1: "Urgent", 2: "High", 3: "Normal", 4: "Low"}
_H3 = '<h3 style="font-size:15px;color:#374151;margin:16px 0 8px 0;">{}</h3>'


def _event_time_label(event: Event, occ_start: datetime, occ_end: datetime, period: str) -> str:
    day = occ_start.strftime("%a %b %d") if period == "weekly" else ""
    if event.all_day:
        return f"{day}, all day" if day else "All day"
    times = occ_start.strftime("%H:%M") + " – " + occ_end.strftime("%H:%M")
    return f"{day}, {times}" if day else times


def _task_item(task: Task, show_date: bool) -> str:
    due = ""
    if show_date and task.due_date:
        due = f' <span style="color:#9ca3af;font-size:12px;">({task.due_date.strftime("%a %b %d")})</span>'
    urgent = ""
    if task.priority <= 2:
        urgent = f' <span style="color:#ef4444;font-size:12px;">({_PRIORITY_LABELS.get(task.priority, "")})</span>'
    return f'<li style="font-size:14px;margin:4px 0;">{_esc(task.title)}{due}{urgent}</li>'


def render_digest_html(user: User, digest_data: list[dict], period: str, today: date | None = None) -> str:
    """Build an inline-styled HTML email body."""
    greeting_name = user.first_name or user.display_name
    start = today or (digest_data[0]["today"] if digest_data else date.today())
    if period == "daily":
        title = f"Your daily digest for {start.strftime('%A, %B %d')}"
    else:
        end = start + timedelta(days=7)
        title = f"Your week ahead: {start.strftime('%b %d')} – {end.strftime('%b %d')}"

    sections_html = ""
    for entry in digest_data:
        hh = entry["household"]
        sections_html += f'<h2 style="color:#516641;font-size:18px;margin:24px 0 12px 0;">{_esc(hh.name)}</h2>'

        birthdays = entry.get("birthdays", [])
        if birthdays:
            sections_html += _H3.format("Birthdays")
            sections_html += '<ul style="margin:0;padding-left:20px;">'
            for celebrated, person in birthdays:
                when = "" if period == "daily" else f' <span style="color:#9ca3af;font-size:12px;">({celebrated.strftime("%a %b %d")})</span>'
                turns = f" turns {celebrated.year - person.birth_year}" if person.birth_year else ""
                sections_html += f'<li style="font-size:14px;margin:4px 0;">🎂 {_esc(person.name)}{turns}{when}</li>'
            sections_html += '</ul>'

        remembered = entry.get("remembrance", [])
        if remembered:
            sections_html += _H3.format("In memory")
            sections_html += '<ul style="margin:0;padding-left:20px;">'
            for day_, person, kind in remembered:
                when = "" if period == "daily" else f' <span style="color:#9ca3af;font-size:12px;">({day_.strftime("%a %b %d")})</span>'
                if kind == "birthday":
                    would = f", would have turned {day_.year - person.birth_year}" if person.birth_year else ""
                    text = f"{_esc(person.name)}'s birthday{would}"
                else:
                    years = day_.year - person.deceased_on.year
                    plural = "" if years == 1 else "s"
                    ago = f", {years} year{plural} ago" if years > 0 else ""
                    text = f"{_esc(person.name)} passed away{ago}"
                sections_html += f'<li style="font-size:14px;margin:4px 0;">🕯️ {text}{when}</li>'
            sections_html += '</ul>'

        events = entry.get("events", [])
        if events:
            sections_html += _H3.format("Events")
            sections_html += '<table style="width:100%;border-collapse:collapse;">'
            for event, occ_start, occ_end in events:
                sections_html += (
                    f'<tr><td style="padding:4px 8px 4px 0;color:#6b7280;font-size:13px;white-space:nowrap;">'
                    f'{_event_time_label(event, occ_start, occ_end, period)}</td>'
                    f'<td style="padding:4px 0;font-size:14px;">{_esc(event.title)}</td></tr>'
                )
            sections_html += '</table>'

        overdue = entry.get("overdue", [])
        if overdue:
            sections_html += _H3.format("Overdue")
            sections_html += '<ul style="margin:0;padding-left:20px;">'
            sections_html += "".join(_task_item(t, show_date=True) for t in overdue)
            sections_html += '</ul>'

        tasks_due = entry.get("tasks_due", [])
        if tasks_due:
            sections_html += _H3.format("Reminders due today" if period == "daily" else "Reminders due this week")
            sections_html += '<ul style="margin:0;padding-left:20px;">'
            sections_html += "".join(_task_item(t, show_date=period == "weekly") for t in tasks_due)
            sections_html += '</ul>'

        completed = entry.get("completed", [])
        if completed:
            sections_html += _H3.format("Completed yesterday")
            sections_html += '<ul style="margin:0;padding-left:20px;">'
            for task in completed:
                sections_html += f'<li style="font-size:14px;margin:4px 0;color:#6b7280;text-decoration:line-through;">{_esc(task.title)}</li>'
            sections_html += '</ul>'

    if not digest_data:
        sections_html = '<p style="color:#6b7280;font-size:14px;">Nothing planned — enjoy your free time!</p>'

    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"></head>
<body style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;max-width:600px;margin:0 auto;padding:20px;background:#fafafa;">
  <div style="background:#ffffff;border-radius:12px;padding:24px;border:1px solid #e5e7eb;">
    <h1 style="font-size:22px;color:#111827;margin:0 0 4px 0;">Hi {_esc(greeting_name)},</h1>
    <p style="color:#6b7280;font-size:14px;margin:0 0 16px 0;">{title}</p>
    {sections_html}
    <hr style="border:none;border-top:1px solid #e5e7eb;margin:24px 0 12px 0;">
    <p style="color:#9ca3af;font-size:12px;margin:0;">Sent by Nesto. Manage your digest preferences in Settings.</p>
  </div>
</body></html>"""


def _esc(text: str) -> str:
    """HTML-escape user content."""
    return html.escape(text)


# ---------------------------------------------------------------------------
# Sending
# ---------------------------------------------------------------------------

async def send_digest_email(to: str, subject: str, html: str) -> None:
    if not mailer.is_configured():
        logger.warning("SMTP not configured, skipping digest email")
        return
    await mailer.send_email(
        to, subject, "Your Nesto digest (view in an HTML-capable email client)", html=html
    )
    logger.info("Digest email sent: %s", subject)


async def _send_digest(db: AsyncSession, user: User, period: str, today: date) -> bool:
    """Send one digest. Returns False when there was nothing worth sending."""
    if period == "daily":
        data = await get_daily_digest_data(db, user.id, today)
        subject = f"Nesto daily digest — {today.strftime('%A, %b %d')}"
    else:
        data = await get_weekly_digest_data(db, user.id, today)
        end = today + timedelta(days=7)
        subject = f"Nesto weekly digest — {today.strftime('%b %d')} to {end.strftime('%b %d')}"
    if not data:
        return False  # no "nothing planned" emails
    await send_digest_email(user.email, subject, render_digest_html(user, data, period, today))
    return True


async def run_due_digests(db: AsyncSession, now: datetime | None = None) -> int:
    """Send any digest that is due. Safe to call every minute.

    "Due" is judged in the user's household time zone: daily from
    DIGEST_DAILY_HOUR, weekly on Sunday from DIGEST_WEEKLY_HOUR. What was sent
    is recorded in the database, so a restart neither repeats a digest nor
    loses one that was due while the app was down earlier that day.
    """
    if not mailer.is_configured():
        return 0

    result = await db.execute(
        select(User).where(User.email_digest_daily.is_(True) | User.email_digest_weekly.is_(True))
    )
    sent = 0
    for user in result.scalars().all():
        households = await _get_user_households(db, user.id)
        if not households:
            continue
        local = local_now(households[0].timezone, now)
        today = local.date()

        due = []
        if user.email_digest_daily and local.hour >= server_settings.digest_daily_hour():
            due.append("daily")
        if user.email_digest_weekly and local.weekday() == 6 and local.hour >= server_settings.digest_weekly_hour():
            due.append("weekly")

        for period in due:
            kind = f"digest_{period}"
            if await already_sent(db, kind, user.id, today):
                continue
            # Stamp before sending: a missed digest beats a duplicate one
            if not await record_sent(db, kind, user.id, today):
                continue
            try:
                if await _send_digest(db, user, period, today):
                    sent += 1
            except Exception:
                logger.exception("Failed to send %s digest to user %s", period, user.id)
    return sent


async def send_test_digest(db: AsyncSession, user_id: str, period: str = "daily") -> None:
    """Send an immediate test digest for a single user."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise ValueError("User not found")

    if period == "daily":
        data = await get_daily_digest_data(db, user_id)
    else:
        data = await get_weekly_digest_data(db, user_id)

    html = render_digest_html(user, data, period)
    subject = f"[TEST] Nesto {period} digest"
    await send_digest_email(user.email, subject, html)
