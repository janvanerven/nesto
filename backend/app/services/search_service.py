"""Search across everything a household keeps in Nesto.

Plain substring matching: a household's data is small, and this keeps search
exact and predictable without a second index to keep in step.
"""

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contact import ContactAddress, Person
from app.models.event import Event
from app.models.loyalty_card import LoyaltyCard
from app.models.notice import HouseholdNotice
from app.models.shopping_list import ShoppingItem, ShoppingList
from app.models.task import Task

PER_KIND = 8


def _pattern(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _hit(kind: str, id_: str, title: str, subtitle: str, url: str) -> dict:
    return {"kind": kind, "id": id_, "title": title, "subtitle": subtitle or "", "url": url}


async def search(db: AsyncSession, household_id: str, q: str) -> list[dict]:
    like = _pattern(q.strip())

    def match(*columns):
        return or_(*[c.ilike(like, escape="\\") for c in columns])

    hits: list[dict] = []

    rows = (await db.execute(
        select(Task).where(Task.household_id == household_id, match(Task.title, Task.description))
        .order_by(Task.status.desc(), Task.due_date).limit(PER_KIND)
    )).scalars()
    for t in rows:
        when = "Done" if t.status == "done" else (t.due_date.isoformat() if t.due_date else "")
        hits.append(_hit("reminder", t.id, t.title, when, "/tasks"))

    rows = (await db.execute(
        select(Event).where(Event.household_id == household_id, match(Event.title, Event.description, Event.location))
        .order_by(Event.start_time.desc()).limit(PER_KIND)
    )).scalars()
    for e in rows:
        where = f" · {e.location}" if e.location else ""
        hits.append(_hit("event", e.id, e.title, f"{e.start_time.date().isoformat()}{where}",
                         f"/calendar?date={e.start_time.date().isoformat()}"))

    rows = (await db.execute(
        select(ShoppingList).where(ShoppingList.household_id == household_id, match(ShoppingList.name))
        .order_by(ShoppingList.status, ShoppingList.updated_at.desc()).limit(PER_KIND)
    )).scalars()
    for sl in rows:
        hits.append(_hit("list", sl.id, sl.name or "Untitled list",
                         "Archived" if sl.status == "archived" else "", f"/lists/{sl.id}"))

    rows = (await db.execute(
        select(ShoppingItem, ShoppingList).join(ShoppingList, ShoppingItem.list_id == ShoppingList.id)
        .where(ShoppingList.household_id == household_id, match(ShoppingItem.name))
        .order_by(ShoppingList.status, ShoppingItem.checked, ShoppingItem.created_at.desc()).limit(PER_KIND)
    )).all()
    for item, sl in rows:
        hits.append(_hit("item", item.id, item.name, f"on {sl.name or 'a list'}", f"/lists/{sl.id}"))

    rows = (await db.execute(
        select(Person).where(Person.household_id == household_id,
                             match(Person.name, Person.phone, Person.email, Person.notes))
        .order_by(Person.name).limit(PER_KIND)
    )).scalars()
    for p in rows:
        url = f"/contacts/{p.address_id}" if p.address_id else "/contacts"
        hits.append(_hit("person", p.id, p.name, p.phone or p.email, url))

    rows = (await db.execute(
        select(ContactAddress).where(
            ContactAddress.household_id == household_id,
            match(ContactAddress.label, ContactAddress.street, ContactAddress.city,
                  ContactAddress.postcode, ContactAddress.notes),
        ).order_by(ContactAddress.label).limit(PER_KIND)
    )).scalars()
    for a in rows:
        hits.append(_hit("address", a.id, a.label, ", ".join(x for x in (a.street, a.city) if x), f"/contacts/{a.id}"))

    rows = (await db.execute(
        select(LoyaltyCard).where(LoyaltyCard.household_id == household_id, match(LoyaltyCard.store_name))
        .order_by(LoyaltyCard.store_name).limit(PER_KIND)
    )).scalars()
    for c in rows:
        hits.append(_hit("card", c.id, c.store_name, "Loyalty card", f"/cards/{c.id}"))

    rows = (await db.execute(
        select(HouseholdNotice).where(HouseholdNotice.household_id == household_id, match(HouseholdNotice.content))
        .order_by(HouseholdNotice.created_at.desc()).limit(PER_KIND)
    )).scalars()
    for n in rows:
        hits.append(_hit("note", n.id, n.content[:80], "Board", "/notices"))

    return hits
