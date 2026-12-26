import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import kluzo_gate
from app.models.calendar_sync import CalendarConnection, ExternalEvent
from app.models.household import Household, HouseholdInvite, HouseholdMember
from app.models.task import Task
from app.models.user import User

OWNER = "owner"
MEMBER = "member"

MAX_PENDING_INVITES = 10
INVITE_DAYS = 7
# No 0/O, 1/I/L: codes get read aloud and typed on phones
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 10


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _new_invite_code() -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))


def normalize_invite_code(code: str) -> str:
    """Accept "abcd-efghjk", "ABCD EFGHJK" or a pasted invite link for the same invite."""
    code = code.strip()
    if "invite=" in code:
        code = code.split("invite=", 1)[1].split("&", 1)[0].split("#", 1)[0]
    compact = code.replace("-", "").replace(" ", "")
    if len(compact) == _CODE_LENGTH:
        return compact.upper()
    return code  # older invites are UUIDs: leave them as typed


async def _ensure_no_household(db: AsyncSession, user_id: str) -> None:
    """Nesto is one household per person; a second one would be invisible in the app."""
    result = await db.execute(
        select(HouseholdMember.household_id).where(HouseholdMember.user_id == user_id).limit(1)
    )
    if result.first() is not None:
        raise HTTPException(status_code=409, detail="You already belong to a household")


async def create_household(db: AsyncSession, name: str, user_id: str, timezone: str | None = None) -> Household:
    await _ensure_no_household(db, user_id)
    household = Household(id=str(uuid.uuid4()), name=name, created_by=user_id, timezone=timezone or "UTC")
    db.add(household)
    member = HouseholdMember(household_id=household.id, user_id=user_id, role=OWNER)
    db.add(member)
    await db.commit()
    await db.refresh(household)
    household.role = OWNER
    return household


async def list_user_households(db: AsyncSession, user_id: str) -> list[Household]:
    result = await db.execute(
        select(Household, HouseholdMember.role)
        .join(HouseholdMember, Household.id == HouseholdMember.household_id)
        .where(HouseholdMember.user_id == user_id)
        .order_by(HouseholdMember.joined_at, Household.id)
    )
    households = []
    for household, role in result.all():
        household.role = role
        households.append(household)
    return households


async def get_household(db: AsyncSession, household_id: str, user_id: str) -> Household:
    # Single JOIN: verify membership and fetch household in one query.
    # Return 404 for both not-found and not-a-member to avoid leaking existence.
    result = await db.execute(
        select(Household, HouseholdMember.role)
        .join(HouseholdMember, Household.id == HouseholdMember.household_id)
        .where(
            Household.id == household_id,
            HouseholdMember.user_id == user_id,
        )
    )
    row = result.first()
    if not row:
        raise HTTPException(status_code=404, detail="Household not found")
    household, role = row
    household.role = role
    return household


async def is_owner(db: AsyncSession, household_id: str, user_id: str) -> bool:
    result = await db.execute(
        select(HouseholdMember.role).where(
            HouseholdMember.household_id == household_id,
            HouseholdMember.user_id == user_id,
        )
    )
    return result.scalar_one_or_none() == OWNER


async def is_server_admin(db: AsyncSession, user_id: str) -> bool:
    """May this person change the settings of Nesto as a whole?

    Nesto has no administrators of its own. The settings of the server are in
    the hands of the owner of the first household made on it: the person who
    set Nesto up. Whoever that household's owner hands over to, takes this over.
    """
    if not user_id:
        return False
    first = (await db.execute(
        select(Household.id).order_by(Household.created_at, Household.id).limit(1)
    )).scalar_one_or_none()
    return first is not None and await is_owner(db, first, user_id)


async def _require_owner(db: AsyncSession, household_id: str, user_id: str) -> Household:
    household = await get_household(db, household_id, user_id)
    if household.role != OWNER:
        raise HTTPException(status_code=403, detail="Only the household owner can do this")
    return household


async def update_household(
    db: AsyncSession, household_id: str, user_id: str,
    name: str | None = None, timezone: str | None = None, currency: str | None = None,
) -> Household:
    household = await get_household(db, household_id, user_id)
    role = household.role
    if name is not None:
        household.name = name
    if timezone is not None:
        household.timezone = timezone
    if currency is not None:
        household.currency = currency
    await db.commit()
    await db.refresh(household)
    household.role = role
    return household


# ---------------------------------------------------------------------------
# Invites
# ---------------------------------------------------------------------------

async def _purge_expired_invites(db: AsyncSession, household_id: str) -> None:
    await db.execute(
        delete(HouseholdInvite).where(
            HouseholdInvite.household_id == household_id,
            HouseholdInvite.expires_at < _now(),
        )
    )


async def create_invite(db: AsyncSession, household_id: str, user_id: str) -> HouseholdInvite:
    await get_household(db, household_id, user_id)
    await _purge_expired_invites(db, household_id)

    pending = await db.execute(
        select(HouseholdInvite.id).where(HouseholdInvite.household_id == household_id)
    )
    if len(pending.all()) >= MAX_PENDING_INVITES:
        raise HTTPException(
            status_code=409,
            detail=f"There are already {MAX_PENDING_INVITES} open invites. Revoke one first.",
        )

    invite = HouseholdInvite(
        id=_new_invite_code(),
        household_id=household_id,
        created_by=user_id,
        expires_at=_now() + timedelta(days=INVITE_DAYS),
    )
    db.add(invite)
    await db.commit()
    await db.refresh(invite)
    return invite


async def list_invites(db: AsyncSession, household_id: str, user_id: str) -> list[HouseholdInvite]:
    await get_household(db, household_id, user_id)
    result = await db.execute(
        select(HouseholdInvite)
        .where(HouseholdInvite.household_id == household_id, HouseholdInvite.expires_at >= _now())
        .order_by(HouseholdInvite.created_at.desc())
    )
    return list(result.scalars().all())


async def revoke_invite(db: AsyncSession, household_id: str, user_id: str, code: str) -> None:
    household = await get_household(db, household_id, user_id)
    result = await db.execute(
        select(HouseholdInvite).where(
            HouseholdInvite.id == code, HouseholdInvite.household_id == household_id
        )
    )
    invite = result.scalar_one_or_none()
    if not invite:
        raise HTTPException(status_code=404, detail="Invite not found")
    if invite.created_by != user_id and household.role != OWNER:
        raise HTTPException(status_code=403, detail="Only the owner or the person who made this invite can revoke it")
    if invite.created_by != user_id:
        kluzo_gate.owner_power()
    await db.delete(invite)
    await db.commit()


async def join_household(db: AsyncSession, code: str, user_id: str) -> Household:
    result = await db.execute(
        select(HouseholdInvite).where(HouseholdInvite.id == normalize_invite_code(code))
    )
    invite = result.scalar_one_or_none()

    if not invite:
        raise HTTPException(status_code=404, detail="Invalid invite code")

    if invite.expires_at < _now():
        raise HTTPException(status_code=410, detail="Invite has expired")

    # Check if already a member
    result = await db.execute(
        select(HouseholdMember).where(
            HouseholdMember.household_id == invite.household_id,
            HouseholdMember.user_id == user_id,
        )
    )
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Already a member")
    await _ensure_no_household(db, user_id)

    member = HouseholdMember(household_id=invite.household_id, user_id=user_id, role=MEMBER)
    db.add(member)

    # Mark invite as consumed (single-use)
    await db.delete(invite)

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Already a member")

    result = await db.execute(select(Household).where(Household.id == invite.household_id))
    household = result.scalar_one()
    household.role = MEMBER
    return household


# ---------------------------------------------------------------------------
# Members
# ---------------------------------------------------------------------------

async def list_household_members(db: AsyncSession, household_id: str, user_id: str) -> list[User]:
    await get_household(db, household_id, user_id)
    result = await db.execute(
        select(User, HouseholdMember.role, HouseholdMember.joined_at)
        .join(HouseholdMember, User.id == HouseholdMember.user_id)
        .where(HouseholdMember.household_id == household_id)
        .order_by(HouseholdMember.joined_at, User.id)
    )
    members = []
    for user, role, joined_at in result.all():
        user.role = role
        user.joined_at = joined_at
        members.append(user)
    return members


async def _get_member(db: AsyncSession, household_id: str, user_id: str) -> HouseholdMember | None:
    result = await db.execute(
        select(HouseholdMember).where(
            HouseholdMember.household_id == household_id,
            HouseholdMember.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def _detach_member(db: AsyncSession, household_id: str, member: HouseholdMember) -> None:
    """Remove a membership and everything that would keep giving that person access.

    What they created (reminders, events, notes, contacts) belongs to the
    household and stays. What goes: their calendar feed link (it lives on the
    membership row), their own synced calendars, invites they handed out, and
    reminders assigned to them become unassigned.
    """
    user_id = member.user_id
    connection_ids = select(CalendarConnection.id).where(
        CalendarConnection.household_id == household_id,
        CalendarConnection.user_id == user_id,
    )
    await db.execute(delete(ExternalEvent).where(ExternalEvent.connection_id.in_(connection_ids)))
    await db.execute(
        delete(CalendarConnection).where(
            CalendarConnection.household_id == household_id,
            CalendarConnection.user_id == user_id,
        )
    )
    await db.execute(
        delete(HouseholdInvite).where(
            HouseholdInvite.household_id == household_id,
            HouseholdInvite.created_by == user_id,
        )
    )
    await db.execute(
        update(Task)
        .where(Task.household_id == household_id, Task.assigned_to == user_id)
        .values(assigned_to=None)
    )
    await db.delete(member)


async def remove_member(db: AsyncSession, household_id: str, user_id: str, target_user_id: str) -> None:
    """Owner removes someone else."""
    await _require_owner(db, household_id, user_id)
    if target_user_id == user_id:
        raise HTTPException(status_code=400, detail="Use leave to remove yourself")
    member = await _get_member(db, household_id, target_user_id)
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")
    await _detach_member(db, household_id, member)
    await db.commit()


async def leave_household(db: AsyncSession, household_id: str, user_id: str) -> None:
    """Leave. An owner who leaves hands the household to its longest-standing member."""
    await get_household(db, household_id, user_id)
    member = await _get_member(db, household_id, user_id)
    result = await db.execute(
        select(HouseholdMember)
        .where(HouseholdMember.household_id == household_id, HouseholdMember.user_id != user_id)
        .order_by(HouseholdMember.joined_at, HouseholdMember.user_id)
    )
    others = list(result.scalars().all())
    if not others:
        # Leaving would orphan every reminder, list and contact with no way back in
        raise HTTPException(
            status_code=409,
            detail="You are the only member. Invite someone first, or keep the household.",
        )
    if member.role == OWNER:
        others[0].role = OWNER
    await _detach_member(db, household_id, member)
    await db.commit()


async def transfer_ownership(db: AsyncSession, household_id: str, user_id: str, target_user_id: str) -> None:
    await _require_owner(db, household_id, user_id)
    if target_user_id == user_id:
        return
    target = await _get_member(db, household_id, target_user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Member not found")
    current = await _get_member(db, household_id, user_id)
    current.role = MEMBER
    target.role = OWNER
    await db.commit()
