import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.household import Household, HouseholdMember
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
    if task.recurrence_rule and task.due_date:
        task.recurrence_anchor = task.due_date
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return task


async def update_task(db: AsyncSession, task_id: str, household_id: str, data: TaskUpdate) -> Task:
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

    # A new due date or rule starts a new series from that due date
    if updates.keys() & {"due_date", "recurrence_rule", "recurrence_interval"}:
        task.recurrence_anchor = task.due_date if task.recurrence_rule else None
        task.previous_due_date = None

    # Handle completion with recurrence auto-regeneration
    if updates.get("status") == "done":
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        just_completed = (
            task.last_completed_at is not None
            and (now - task.last_completed_at.replace(tzinfo=None)) < _DOUBLE_TAP_WINDOW
        )
        if task.recurrence_rule and task.due_date and just_completed:
            # A double tap on "done" must not skip the next occurrence too
            task.status = "pending"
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
        elif not task.completed_at:
            task.completed_at = datetime.now(timezone.utc)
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
