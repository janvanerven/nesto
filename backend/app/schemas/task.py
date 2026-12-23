from datetime import date, datetime
from typing import Literal

import json

from pydantic import BaseModel, Field, field_validator
from app.schemas.common import ClientId, UtcDatetime


class TaskCreate(BaseModel):
    id: ClientId
    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=5000)
    priority: int = Field(default=3, ge=1, le=4)
    assigned_to: str | None = None
    due_date: date | None = None
    category: str | None = Field(default=None, max_length=100)
    recurrence_rule: Literal["daily", "weekly", "monthly", "yearly"] | None = None
    recurrence_interval: int = Field(default=1, ge=1, le=99)
    recurrence_end: date | None = None
    # People who take turns (repeating reminders only); the first turn is assigned_to
    rotation: list[str] | None = Field(default=None, max_length=20)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=5000)
    status: Literal["pending", "in_progress", "done"] | None = None
    priority: int | None = Field(default=None, ge=1, le=4)
    assigned_to: str | None = None
    due_date: date | None = None
    category: str | None = Field(default=None, max_length=100)
    recurrence_rule: Literal["daily", "weekly", "monthly", "yearly"] | None = None
    recurrence_interval: int | None = Field(default=None, ge=1, le=99)
    recurrence_end: date | None = None
    rotation: list[str] | None = Field(default=None, max_length=20)


class TaskResponse(BaseModel):
    id: str
    household_id: str
    title: str
    description: str | None
    status: str
    priority: int
    assigned_to: str | None
    created_by: str
    due_date: date | None
    completed_at: UtcDatetime | None
    category: str | None
    recurrence_rule: str | None
    recurrence_interval: int
    recurrence_end: date | None
    last_completed_at: UtcDatetime | None
    # Set while the last tick of a recurring reminder can still be undone
    previous_due_date: date | None = None
    # First date of the recurring series; the app needs it to predict the next one offline
    recurrence_anchor: date | None = None
    rotation: list[str] = []

    @field_validator("rotation", mode="before")
    @classmethod
    def _parse_rotation(cls, v):
        if not v:
            return []
        if isinstance(v, str):
            try:
                return list(json.loads(v))
            except ValueError:
                return []
        return v
    created_at: UtcDatetime
    updated_at: UtcDatetime
    comment_count: int = 0

    model_config = {"from_attributes": True}
