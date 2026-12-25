import calendar as cal_mod
from datetime import date, datetime

from pydantic import BaseModel, Field, model_validator
from app.schemas.common import ClientId, UtcDatetime


def validate_birth_date(month: int, day: int, year: int | None) -> None:
    """Shared birthday-date validation. Raises ValueError on an impossible date."""
    # Cap birth_year at current year
    if year is not None and year > datetime.now().year:
        raise ValueError("Birth year cannot be in the future")
    if year is not None:
        # Real calendar validation
        max_day = cal_mod.monthrange(year, month)[1]
        if day > max_day:
            raise ValueError(f"Day {day} is invalid for {cal_mod.month_name[month]} {year}")
    else:
        # Year unknown: allow Feb 29 (leap day birthdays exist)
        max_days = {1: 31, 2: 29, 3: 31, 4: 30, 5: 31, 6: 30,
                    7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}
        if day > max_days.get(month, 31):
            raise ValueError(f"Day {day} is invalid for month {month}")


def validate_deceased_on(deceased_on: date | None, month: int | None, day: int | None, year: int | None) -> None:
    """A date of passing lies in the past and not before the birth. Raises ValueError."""
    if deceased_on is None:
        return
    # Compared with UTC "today" plus a day, so no time zone can make today look like the future
    if (deceased_on - datetime.now().date()).days > 1:
        raise ValueError("The date of passing cannot be in the future")
    if year is not None and month is not None and day is not None:
        born = date(year, month, min(day, cal_mod.monthrange(year, month)[1]))
        if deceased_on < born:
            raise ValueError("The date of passing cannot be before the date of birth")


def age_at(on: date, birth_year: int | None, birth_month: int, birth_day: int) -> int | None:
    """Age reached on a given day; None when the birth year is unknown."""
    if birth_year is None:
        return None
    age = on.year - birth_year - ((on.month, on.day) < (birth_month, birth_day))
    return age if age >= 0 else None


class BirthdayCreate(BaseModel):
    # Chosen by the caller, so that a repeated add can't make the birthday twice
    id: ClientId
    person_name: str = Field(min_length=1, max_length=200)
    birth_month: int = Field(ge=1, le=12)
    birth_day: int = Field(ge=1, le=31)
    birth_year: int | None = Field(default=None, ge=1900)
    deceased_on: date | None = None

    @model_validator(mode="after")
    def validate_date(self) -> "BirthdayCreate":
        validate_birth_date(self.birth_month, self.birth_day, self.birth_year)
        validate_deceased_on(self.deceased_on, self.birth_month, self.birth_day, self.birth_year)
        return self


class BirthdayUpdate(BaseModel):
    person_name: str | None = Field(default=None, min_length=1, max_length=200)
    birth_month: int | None = Field(default=None, ge=1, le=12)
    birth_day: int | None = Field(default=None, ge=1, le=31)
    birth_year: int | None = Field(default=None, ge=1900)
    # Explicit null clears it (the person was marked as passed away by mistake)
    deceased_on: date | None = None
    # Note: birth_year can be explicitly set to null to clear it.
    # Cross-field validation (month/day combo) is done in the service layer
    # after merging with the existing record, since this is a partial update.


class BirthdayResponse(BaseModel):
    id: str
    household_id: str
    person_name: str
    birth_month: int
    birth_day: int
    birth_year: int | None
    # Current age, or the age the person reached when they have passed away
    age: int | None
    deceased_on: date | None = None
    created_by: str
    created_at: UtcDatetime
    updated_at: UtcDatetime

    model_config = {"from_attributes": True}
