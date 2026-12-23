import json
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from app.schemas.common import ClientId, UtcDatetime


class EventCreate(BaseModel):
    id: ClientId
    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=5000)
    start_time: datetime
    end_time: datetime
    assigned_to: str | None = None
    recurrence_rule: Literal["daily", "weekly", "monthly", "yearly"] | None = None
    recurrence_interval: int = Field(default=1, ge=1, le=365)
    recurrence_end: date | None = None
    all_day: bool = False
    location: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def validate_times(self):
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class EventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=5000)
    start_time: datetime | None = None
    end_time: datetime | None = None
    assigned_to: str | None = None
    recurrence_rule: Literal["daily", "weekly", "monthly", "yearly"] | None = None
    recurrence_interval: int | None = Field(default=None, ge=1, le=365)
    recurrence_end: date | None = None
    all_day: bool | None = None
    location: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def validate_times(self):
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class EventResponse(BaseModel):
    id: str
    household_id: str
    title: str
    description: str | None
    start_time: datetime
    end_time: datetime
    all_day: bool
    assigned_to: str | None
    created_by: str
    recurrence_rule: str | None
    recurrence_interval: int
    recurrence_end: date | None
    location: str | None = None
    # Occurrences of a recurring event that were removed on their own
    excluded_dates: list[date] = []
    created_at: UtcDatetime
    updated_at: UtcDatetime
    comment_count: int = 0

    model_config = {"from_attributes": True}

    @field_validator("excluded_dates", mode="before")
    @classmethod
    def _parse_excluded(cls, v):
        if not v:
            return []
        if isinstance(v, str):
            try:
                return sorted(json.loads(v))
            except ValueError:
                return []
        return v


class ExcludeOccurrence(BaseModel):
    day: date = Field(alias="date")
