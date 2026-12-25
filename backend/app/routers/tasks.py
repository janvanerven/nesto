from datetime import date

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.database import get_db
from app.schemas.common import UtcDatetime
from app.schemas.task import TaskCreate, TaskResponse, TaskUpdate
from app.services import previews
from app.services.asked import Asked, carry_out, new_id_of, take
from app.services.household_service import get_household
from app.services.task_service import completion_stats, create_task, delete_task, list_tasks, reopen_task, update_task

router = APIRouter(prefix="/api/households/{household_id}/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskResponse])
async def get_tasks(
    household_id: str,
    status: str | None = Query(None),
    priority: int | None = Query(None),
    assigned_to: str | None = Query(None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    response: Response = None,  # type: ignore[assignment]
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    # One more than asked for, only to say whether there is more (the X-More header)
    found = await list_tasks(db, household_id, status=status, priority=priority, assigned_to=assigned_to, limit=limit + 1, offset=offset)
    response.headers["X-More"] = "true" if len(found) > limit else "false"
    return found[:limit]


class MemberCount(BaseModel):
    user_id: str
    completed: int


class RecentCompletion(BaseModel):
    task_id: str
    title: str
    user_id: str | None
    due_date: date | None
    completed_at: UtcDatetime


class CompletionStats(BaseModel):
    days: int
    members: list[MemberCount]
    recent: list[RecentCompletion]


@router.get("/stats", response_model=CompletionStats)
async def stats(
    household_id: str,
    days: int = Query(default=30, ge=1, le=365),
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Who did how much lately: the fairness view for chores."""
    await get_household(db, household_id, user_id)
    return await completion_stats(db, household_id, days)


@router.post("", response_model=TaskResponse, status_code=201)
async def create(
    household_id: str,
    body: TaskCreate,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    asked: Asked = Depends(take),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    if asked.by_item:
        new_id = new_id_of(asked, body.id)
        return await carry_out(
            db, request, user_id, asked, "add_reminder", {"household": household_id},
            see=lambda: previews.reminder(db, household_id, body, new_id),
            run=lambda _ids: create_task(db, household_id, user_id, body),
        )
    return await create_task(db, household_id, user_id, body)


@router.patch("/{task_id}", response_model=TaskResponse)
async def update(
    household_id: str,
    task_id: str,
    body: TaskUpdate,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await update_task(db, task_id, household_id, body, user_id)


@router.delete("/{task_id}", status_code=204)
async def delete(
    household_id: str,
    task_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    await delete_task(db, task_id, household_id)


@router.post("/{task_id}/reopen", response_model=TaskResponse)
async def reopen(
    household_id: str,
    task_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await reopen_task(db, task_id, household_id)
