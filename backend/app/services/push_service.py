import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone

from pywebpush import WebPushException, webpush
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session
from app.models.household import HouseholdMember
from app.models.notification import Notification
from app.models.push_subscription import PushSubscription
from app.services import avizo, live, server_settings

logger = logging.getLogger(__name__)


def _send_push_sync(
    subscription_info: dict,
    data: str,
    vapid_private_key: str,
    vapid_claims: dict,
) -> None:
    """Synchronous pywebpush send — run via asyncio.to_thread."""
    webpush(
        subscription_info=subscription_info,
        data=data,
        vapid_private_key=vapid_private_key,
        # pywebpush writes the push service's audience into this dict, so each
        # send needs its own copy or a second device gets the first one's "aud"
        vapid_claims=dict(vapid_claims),
        # Without a timeout one unresponsive endpoint hangs the reminder loop
        timeout=10,
    )


INBOX_KEEP = 100


async def _record_in_inbox(db: AsyncSession, user_id: str, title: str, body: str, url: str) -> None:
    """Everything worth a push is also kept in the person's in-app inbox.

    Push is optional (not set up, not granted, or an iPhone without the app on
    the home screen), so the inbox is the one place nothing gets lost. Caller
    commits.
    """
    db.add(Notification(id=str(uuid.uuid4()), user_id=user_id, title=title, body=body, url=url))
    await db.flush()
    old = (await db.execute(
        select(Notification.id).where(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc(), Notification.id).offset(INBOX_KEEP)
    )).scalars().all()
    if old:
        await db.execute(delete(Notification).where(Notification.id.in_(old)))
    household_id = (await db.execute(
        select(HouseholdMember.household_id).where(HouseholdMember.user_id == user_id)
    )).scalars().first()
    if household_id:
        # After the caller has committed, tell open apps to refresh the bell
        try:
            asyncio.get_running_loop().call_later(1.0, live.publish, household_id, "inbox")
        except RuntimeError:
            pass


async def send_push_to_user(
    db: AsyncSession,
    user_id: str,
    title: str,
    body: str,
    url: str,
    priority: str = "normal",
    kind: str = "nesto.other",
    about: list[dict] | None = None,
) -> int:
    """Send a push notification to all subscriptions for a user.

    Also keeps it in the inbox and, where Avizo is set up, sends it there with
    ``priority`` (low, normal, high or urgent), and for the systems that listen
    there with what it is (``kind``, one of ``avizo.KINDS``) and what it is
    ``about`` (``avizo.about``). Returns the number of successful
    sends. Deletes expired (410) subscriptions automatically. Caller is
    responsible for committing the session.
    """
    await _record_in_inbox(db, user_id, title, body, url)
    avizo.notify_soon(user_id, title, body, url, priority, kind=kind, about=about)
    vapid_private_key = server_settings.vapid_private_key()
    if not vapid_private_key:
        return 0

    result = await db.execute(
        select(PushSubscription).where(PushSubscription.user_id == user_id)
    )
    subscriptions = result.scalars().all()
    if not subscriptions:
        return 0

    data = json.dumps({"title": title, "body": body, "url": url})
    vapid_claims = {
        "sub": f"mailto:{server_settings.smtp().sender or 'noreply@nesto.app'}"
    }
    sent = 0
    expired_ids = []

    for sub in subscriptions:
        subscription_info = {
            "endpoint": sub.endpoint,
            "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
        }
        try:
            await asyncio.to_thread(
                _send_push_sync,
                subscription_info,
                data,
                vapid_private_key,
                vapid_claims,
            )
            sub.last_used_at = datetime.now(timezone.utc).replace(tzinfo=None)
            sent += 1
            logger.debug("Push sent to user=%s endpoint=%.40s", user_id, sub.endpoint)
        except WebPushException as exc:
            if exc.response is not None and exc.response.status_code in (404, 410):
                logger.info("Push subscription expired for user=%s, removing", user_id)
                expired_ids.append(sub.id)
            else:
                logger.exception("Push send failed for user=%s", user_id)
        except Exception:
            logger.exception("Push send failed for user=%s", user_id)

    if expired_ids:
        await db.execute(
            delete(PushSubscription).where(PushSubscription.id.in_(expired_ids))
        )

    await db.flush()  # persist last_used_at + 410 deletes; caller commits
    return sent


async def send_push_to_users(
    db: AsyncSession,
    user_ids: list[str],
    title: str,
    body: str,
    url: str,
    priority: str = "normal",
    kind: str = "nesto.other",
    about: list[dict] | None = None,
) -> int:
    """Send push notifications to multiple users. Returns total sends."""
    total = 0
    for user_id in user_ids:
        total += await send_push_to_user(db, user_id, title, body, url, priority, kind, about)
    return total


async def notify_mentioned_users(
    mentioner_name: str,
    mentioned_user_ids: list[str],
    entity_type: str,
    entity_id: str,
    household_id: str,
) -> None:
    """Fire push notifications to mentioned users.

    Intended to be called as a FastAPI BackgroundTask — opens its own DB session.
    entity_type is 'task' or 'event'; url points to the relevant page.
    """
    if not mentioned_user_ids:
        return
    url = "/tasks" if entity_type == "task" else "/calendar"
    try:
        async with async_session() as db:
            sent = await send_push_to_users(
                db,
                mentioned_user_ids,
                title=f"{mentioner_name} mentioned you",
                body="You were mentioned in a comment",
                url=url,
                kind="comment.mention",
                about=avizo.about("reminder" if entity_type == "task" else "event", entity_id),
            )
            await db.commit()
            if sent:
                logger.info(
                    "Mention push sent to %d user(s) for %s=%s",
                    sent, entity_type, entity_id,
                )
    except Exception:
        logger.exception(
            "Failed to send mention push for %s=%s", entity_type, entity_id
        )


async def notify_household_new_notice(
    household_id: str, author_id: str, content_preview: str, notice_id: str | None = None,
) -> None:
    """Fire push notifications to all household members except the author.

    Intended to be called as a FastAPI BackgroundTask — opens its own DB session.
    """
    try:
        async with async_session() as db:
            result = await db.execute(
                select(HouseholdMember.user_id).where(
                    HouseholdMember.household_id == household_id,
                    HouseholdMember.user_id != author_id,
                )
            )
            user_ids = [row[0] for row in result.fetchall()]
            if not user_ids:
                return
            sent = await send_push_to_users(
                db,
                user_ids,
                title="New notice",
                body=f"{content_preview[:80]}{'…' if len(content_preview) > 80 else ''}",
                url="/notices",
                priority="low",
                kind="notice.new",
                about=avizo.about("notice", notice_id),
            )
            await db.commit()
            if sent:
                logger.info("Notice push sent to %d member(s) in household=%s", sent, household_id)
    except Exception:
        logger.exception("Failed to send notice push for household=%s", household_id)
