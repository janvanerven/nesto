"""Every error says what it is: a ``code`` beside the ``detail`` that was always there."""
from sqlalchemy.exc import OperationalError

from app import errors
from tests.conftest import HOUSEHOLD_ID

H = f"/api/households/{HOUSEHOLD_ID}"


def test_the_codes_by_status():
    assert errors.code_of(403, "GET") == "forbidden_read" and errors.code_of(403, "POST") == "forbidden_change"
    assert [errors.code_of(status, "GET") for status in (400, 404, 409, 422, 429, 502)] == [
        "invalid", "not_found", "conflict", "invalid", "busy", "upstream"]
    # Nothing says what these are
    assert errors.code_of(401, "GET") is None and errors.code_of(500, "GET") is None
    assert errors.body("Not authenticated", 401, "GET") == {"detail": "Not authenticated"}
    assert set(errors._BY_STATUS.values()) | {"forbidden_read", "forbidden_change"} <= set(errors.CODES)


async def test_the_words_are_as_they_were(client):
    missing = await client.get(f"{H}/lists/nope/items")
    assert missing.status_code == 404 and missing.json() == {"detail": "Shopping list not found", "code": "not_found"}
    # What a body broke is still the list it was
    wrong = await client.post(f"{H}/tasks", json={"title": ""})
    assert wrong.status_code == 422 and wrong.json()["code"] == "invalid"
    assert isinstance(wrong.json()["detail"], list) and wrong.json()["detail"][0]["loc"] == ["body", "title"]


async def test_a_held_database_is_busy_not_broken(client, monkeypatch):
    from app.routers import tasks

    async def held(*args, **kwargs):
        raise OperationalError("INSERT", {}, Exception("database is locked"))

    monkeypatch.setattr(tasks, "create_task", held)
    answer = await client.post(f"{H}/tasks", json={"title": "Bins"})
    assert answer.status_code == 429 and answer.json()["code"] == "busy"
