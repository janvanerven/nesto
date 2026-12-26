import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import OperationalError

from app import errors, mcp_server
from app.config import settings
from app.database import async_session
from app.kluzo_gate import KluzoShadowMiddleware
from app.logging_config import configure_logging
from app.services import avizo, kluzo, mailer, server_settings
from app.services.live import LiveUpdatesMiddleware
from app.services.setup_session import announce_if_enabled
from app.routers import assistant, auth, birthdays, calendar_sync, comments, contacts, documents, events, households, inbox, loyalty_cards, modules, notices, push, server_settings as server_settings_router, shopping_lists, sign_in, tasks

configure_logging()
logger = logging.getLogger(__name__)

async def _digest_scheduler_loop():
    """Background loop that checks once per minute whether any digest is due.

    Dedup lives in the database (see digest_service.run_due_digests), so this
    loop holds no state and a restart cannot double-send.
    """
    while True:
        try:
            await asyncio.sleep(60)
            if not mailer.is_configured():
                continue
            from app.services.digest_service import run_due_digests
            async with async_session() as db:
                sent = await run_due_digests(db)
            if sent:
                logger.info("Digest scheduler: %d email(s) sent", sent)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Digest scheduler error")


async def _calendar_sync_loop():
    """Background loop that syncs CalDAV connections every 5 minutes."""
    sync_lock = asyncio.Lock()
    while True:
        try:
            await asyncio.sleep(300)  # 5 minutes
            if sync_lock.locked():
                logger.debug("Calendar sync: previous run still in progress, skipping")
                continue
            async with sync_lock:
                from app.services.calendar_sync_service import sync_connection
                from app.models.calendar_sync import CalendarConnection
                from sqlalchemy import select

                async with async_session() as db:
                    result = await db.execute(
                        select(CalendarConnection).where(CalendarConnection.enabled == True)
                    )
                    connections = result.scalars().all()

                for conn in connections:
                    try:
                        async with async_session() as db:
                            r = await db.execute(
                                select(CalendarConnection).where(CalendarConnection.id == conn.id)
                            )
                            fresh_conn = r.scalar_one_or_none()
                            if fresh_conn and fresh_conn.enabled:
                                await sync_connection(db, fresh_conn)
                    except Exception:
                        logger.exception("Calendar sync error for connection %s", conn.id)

        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Calendar sync scheduler error")


async def _reminder_scheduler_loop() -> None:
    """Background loop that sends task/event email reminders every 15 minutes."""
    while True:
        try:
            await asyncio.sleep(900)  # 15 minutes
            from app.services.reminder_service import run_reminders, cleanup_old_reminders
            async with async_session() as db:
                sent = await run_reminders(db)
                if sent:
                    logger.info("Reminder scheduler: %d reminder(s) sent", sent)
            # Weekly cleanup: run on Sundays only to avoid overhead
            # Requests that came with a request_id are kept for two days
            from app.services import asked
            async with async_session() as db:
                await asked.forget_old(db)
            now = datetime.now(timezone.utc)
            if now.weekday() == 6:
                async with async_session() as db:
                    await cleanup_old_reminders(db)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Reminder scheduler error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs("data", exist_ok=True)
    os.makedirs("data/thumbnail-cache", exist_ok=True)

    # Shared httpx client for Sekura proxy (and future HTTP calls)
    app.state.httpx_client = httpx.AsyncClient(
        timeout=httpx.Timeout(30.0, read=300.0),
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
    )

    try:
        async with async_session() as db:
            await server_settings.load(db)
            adopted = await server_settings.adopt_environment(db)
            if adopted:
                logger.info(
                    "Taken over from the environment and saved: %s. These can now be removed from the "
                    "environment; while they are there they win over what is set in Settings.", ", ".join(adopted),
                )
            if await server_settings.ensure_vapid_keys(db):
                logger.info("Made the keys for push notifications")
    except OperationalError:
        # A database that was never migrated (development): say so instead of a traceback
        logger.error("The database has no server_settings table yet. Run: python -m alembic upgrade head")
    if not server_settings.sign_in().ready:
        logger.warning("Single sign-on is not set up yet. Sign in with the backup code below and set it up.")
    announce_if_enabled()
    if server_settings.sekura_url():
        logger.info("Sekura integration enabled: %s", server_settings.sekura_url())

    # Not awaited: Avizo being away must not hold up the start
    avizo_task = asyncio.create_task(avizo.describe())

    digest_task = asyncio.create_task(_digest_scheduler_loop())
    sync_task = asyncio.create_task(_calendar_sync_loop())
    reminder_task = asyncio.create_task(_reminder_scheduler_loop())
    kluzo_task = asyncio.create_task(kluzo.run())
    logger.info("Digest scheduler started (household local time: daily from %02d:00, weekly Sun from %02d:00)",
                server_settings.digest_daily_hour(), server_settings.digest_weekly_hour())
    logger.info("Calendar sync scheduler started (every 5 minutes)")
    logger.info("Reminder scheduler started (every 15 minutes)")
    yield
    avizo_task.cancel()
    digest_task.cancel()
    sync_task.cancel()
    reminder_task.cancel()
    kluzo_task.cancel()
    try:
        await digest_task
    except asyncio.CancelledError:
        pass
    try:
        await sync_task
    except asyncio.CancelledError:
        pass
    try:
        await reminder_task
    except asyncio.CancelledError:
        pass
    try:
        await kluzo_task
    except asyncio.CancelledError:
        pass
    await kluzo.stop()
    await app.state.httpx_client.aclose()


app = FastAPI(
    title="Nesto",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.environment == "development" else None,
    redoc_url="/redoc" if settings.environment == "development" else None,
)

errors.install(app)
app.add_middleware(LiveUpdatesMiddleware)
app.add_middleware(KluzoShadowMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


app.include_router(auth.router)
app.include_router(events.router)
app.include_router(households.router)
app.include_router(shopping_lists.router)
app.include_router(tasks.router)
app.include_router(loyalty_cards.router)
app.include_router(birthdays.router)
app.include_router(contacts.router)
app.include_router(assistant.router)
app.include_router(notices.router)
app.include_router(comments.router)
app.include_router(push.router)
app.include_router(inbox.router)
app.include_router(server_settings_router.router)
app.include_router(sign_in.router)
app.include_router(modules.meals_router)
app.include_router(modules.expenses_router)
app.include_router(documents.router, prefix="/api")
app.include_router(calendar_sync.connections_router)
app.include_router(calendar_sync.external_events_router)
app.include_router(calendar_sync.feed_token_router)
app.include_router(calendar_sync.feed_router)


# For access tokens, and for nothing else: see mcp_server.py. Both spellings, so no redirect is ever needed.
for _path in ("/mcp", "/mcp/"):
    app.add_route(_path, mcp_server.endpoint, methods=["POST"], include_in_schema=False)


@app.get("/api/page-policy", status_code=204)
async def page_policy():
    """For the nginx in front: what the app's pages may reach right now.

    nginx asks this for every page it hands out and puts the answer in the
    Content-Security-Policy: where people sign in (the browser talks to the
    provider itself) and what may be shown in a frame (Céleste, Avizo). So a
    change on the Settings page needs no restart of anything. Only origins that
    passed clean_origin get here.
    """
    return Response(status_code=204, headers={
        "X-Connect-Src": " ".join(server_settings.connect_sources()),
        "X-Frame-Src": " ".join(server_settings.frame_sources()) or "'none'",
        "Cache-Control": "no-store",
    })


@app.get("/api/health")
async def health():
    """Liveness plus a real database round trip, so a locked or missing DB shows as unhealthy."""
    from fastapi.responses import JSONResponse
    from sqlalchemy import text

    try:
        async with async_session() as db:
            await db.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Health check: database unavailable")
        return JSONResponse({"status": "error", "database": "unavailable"}, status_code=503)
    return {"status": "ok"}
