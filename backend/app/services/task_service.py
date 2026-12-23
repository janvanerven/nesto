import json
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.household import Household, HouseholdMember
from app.models.chores import TaskCompletion
from app.models.task import Task
from app.services.comment_service import comment_count_subquery
from app.services.recurrence import next_occurrence_after
from app.services.timeutil import local_today
from app.schemas.task import TaskCreate, TaskResponse, TaskUpdate


async def _verify_household_member(db: AsyncSession, household_id: str, user_id: str) -> None:
    result = await db.execute(
        select(HouseholdMember).where(
            HouseholdMember.household_id == household_id,
            HouseholdMember.user_id == user_id,
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Assigned user is not a member of this household")

async def _clean_rotation(
    db: AsyncSession, household_id: str, rotation: list[str] | None, recurrence_rule: str | None,
) -> list[str]:
    """People who take turns: members only, no repeats, and only for repeating reminders."""
    if not rotation or not recurrence_rule:
        return []
    members = set((await db.execute(
        select(HouseholdMember.user_id).where(HouseholdMember.household_id == household_id)
    )).scalars().all())
    unique = list(dict.fromkeys(rotation))
    if not set(unique) <= members:
        raise HTTPException(status_code=400, detail="Everyone who takes turns must be a member of this household")
    return unique if len(unique) > 1 else []


def _rotation_of(task: Task) -> list[str]:
    try:
        return list(json.loads(task.rotation)) if task.rotation else []
    except ValueError:
        return []


async def _next_turn(db: AsyncSession, task: Task) -> str | None:
    """Whose turn is next. People who have left the household are skipped."""
    rotation = _rotation_of(task)
    if not rotation:
        return task.assigned_to
    members = set((await db.execute(
        select(HouseholdMember.user_id).where(HouseholdMember.household_id == task.household_id)
    )).scalars().all())
    start = rotation.index(task.assigned_to) if task.assigned_to in rotation else -1
    for step in range(1, len(rotation) + 1):
        candidate = rotation[(start + step) % len(rotation)]
        if candidate in members:
            return candidate
    return None


_UPDATABLE_FIELDS = {
    "title", "description", "status", "priority", "assigned_to", "due_date",
    "category", "recurrence_rule", "recurrence_interval", "recurrence_end",
}
_DOUBLE_TAP_WINDOW = timedelta(seconds=5)
# An explicit null for these is ignored rather than written (they are NOT NULL)
_NOT_NULLABLE = {"title", "status", "priority", "recurrence_interval"}


def _next_due_date(task: Task, today: date) -> date:
    """Next due date after completing a recurring reminder.

    Computed from the series anchor, so 31 Jan -> 28 Feb -> 31 Mar rather than
    drifting to the 28th for good. Completing an overdue reminder skips the
    occurrences that were already missed instead of landing in the past again.
    """
    anchor = task.recurrence_anchor or task.due_date
    after = max(task.due_date, today)
    return next_occurrence_after(anchor, task.recurrence_rule, task.recurrence_interval, after)


async def list_tasks(
    db: AsyncSession,
    household_id: str,
    status: str | None = None,
    priority: int | None = None,
    assigned_to: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[TaskResponse]:
    query = select(
        Task, comment_count_subquery("task", Task.id).label("comment_count")
    ).where(Task.household_id == household_id)
    if status is not None:
        query = query.where(Task.status == status)
    if priority is not None:
        query = query.where(Task.priority == priority)
    if assigned_to is not None:
        query = query.where(Task.assigned_to == assigned_to)
    query = query.order_by(Task.priority.asc(), Task.created_at.desc())
    query = query.limit(limit).offset(offset)
    result = await db.execute(query)
    rows = result.all()
    return [
        TaskResponse.model_validate(task).model_copy(update={"comment_count": count})
        for task, count in rows
    ]


async def create_task(db: AsyncSession, household_id: str, user_id: str, data: TaskCreate) -> Task:
    if data.assigned_to:
        await _verify_household_member(db, household_id, data.assigned_to)

    fields = data.model_dump()
    client_id = fields.pop("id", None)
    rotation = await _clean_rotation(db, household_id, fields.pop("rotation", None), fields.get("recurrence_rule"))
    if client_id:
        # Same create sent twice (offline replay, retry): hand back the first one.
        # An id that exists in another household must not reveal or touch it.
        existing = await db.get(Task, client_id)
        if existing is not None:
            if existing.household_id != household_id:
                raise HTTPException(status_code=409, detail="That id is already in use")
            return existing

    task = Task(
        id=client_id or str(uuid.uuid4()),
        household_id=household_id,
        created_by=user_id,
        **fields,
    )
    task.rotation = json.dumps(rotation) if rotation else None
    if rotation and not task.assigned_to:
        task.assigned_to = rotation[0]  # first turn
    if task.recurrence_rule and task.due_date:
        task.recurrence_anchor = task.due_date
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return task


async def update_task(
    db: AsyncSession, task_id: str, household_id: str, data: TaskUpdate, user_id: str | None = None,
) -> Task:
    result = await db.execute(
        select(Task).where(Task.id == task_id, Task.household_id == household_id)
    )
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    updates = {
        k: v for k, v in data.model_dump(exclude_unset=True).items()
        if not (v is None and k in _NOT_NULLABLE)
    }

    if updates.get("assigned_to") is not None:
        await _verify_household_member(db, household_id, updates["assigned_to"])

    for key, value in updates.items():
        if key in _UPDATABLE_FIELDS:
            setattr(task, key, value)

    if "rotation" in updates or "recurrence_rule" in updates:
        rotation = await _clean_rotation(
            db, household_id,
            updates["rotation"] if "rotation" in updates else _rotation_of(task),
            task.recurrence_rule,
        )
        task.rotation = json.dumps(rotation) if rotation else None
        if rotation and task.assigned_to not in rotation:
            task.assigned_to = rotation[0]

    # A new due date or rule starts a new series from that due date
    if updates.keys() & {"due_date", "recurrence_rule", "recurrence_interval"}:
        task.recurrence_anchor = task.due_date if task.recurrence_rule else None
        task.previous_due_date = None

    # Handle completion with recurrence auto-regeneration
    if updates.get("status") == "done":
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        recorded = True
        was_due, was_assigned = task.due_date, task.assigned_to
        just_completed = (
            task.last_completed_at is not None
            and (now - task.last_completed_at.replace(tzinfo=None)) < _DOUBLE_TAP_WINDOW
        )
        if task.recurrence_rule and task.due_date and just_completed:
            # A double tap on "done" must not skip the next occurrence too
            task.status = "pending"
            recorded = False
        elif task.recurrence_rule and task.due_date:
            household = await db.get(Household, household_id)
            next_due = _next_due_date(task, local_today(household.timezone if household else None))
            # If recurrence_end is set and next date exceeds it, complete normally
            if task.recurrence_end and next_due > task.recurrence_end:
                task.completed_at = datetime.now(timezone.utc)
            else:
                # Advance due date and reset to pending
                task.previous_due_date = task.due_date
                task.due_date = next_due
                task.last_completed_at = datetime.now(timezone.utc)
                task.status = "pending"
                task.completed_at = None
                # A chore passes to the next person
                task.assigned_to = await _next_turn(db, task)
        elif not task.completed_at:
            task.completed_at = datetime.now(timezone.utc)
        else:
            recorded = False  # already done: nothing new happened
        if recorded:
            db.add(TaskCompletion(
                id=str(uuid.uuid4()), task_id=task.id, household_id=household_id,
                user_id=user_id, assignee=was_assigned, due_date=was_due, completed_at=now,
            ))
    elif updates.get("status") and updates["status"] != "done":
        task.completed_at = None

    await db.commit()
    await db.refresh(task)
    return task


async def reopen_task(db: AsyncSession, task_id: str, household_id: str) -> Task:
    """Undo a completion.

    A finished reminder becomes active again. A recurring one that moved on to
    its next date goes back to the date that was ticked off, on the same series.
    """
    result = await db.execute(
        select(Task).where(Task.id == task_id, Task.household_id == household_id)
    )
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task.status == "done":
        task.status = "pending"
        task.completed_at = None
    elif task.previous_due_date is not None:
        task.due_date = task.previous_due_date
        task.previous_due_date = None
        task.last_completed_at = None
    else:
        raise HTTPException(status_code=409, detail="Nothing to undo")

    last = (await db.execute(
        select(TaskCompletion).where(TaskCompletion.task_id == task.id)
        .order_by(TaskCompletion.completed_at.desc(), TaskCompletion.id).limit(1)
    )).scalar_one_or_none()
    if last is not None:
        if task.rotation:
            task.assigned_to = last.assignee  # it is their turn again
        await db.delete(last)

    await db.commit()
    await db.refresh(task)
    return task


async def delete_task(db: AsyncSession, task_id: str, household_id: str) -> None:
    result = await db.execute(
        select(Task).where(Task.id == task_id, Task.household_id == household_id)
    )
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    await db.delete(task)
    await db.commit()


async def completion_stats(db: AsyncSession, household_id: str, days: int = 30) -> dict:
    """Who ticked off how much lately, and the most recent completions."""
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
    counts = (await db.execute(
        select(TaskCompletion.user_id, func.count())
        .where(TaskCompletion.household_id == household_id, TaskCompletion.completed_at >= since,
               TaskCompletion.user_id.isnot(None))
        .group_by(TaskCompletion.user_id)
    )).all()
    recent = (await db.execute(
        select(TaskCompletion, Task.title)
        .join(Task, Task.id == TaskCompletion.task_id)
        .where(TaskCompletion.household_id == household_id)
        .order_by(TaskCompletion.completed_at.desc(), TaskCompletion.id).limit(20)
    )).all()
    return {
        "days": days,
        "members": [{"user_id": uid, "completed": n} for uid, n in sorted(counts, key=lambda r: (-r[1], r[0]))],
        "recent": [
            {"task_id": c.task_id, "title": title, "user_id": c.user_id, "due_date": c.due_date,
             "completed_at": c.completed_at}
            for c, title in recent
        ],
    }
