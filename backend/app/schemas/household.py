from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.services.timeutil import is_valid_timezone
from app.schemas.common import UtcDatetime


def _check_timezone(value: str | None) -> str | None:
    if value is not None and not is_valid_timezone(value):
        raise ValueError("Unknown time zone")
    return value


class HouseholdCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    # IANA name from the creator's device, e.g. "Europe/Amsterdam"
    timezone: str | None = Field(default=None, max_length=64)

    _tz = field_validator("timezone")(_check_timezone)


class HouseholdResponse(BaseModel):
    id: str
    name: str
    created_at: UtcDatetime
    created_by: str
    timezone: str
    currency: str = "EUR"
    # The caller's own role in this household: "owner" or "member"
    role: str = "member"

    model_config = {"from_attributes": True}


class HouseholdUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    timezone: str | None = Field(default=None, max_length=64)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")

    _tz = field_validator("timezone")(_check_timezone)


class InviteResponse(BaseModel):
    code: str
    expires_at: UtcDatetime
    created_at: UtcDatetime | None = None
    created_by: str | None = None


class JoinRequest(BaseModel):
    code: str = Field(min_length=1, max_length=100)


class MemberResponse(BaseModel):
    id: str
    display_name: str
    first_name: str | None
    avatar_url: str | None
    role: str = "member"
    joined_at: UtcDatetime | None = None

    model_config = {"from_attributes": True}


class TransferRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=200)
