"""What a changing call would change, looked up and put in the app's own words.

One function for each route on ``token_auth.TOKEN_WRITE_ROUTES``. Each answers
with ``asked.Seen`` and changes nothing: no row is written, nothing is marked.
A dry run sends it out as the preview; the change itself looks again and holds
every ``state`` against what the caller expected.

A ``state`` of something new says what it hangs on, and what a card showed of
that: the list an item goes on and its name, the address a person moves in at.
Of something that is there it says how it is now.
"""
import calendar
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contact import ContactAddress, Person
from app.models.event import Event
from app.models.household import HouseholdMember
from app.models.shopping_list import ShoppingItem, ShoppingList
from app.models.task import Task
from app.models.user import User
from app.schemas.birthday import BirthdayCreate
from app.schemas.contact import AddressCreate, AddressUpdate, PersonCreate, PersonUpdate
from app.schemas.event import EventCreate
from app.schemas.shopping_list import ShoppingItemCreate, ShoppingListCreate
from app.schemas.task import TaskCreate
from app.services import contact_service
from app.services.asked import Seen, gone, state_of

MAX_ALIKE = 5
_PRIORITY = {1: "Urgent", 2: "High priority", 4: "Low priority"}
_REPEATS = {"daily": "day", "weekly": "week", "monthly": "month", "yearly": "year"}
_KINDS = {"groceries": "Groceries", "wishlist": "Wishlist", "packing": "Packing list", "other": "List"}
_PERSON_WORDS = {"name": "Name", "phone": "Phone", "email": "Email", "notes": "Notes", "address_id": "Address",
                 "birth_day": "Birthday", "birth_month": "Birthday", "birth_year": "Birthday",
                 "deceased_on": "Passed away"}
_ADDRESS_WORDS = {"label": "Name", "street": "Street", "postcode": "Postcode", "city": "City", "country": "Country",
                  "notes": "Notes"}
_IN_USE = HTTPException(status_code=409, detail="That id is already in use")


def _day(day: date) -> str:
    return f"{day.day} {calendar.month_name[day.month]} {day.year}"


def _clock(moment: datetime) -> str:
    return f"{moment.hour:02d}:{moment.minute:02d}"


def _repeats(rule: str | None, step: int) -> str | None:
    unit = _REPEATS.get(rule or "")
    if not unit:
        return None
    return f"Every {unit}" if step == 1 else f"Every {step} {unit}s"


def _birthday(month: int | None, day: int | None, year: int | None) -> str | None:
    if month is None or day is None:
        return None
    return f"{day} {calendar.month_name[month]}" + (f" {year}" if year else "")


def _lines(*lines: str | None) -> list[str]:
    return [line for line in lines if line]


def _same(column, text: str):
    return func.lower(func.trim(column)) == text.strip().lower()


async def _ids(db: AsyncSession, query) -> list[str]:
    return list((await db.execute(query.limit(MAX_ALIKE))).scalars().all())


async def _member_name(db: AsyncSession, household_id: str, user_id: str | None) -> str | None:
    """The name of a member of the household; 400 when they are not one, as the change itself says."""
    if not user_id:
        return None
    user = (await db.execute(
        select(User).join(HouseholdMember, HouseholdMember.user_id == User.id)
        .where(HouseholdMember.household_id == household_id, User.id == user_id)
    )).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=400, detail="Assigned user is not a member of this household")
    return user.first_name or user.display_name


def _exists(thing_id: str) -> Seen:
    return Seen(skipped=[{"id": thing_id, "reason": "exists"}])


# --- Reminders and events ---------------------------------------------------------

async def reminder(db: AsyncSession, household_id: str, data: TaskCreate, new_id: str) -> Seen:
    name = await _member_name(db, household_id, data.assigned_to)
    existing = await db.get(Task, new_id)
    if existing is not None:
        if existing.household_id != household_id:
            raise _IN_USE
        return _exists(new_id)
    return Seen(items=[{
        "id": new_id,
        "lines": _lines(
            data.title, f"Due {_day(data.due_date)}" if data.due_date else None, f"For {name}" if name else None,
            _repeats(data.recurrence_rule, data.recurrence_interval), _PRIORITY.get(data.priority)),
        "state": state_of("reminder", household_id, data.assigned_to),
        "reminder": {**data.model_dump(mode="json", exclude={"rotation"}), "id": new_id, "status": "pending"},
        # Open reminders that go by the same title
        "alike": await _ids(db, select(Task.id).where(
            Task.household_id == household_id, Task.status != "done", _same(Task.title, data.title))),
    }])


def _when(data: EventCreate) -> str:
    first, last = data.start_time, data.end_time
    if data.all_day:
        return _day(first.date()) if first.date() == last.date() else f"{_day(first.date())} to {_day(last.date())}"
    if first.date() == last.date():
        return f"{_day(first.date())}, {_clock(first)} to {_clock(last)}"
    return f"{_day(first.date())}, {_clock(first)} to {_day(last.date())}, {_clock(last)}"


async def event(db: AsyncSession, household_id: str, data: EventCreate, new_id: str) -> Seen:
    name = await _member_name(db, household_id, data.assigned_to)
    existing = await db.get(Event, new_id)
    if existing is not None:
        if existing.household_id != household_id:
            raise _IN_USE
        return _exists(new_id)
    return Seen(items=[{
        "id": new_id,
        "lines": _lines(data.title, _when(data), data.location, f"For {name}" if name else None,
                        _repeats(data.recurrence_rule, data.recurrence_interval)),
        "state": state_of("event", household_id, data.assigned_to),
        "event": {**data.model_dump(mode="json"), "id": new_id},
        # Events of the same title that start at the same moment
        "alike": await _ids(db, select(Event.id).where(
            Event.household_id == household_id, Event.start_time == data.start_time, _same(Event.title, data.title))),
    }])


# --- Lists and what is on them -----------------------------------------------------

async def new_list(db: AsyncSession, household_id: str, data: ShoppingListCreate, new_id: str) -> Seen:
    existing = await db.get(ShoppingList, new_id)
    if existing is not None:
        if existing.household_id != household_id:
            raise _IN_USE
        return _exists(new_id)
    return Seen(items=[{
        "id": new_id,
        "lines": _lines(data.name or "A list without a name", _KINDS.get(data.kind)),
        "state": state_of("list", household_id),
        "list": {**data.model_dump(mode="json"), "id": new_id, "status": "active"},
        # Lists in use that go by the same name
        "alike": await _ids(db, select(ShoppingList.id).where(
            ShoppingList.household_id == household_id, ShoppingList.status == "active",
            _same(ShoppingList.name, data.name))),
    }])


async def list_items(
    db: AsyncSession, household_id: str, list_id: str, wanted: list[tuple[str, ShoppingItemCreate]],
) -> Seen:
    """Items for one list, each with the id it will get."""
    on = (await db.execute(
        select(ShoppingList).where(ShoppingList.id == list_id, ShoppingList.household_id == household_id)
    )).scalar_one_or_none()
    if on is None:
        return Seen(failed=[{"id": item_id, "reason": "gone"} for item_id, _ in wanted])
    if on.status != "active":
        raise HTTPException(status_code=409, detail="List is archived")
    if len({item_id for item_id, _ in wanted}) != len(wanted):
        raise HTTPException(status_code=422, detail="Every item needs an id of its own.")
    there = {item.id: item for item in (await db.execute(
        select(ShoppingItem).where(ShoppingItem.id.in_([item_id for item_id, _ in wanted]))
    )).scalars().all()}
    open_names: dict[str, list[str]] = {}
    for item_id, name in (await db.execute(
        select(ShoppingItem.id, ShoppingItem.name)
        .where(ShoppingItem.list_id == list_id, ShoppingItem.checked == False)  # noqa: E712
    )).all():
        open_names.setdefault(name.strip().lower(), []).append(item_id)

    seen = Seen()
    # A list item says what it goes on, and what a card showed of that: the list and its name.
    state = state_of("item", on.id, on.name, on.status)
    for item_id, data in wanted:
        if item_id in there:
            if there[item_id].list_id != list_id:
                raise _IN_USE
            seen.skipped.append({"id": item_id, "reason": "exists"})
            continue
        seen.items.append({
            "id": item_id,
            "lines": _lines(data.name, data.quantity, f"On {on.name}" if on.name else None),
            "state": state,
            "group": on.id,
            "item": {"id": item_id, "list_id": on.id, "name": data.name, "quantity": data.quantity, "checked": False},
            "list": {"id": on.id, "name": on.name, "kind": on.kind},
            # Things on this list, not ticked off, that go by the same name
            "alike": open_names.get(data.name.strip().lower(), [])[:MAX_ALIKE],
        })
    return seen


# --- Contacts and birthdays --------------------------------------------------------

async def _named_alike(db: AsyncSession, household_id: str, name: str) -> list[str]:
    """People of the household who go by the same name."""
    return await _ids(db, select(Person.id).where(Person.household_id == household_id, _same(Person.name, name)))


async def _new_person_id(db: AsyncSession, household_id: str, new_id: str) -> Seen | None:
    existing = await db.get(Person, new_id)
    if existing is None:
        return None
    if existing.household_id != household_id:
        raise _IN_USE
    return _exists(new_id)


async def birthday(db: AsyncSession, household_id: str, data: BirthdayCreate, new_id: str) -> Seen:
    if there := await _new_person_id(db, household_id, new_id):
        return there
    return Seen(items=[{
        "id": new_id,
        "lines": _lines(data.person_name, _birthday(data.birth_month, data.birth_day, data.birth_year),
                        f"Passed away {_day(data.deceased_on)}" if data.deceased_on else None),
        "state": state_of("birthday", household_id),
        "birthday": {**data.model_dump(mode="json"), "id": new_id},
        "alike": await _named_alike(db, household_id, data.person_name),
    }])


def _person_lines(name: str, month, day, year, phone: str, email: str, at: str | None) -> list[str]:
    return _lines(name, _birthday(month, day, year), phone, email, f"At {at}" if at else None)


async def new_person(db: AsyncSession, household_id: str, data: PersonCreate, new_id: str) -> Seen:
    if there := await _new_person_id(db, household_id, new_id):
        return there
    at = None
    if data.address_id:
        at = (await db.execute(select(ContactAddress).where(
            ContactAddress.id == data.address_id, ContactAddress.household_id == household_id
        ))).scalar_one_or_none()
        if at is None:
            return gone(new_id)
    return Seen(items=[{
        "id": new_id,
        "lines": _person_lines(data.name, data.birth_month, data.birth_day, data.birth_year, data.phone, data.email,
                               at.label if at else None),
        # A person says where they are put, and what a card showed of that: the address and its name.
        "state": state_of("person", household_id, at.id if at else None, at.label if at else None),
        "person": {**data.model_dump(mode="json"), "id": new_id},
        "address": {"id": at.id, "label": at.label} if at else None,
        "alike": await _named_alike(db, household_id, data.name),
    }])


async def new_address(db: AsyncSession, household_id: str, data: AddressCreate, new_id: str) -> Seen:
    existing = await db.get(ContactAddress, new_id)
    if existing is not None:
        if existing.household_id != household_id:
            raise _IN_USE
        return _exists(new_id)
    move_ids = list(dict.fromkeys(data.move_people))
    moving = list((await db.execute(
        select(Person).where(Person.id.in_(move_ids), Person.household_id == household_id).order_by(Person.id)
    )).scalars().all()) if move_ids else []
    if len(moving) != len(move_ids):
        return gone(new_id)
    names = [person.name for person in data.people] + [person.name for person in moving]
    alike = select(ContactAddress.id).where(ContactAddress.household_id == household_id)
    if data.street.strip() and data.postcode.strip():
        alike = alike.where(_same(ContactAddress.label, data.label) | (
            _same(ContactAddress.street, data.street) & _same(ContactAddress.postcode, data.postcode)))
    else:
        alike = alike.where(_same(ContactAddress.label, data.label))
    return Seen(items=[{
        "id": new_id,
        "lines": _lines(data.label, data.street, " ".join(_lines(data.postcode, data.city)), data.country,
                        f"With {', '.join(names)}" if names else None),
        # Hangs on the people who move in: who they are and where they live now.
        "state": state_of("address", household_id, [(p.id, p.name, p.address_id) for p in moving]),
        "address": {**data.model_dump(mode="json"), "id": new_id},
        "moving": [{"id": p.id, "name": p.name, "address_id": p.address_id} for p in moving],
        # Addresses of the same name, or at the same street and postcode
        "alike": await _ids(db, alike),
    }])


def _person_now(person: Person) -> dict:
    return contact_service._person_to_response(person).model_dump(mode="json")


def _changes(now: dict, updates: dict) -> dict:
    return {key: {"from": now.get(key), "to": value}
            for key, value in ((k, v.isoformat() if isinstance(v, date) else v) for k, v in updates.items())
            if now.get(key) != value}


async def change_person(db: AsyncSession, household_id: str, person_id: str, data: PersonUpdate) -> Seen:
    person = (await db.execute(
        select(Person).where(Person.id == person_id, Person.household_id == household_id)
    )).scalar_one_or_none()
    if person is None:
        return gone(person_id)
    updates = await contact_service.person_updates(db, household_id, person, data)
    now = _person_now(person)
    changes = _changes(now, updates)
    after = {**now, **{key: change["to"] for key, change in changes.items()}}
    lines = [person.name]
    if birthday_changed := {"birth_day", "birth_month", "birth_year"} & changes.keys():
        was = _birthday(now["birth_month"], now["birth_day"], now["birth_year"]) or "none"
        will = _birthday(after["birth_month"], after["birth_day"], after["birth_year"]) or "none"
        lines.append(f"Birthday: {was} → {will}")
    for key, change in changes.items():
        if key in birthday_changed:
            continue
        if key == "address_id":
            labels = {a.id: a.label for a in (await db.execute(select(ContactAddress).where(
                ContactAddress.household_id == household_id,
                ContactAddress.id.in_([i for i in (change["from"], change["to"]) if i])))).scalars().all()}
            was, will = (labels.get(i, "none") if i else "none" for i in (change["from"], change["to"]))
        else:
            was, will = (str(v) if v not in (None, "") else "none" for v in (change["from"], change["to"]))
        lines.append(f"{_PERSON_WORDS[key]}: {was} → {will}")
    return Seen(undoable=False, items=[{
        "id": person.id,
        "lines": lines,
        "state": state_of("person", {key: now[key] for key in sorted(contact_service._PERSON_UPDATABLE_FIELDS)}),
        "person": now,
        "changes": changes,
        "alike": [],
    }])


async def change_address(db: AsyncSession, household_id: str, address_id: str, data: AddressUpdate) -> Seen:
    address = (await db.execute(
        select(ContactAddress).where(ContactAddress.id == address_id, ContactAddress.household_id == household_id)
    )).scalar_one_or_none()
    if address is None:
        return gone(address_id)
    now = {key: getattr(address, key) for key in sorted(contact_service._ADDRESS_UPDATABLE_FIELDS)}
    changes = _changes(now, contact_service.address_updates(data))
    return Seen(undoable=False, items=[{
        "id": address.id,
        "lines": [address.label, *(
            f"{_ADDRESS_WORDS[key]}: {change['from'] or 'none'} → {change['to'] or 'none'}"
            for key, change in changes.items())],
        "state": state_of("address", now),
        "address": {"id": address.id, **now},
        "changes": changes,
        "alike": [],
    }])
