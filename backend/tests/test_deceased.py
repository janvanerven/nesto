"""Date of passing on people: birthdays become days of remembrance."""

from datetime import date, timedelta

from app.models.contact import Person
from app.services import digest_service
from app.services.feed_service import _birthday_to_vevent, _passing_to_vevent
from tests.conftest import HOUSEHOLD_ID, USER_ID

H = f"/api/households/{HOUSEHOLD_ID}"


async def test_birthday_with_date_of_passing(client):
    r = await client.post(f"{H}/birthdays", json={
        "person_name": "Opa Jan", "birth_month": 3, "birth_day": 10, "birth_year": 1940,
        "deceased_on": "2020-03-01"})
    assert r.status_code == 201
    b = r.json()
    # nine days short of his 80th birthday
    assert b["deceased_on"] == "2020-03-01"
    assert b["age"] == 79

    listed = (await client.get(f"{H}/birthdays")).json()
    assert listed[0]["deceased_on"] == "2020-03-01"

    # also visible on the person in contacts
    people = (await client.get(f"{H}/contacts")).json()["people_without_address"]
    assert people[0]["deceased_on"] == "2020-03-01"
    assert people[0]["age"] == 79

    # explicit null clears it; the age is a living person's age again
    b = (await client.patch(f"{H}/birthdays/{b['id']}", json={"deceased_on": None})).json()
    assert b["deceased_on"] is None
    assert b["age"] >= 86


async def test_set_through_birthday_or_person(client):
    b = (await client.post(f"{H}/birthdays", json={"person_name": "Oma", "birth_month": 5, "birth_day": 2})).json()
    assert b["deceased_on"] is None
    b = (await client.patch(f"{H}/birthdays/{b['id']}", json={"deceased_on": "2019-12-24"})).json()
    assert b["deceased_on"] == "2019-12-24"
    assert b["age"] is None

    p = (await client.patch(f"{H}/contacts/people/{b['id']}", json={"deceased_on": "2019-12-25"})).json()
    assert p["deceased_on"] == "2019-12-25"
    # an unrelated change leaves it alone
    p = (await client.patch(f"{H}/contacts/people/{b['id']}", json={"phone": "123"})).json()
    assert p["deceased_on"] == "2019-12-25"

    new = await client.post(f"{H}/contacts/people", json={"name": "Tante Riet", "deceased_on": "2001-01-01"})
    assert new.status_code == 201
    assert new.json()["deceased_on"] == "2001-01-01"


async def test_date_of_passing_rules(client):
    future = (date.today() + timedelta(days=30)).isoformat()
    base = {"person_name": "X", "birth_month": 3, "birth_day": 10, "birth_year": 1950}
    assert (await client.post(f"{H}/birthdays", json=dict(base, deceased_on=future))).status_code == 422
    assert (await client.post(f"{H}/birthdays", json=dict(base, deceased_on="1949-01-01"))).status_code == 422
    assert (await client.post(f"{H}/birthdays", json=dict(base, deceased_on="not-a-date"))).status_code == 422

    b = (await client.post(f"{H}/birthdays", json=base)).json()
    assert (await client.patch(f"{H}/birthdays/{b['id']}", json={"deceased_on": "1949-01-01"})).status_code == 422
    assert (await client.patch(f"{H}/contacts/people/{b['id']}", json={"deceased_on": future})).status_code == 422
    # moving the birth year past an existing date of passing is refused too
    await client.patch(f"{H}/birthdays/{b['id']}", json={"deceased_on": "1990-06-01"})
    assert (await client.patch(f"{H}/birthdays/{b['id']}", json={"birth_year": 1995})).status_code == 422


async def test_digest_remembers_instead_of_celebrating(db_session):
    today = date.today()
    db_session.add(Person(id="p-living", household_id=HOUSEHOLD_ID, created_by=USER_ID, name="Anna",
                          birth_month=today.month, birth_day=today.day, birth_year=today.year - 30))
    db_session.add(Person(id="p-gone", household_id=HOUSEHOLD_ID, created_by=USER_ID, name="Opa",
                          birth_month=today.month, birth_day=today.day, birth_year=today.year - 90,
                          deceased_on=date(today.year - 5, today.month, min(today.day, 28))))
    await db_session.commit()

    living, remembered = digest_service._split_remembrance(
        await digest_service._birthdays_between(db_session, HOUSEHOLD_ID, today, today),
        await digest_service._passing_days_between(db_session, HOUSEHOLD_ID, today - timedelta(days=3), today + timedelta(days=3)),
    )
    assert [p.name for _, p in living] == ["Anna"]
    assert sorted(kind for _, p, kind in remembered if p.name == "Opa") == ["birthday", "passing"]


def test_feed_entries_for_someone_who_passed():
    person = Person(id="p1", household_id="h", created_by="u", name="Opa Jan",
                    birth_month=3, birth_day=10, birth_year=1940, deceased_on=date(2020, 3, 1))
    birthday = _birthday_to_vevent(person)
    assert str(birthday["summary"]) == "In memory of Opa Jan (1940–2020): birthday"
    passing = _passing_to_vevent(person)
    assert "passed away 2020" in str(passing["summary"])
    assert passing["dtstart"].dt == date(2020, 3, 1)
    assert "YEARLY" in passing["rrule"].to_ical().decode()
