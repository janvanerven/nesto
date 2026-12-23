import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_serializer, field_validator
from app.schemas.common import UtcDatetime

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class CalendarConnectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    provider: Literal["icloud", "nextcloud", "caldav"] = "caldav"
    server_url: str = Field(min_length=1, max_length=2000)
    calendar_url: str = Field(min_length=1, max_length=2000)
    username: str = Field(min_length=1, max_length=500)
    password: str = Field(min_length=1, max_length=500)
    color: str = Field(default="#516641", max_length=7)

    @field_validator("server_url", "calendar_url")
    @classmethod
    def validate_https(cls, v: str) -> str:
        if not v.startswith("https://"):
            raise ValueError("URL must use HTTPS")
        return v

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: str) -> str:
        if not _HEX_COLOR_RE.match(v):
            raise ValueError("Color must be a valid hex color like #516641")
        return v


class CalendarConnectionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    color: str | None = Field(default=None, max_length=7)
    enabled: bool | None = None
    password: str | None = Field(default=None, min_length=1, max_length=500)

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: str | None) -> str | None:
        if v is not None and not _HEX_COLOR_RE.match(v):
            raise ValueError("Color must be a valid hex color like #516641")
        return v


class CalendarConnectionResponse(BaseModel):
    id: str
    user_id: str
    household_id: str
    name: str
    provider: str
    server_url: str
    calendar_url: str
    username: str
    color: str
    last_synced_at: UtcDatetime | None
    enabled: bool
    error_count: int
    last_error: str | None
    created_at: UtcDatetime

    model_config = {"from_attributes": True}


class ExternalEventResponse(BaseModel):
    id: str
    connection_id: str
    title: str
    description: str | None
    start_time: datetime
    end_time: datetime
    all_day: bool
    location: str | None
    source_calendar_name: str
    source_calendar_color: str
    provider: str

    @field_serializer("start_time", "end_time", when_used="json")
    def _serialize_times(self, value: datetime) -> str:
        # Timed external events are stored as UTC: say so, or the browser reads
        # them as local time. All-day ones are calendar dates and stay naive.
        return value.isoformat() if self.all_day else value.isoformat() + "Z"

    model_config = {"from_attributes": True}


class FeedTokenResponse(BaseModel):
    token: str
    url: str
