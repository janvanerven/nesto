"""Meal planner and shared expenses."""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.database import get_db
from app.models.household import Household
from app.models.meal import Meal
from app.schemas.common import ClientId, UtcDatetime
from app.services import expense_service
from app.services.household_service import get_household

# --- Meals --------------------------------------------------------------------

meals_router = APIRouter(prefix="/api/households/{household_id}/meals", tags=["meals"])

Slot = Literal["breakfast", "lunch", "dinner"]


def _check_url(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    if not value.lower().startswith(("http://", "https://")):
        raise ValueError("recipe link must start with http:// or https://")
    return value


class MealCreate(BaseModel):
    id: ClientId
    day: date
    slot: Slot = "dinner"
    title: str = Field(min_length=1, max_length=200)
    recipe_url: str | None = Field(default=None, max_length=2000)
    notes: str = Field(default="", max_length=1000)

    _url = field_validator("recipe_url")(_check_url)


class MealUpdate(BaseModel):
    day: date | None = None
    slot: Slot | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    recipe_url: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=1000)

    _url = field_validator("recipe_url")(_check_url)


class MealResponse(BaseModel):
    id: str
    household_id: str
    day: date
    slot: str
    title: str
    recipe_url: str | None
    notes: str
    created_by: str
    created_at: UtcDatetime

    model_config = {"from_attributes": True}


@meals_router.get("", response_model=list[MealResponse])
async def list_meals(
    household_id: str,
    start: date = Query(),
    end: date = Query(),
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    rows = await db.execute(
        select(Meal).where(Meal.household_id == household_id, Meal.day >= start, Meal.day <= end)
        .order_by(Meal.day, Meal.created_at, Meal.id).limit(500)
    )
    return rows.scalars().all()


@meals_router.post("", response_model=MealResponse, status_code=201)
async def create_meal(
    household_id: str,
    body: MealCreate,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    if body.id:
        existing = await db.get(Meal, body.id)
        if existing is not None:
            if existing.household_id != household_id:
                raise HTTPException(status_code=409, detail="That id is already in use")
            return existing
    meal = Meal(
        id=body.id or str(uuid.uuid4()), household_id=household_id, created_by=user_id,
        day=body.day, slot=body.slot, title=body.title.strip(), recipe_url=body.recipe_url, notes=body.notes,
    )
    db.add(meal)
    await db.commit()
    await db.refresh(meal)
    return meal


async def _meal(db: AsyncSession, household_id: str, meal_id: str) -> Meal:
    meal = await db.get(Meal, meal_id)
    if meal is None or meal.household_id != household_id:
        raise HTTPException(status_code=404, detail="Meal not found")
    return meal


@meals_router.patch("/{meal_id}", response_model=MealResponse)
async def update_meal(
    household_id: str,
    meal_id: str,
    body: MealUpdate,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    meal = await _meal(db, household_id, meal_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        # Only the recipe link can be cleared; the rest keeps its value on null
        if value is None and key != "recipe_url":
            continue
        setattr(meal, key, value)
    await db.commit()
    await db.refresh(meal)
    return meal


@meals_router.delete("/{meal_id}", status_code=204)
async def delete_meal(
    household_id: str,
    meal_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    await db.delete(await _meal(db, household_id, meal_id))
    await db.commit()


# --- Expenses -----------------------------------------------------------------

expenses_router = APIRouter(prefix="/api/households/{household_id}/expenses", tags=["expenses"])


class ShareIn(BaseModel):
    user_id: str
    share_cents: int = Field(ge=0, le=expense_service.MAX_AMOUNT_CENTS)


class ExpenseIn(BaseModel):
    id: ClientId
    kind: Literal["expense", "settlement"] = "expense"
    description: str = Field(min_length=1, max_length=200)
    amount_cents: int = Field(gt=0, le=expense_service.MAX_AMOUNT_CENTS)
    paid_by: str
    day: date
    # Split equally between these people (default: everyone) ...
    split_between: list[str] | None = Field(default=None, min_length=1, max_length=50)
    # ... or exact shares that add up to the amount
    shares: list[ShareIn] | None = Field(default=None, min_length=1, max_length=50)
    # For a settlement: who was paid back
    to_user: str | None = None


class ShareOut(BaseModel):
    user_id: str
    share_cents: int

    model_config = {"from_attributes": True}


class ExpenseOut(BaseModel):
    id: str
    household_id: str
    kind: str
    description: str
    amount_cents: int
    paid_by: str
    day: date
    created_by: str
    created_at: UtcDatetime
    shares: list[ShareOut]

    model_config = {"from_attributes": True}


class Balance(BaseModel):
    user_id: str
    balance_cents: int


class Payment(BaseModel):
    from_user: str
    to_user: str
    amount_cents: int


class Overview(BaseModel):
    currency: str
    balances: list[Balance]
    settle: list[Payment]
    expenses: list[ExpenseOut]


@expenses_router.get("", response_model=Overview)
async def overview(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    household = await db.get(Household, household_id)
    result = await expense_service.balances(db, household_id)
    return Overview(
        currency=household.currency,
        balances=result["balances"],
        settle=result["settle"],
        expenses=await expense_service.list_expenses(db, household_id),
    )


@expenses_router.get("/export.csv", response_class=PlainTextResponse)
async def export(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return PlainTextResponse(
        await expense_service.export_csv(db, household_id),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="nesto-expenses.csv"'},
    )


@expenses_router.post("", response_model=ExpenseOut, status_code=201)
async def create(
    household_id: str,
    body: ExpenseIn,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await expense_service.create_expense(db, household_id, user_id, body)


@expenses_router.put("/{expense_id}", response_model=ExpenseOut)
async def replace(
    household_id: str,
    expense_id: str,
    body: ExpenseIn,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await expense_service.replace_expense(db, household_id, expense_id, body)


@expenses_router.delete("/{expense_id}", status_code=204)
async def delete(
    household_id: str,
    expense_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    await expense_service.delete_expense(db, household_id, expense_id)
