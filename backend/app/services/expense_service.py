"""Shared expenses: who paid what, who owes whom.

Not budgeting and not bank sync. Money is whole cents throughout. An expense is
paid by one person and split into shares that add up to the amount exactly; a
settlement is one person paying another back. A person's balance is what they
paid minus what they owe: positive means the household owes them.
"""

import csv
import io
import uuid
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.expense import Expense, ExpenseShare
from app.models.household import HouseholdMember
from app.models.user import User

MAX_AMOUNT_CENTS = 100_000_000  # one million


def split_equally(amount_cents: int, user_ids: list[str]) -> dict[str, int]:
    """Equal shares in whole cents; the cents left over go to the first people."""
    people = sorted(set(user_ids))
    base, extra = divmod(amount_cents, len(people))
    return {uid: base + (1 if i < extra else 0) for i, uid in enumerate(people)}


async def _member_ids(db: AsyncSession, household_id: str) -> set[str]:
    rows = await db.execute(select(HouseholdMember.user_id).where(HouseholdMember.household_id == household_id))
    return set(rows.scalars().all())


async def _shares_for(db: AsyncSession, household_id: str, data) -> dict[str, int]:
    """Validate the request and return {user_id: share_cents} adding up to the amount."""
    members = await _member_ids(db, household_id)
    if data.paid_by not in members:
        raise HTTPException(status_code=400, detail="The payer is not a member of this household")

    if data.kind == "settlement":
        if not data.to_user or data.to_user not in members:
            raise HTTPException(status_code=400, detail="Choose who was paid back")
        if data.to_user == data.paid_by:
            raise HTTPException(status_code=400, detail="You cannot pay yourself back")
        return {data.to_user: data.amount_cents}

    if data.shares:
        shares = {s.user_id: s.share_cents for s in data.shares if s.share_cents > 0}
        if len(shares) != len([s for s in data.shares if s.share_cents > 0]):
            raise HTTPException(status_code=400, detail="Each person can only have one share")
        if sum(shares.values()) != data.amount_cents:
            raise HTTPException(status_code=400, detail="The shares must add up to the amount")
    else:
        people = data.split_between or sorted(members)
        shares = split_equally(data.amount_cents, people)
    if not shares or not set(shares) <= members:
        raise HTTPException(status_code=400, detail="Shares can only go to members of this household")
    return shares


async def list_expenses(db: AsyncSession, household_id: str, limit: int = 200) -> list[Expense]:
    rows = await db.execute(
        select(Expense).where(Expense.household_id == household_id)
        .order_by(Expense.day.desc(), Expense.created_at.desc(), Expense.id).limit(limit)
    )
    return list(rows.scalars().all())


async def create_expense(db: AsyncSession, household_id: str, user_id: str, data) -> Expense:
    if data.id:
        existing = await db.get(Expense, data.id)
        if existing is not None:
            if existing.household_id != household_id:
                raise HTTPException(status_code=409, detail="That id is already in use")
            return existing
    shares = await _shares_for(db, household_id, data)
    expense = Expense(
        id=data.id or str(uuid.uuid4()),
        household_id=household_id,
        kind=data.kind,
        description=data.description.strip(),
        amount_cents=data.amount_cents,
        paid_by=data.paid_by,
        day=data.day,
        created_by=user_id,
        shares=[ExpenseShare(user_id=uid, share_cents=cents) for uid, cents in shares.items()],
    )
    db.add(expense)
    await db.commit()
    await db.refresh(expense)
    return expense


async def _get(db: AsyncSession, household_id: str, expense_id: str) -> Expense:
    expense = await db.get(Expense, expense_id)
    if expense is None or expense.household_id != household_id:
        raise HTTPException(status_code=404, detail="Expense not found")
    return expense


async def replace_expense(db: AsyncSession, household_id: str, expense_id: str, data) -> Expense:
    expense = await _get(db, household_id, expense_id)
    if data.kind != expense.kind:
        raise HTTPException(status_code=400, detail="An expense cannot be turned into a payback or back")
    shares = await _shares_for(db, household_id, data)
    expense.description = data.description.strip()
    expense.amount_cents = data.amount_cents
    expense.paid_by = data.paid_by
    expense.day = data.day
    expense.shares = [ExpenseShare(user_id=uid, share_cents=cents) for uid, cents in shares.items()]
    await db.commit()
    await db.refresh(expense)
    return expense


async def delete_expense(db: AsyncSession, household_id: str, expense_id: str) -> None:
    await db.delete(await _get(db, household_id, expense_id))
    await db.commit()


def settle_up(balances: dict[str, int]) -> list[dict]:
    """Fewest sensible payments that bring everyone to zero: biggest debtor pays biggest creditor."""
    debtors = sorted(((uid, -b) for uid, b in balances.items() if b < 0), key=lambda x: (-x[1], x[0]))
    creditors = sorted(((uid, b) for uid, b in balances.items() if b > 0), key=lambda x: (-x[1], x[0]))
    payments = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        debtor, owes = debtors[i]
        creditor, due = creditors[j]
        amount = min(owes, due)
        payments.append({"from_user": debtor, "to_user": creditor, "amount_cents": amount})
        debtors[i] = (debtor, owes - amount)
        creditors[j] = (creditor, due - amount)
        if debtors[i][1] == 0:
            i += 1
        if creditors[j][1] == 0:
            j += 1
    return payments


async def balances(db: AsyncSession, household_id: str) -> dict:
    """Balances over everything ever recorded, including people who have since left."""
    totals: dict[str, int] = {uid: 0 for uid in await _member_ids(db, household_id)}
    rows = await db.execute(select(Expense).where(Expense.household_id == household_id))
    for expense in rows.scalars():
        totals[expense.paid_by] = totals.get(expense.paid_by, 0) + expense.amount_cents
        for share in expense.shares:
            totals[share.user_id] = totals.get(share.user_id, 0) - share.share_cents
    return {
        "balances": [{"user_id": uid, "balance_cents": cents} for uid, cents in sorted(totals.items())],
        "settle": settle_up(totals),
    }


def _safe_cell(value: str) -> str:
    # A spreadsheet must not run a description as a formula
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


async def export_csv(db: AsyncSession, household_id: str) -> str:
    expenses = await list_expenses(db, household_id, limit=10_000)
    ids = {e.paid_by for e in expenses} | {s.user_id for e in expenses for s in e.shares}
    names = {}
    if ids:
        rows = await db.execute(select(User).where(User.id.in_(ids)))
        names = {u.id: (u.first_name or u.display_name or u.email) for u in rows.scalars()}
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["date", "type", "description", "amount", "paid_by", "split"])
    for e in reversed(expenses):
        split = "; ".join(f"{names.get(s.user_id, 'Former member')}: {s.share_cents / 100:.2f}" for s in e.shares)
        writer.writerow([
            e.day.isoformat(), e.kind, _safe_cell(e.description), f"{e.amount_cents / 100:.2f}",
            _safe_cell(names.get(e.paid_by, "Former member")), _safe_cell(split),
        ])
    return out.getvalue()


def today_or(day: date | None) -> date:
    return day or date.today()
