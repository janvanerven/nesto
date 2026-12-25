from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.database import get_db
from app.schemas.birthday import BirthdayCreate, BirthdayResponse, BirthdayUpdate
from app.services import previews
from app.services.asked import Asked, carry_out, new_id_of, take
from app.services.household_service import get_household
from app.services import birthday_service as svc

router = APIRouter(prefix="/api/households/{household_id}/birthdays", tags=["birthdays"])


@router.get("", response_model=list[BirthdayResponse])
async def get_birthdays(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await svc.list_birthdays(db, household_id)


@router.post("", response_model=BirthdayResponse, status_code=201)
async def create_birthday(
    household_id: str,
    body: BirthdayCreate,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    asked: Asked = Depends(take),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    if asked.by_item:
        new_id = new_id_of(asked, body.id)
        return await carry_out(
            db, request, user_id, asked, "add_birthday", {"household": household_id},
            see=lambda: previews.birthday(db, household_id, body, new_id),
            run=lambda _ids: svc.create_birthday(db, household_id, user_id, body),
        )
    return await svc.create_birthday(db, household_id, user_id, body)


@router.patch("/{birthday_id}", response_model=BirthdayResponse)
async def update_birthday(
    household_id: str,
    birthday_id: str,
    body: BirthdayUpdate,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    return await svc.update_birthday(db, birthday_id, household_id, body)


@router.delete("/{birthday_id}", status_code=204)
async def delete_birthday(
    household_id: str,
    birthday_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    await get_household(db, household_id, user_id)
    await svc.delete_birthday(db, birthday_id, household_id)
