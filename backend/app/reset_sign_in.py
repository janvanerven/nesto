"""Take the saved sign-in provider away: `python -m app.reset_sign_in`.

For when the provider saved in Settings is wrong and nobody can sign in to put
it right. Run it in the backend container, then restart the backend: with no
provider in effect it prints a backup code in its log again, and that code
opens the set-up page. Nothing else is touched: households, people and every
other setting stay as they are.

    docker compose -f docker-compose.prod.yml exec backend python -m app.reset_sign_in
    docker compose -f docker-compose.prod.yml restart backend
"""
import asyncio
import sys

from sqlalchemy import delete

from app.config import settings
from app.database import async_session, engine
from app.models.server_setting import ServerSetting


async def reset() -> int:
    """Remove the saved provider. Returns how many rows went (0 or 1)."""
    async with async_session() as db:
        result = await db.execute(delete(ServerSetting).where(ServerSetting.key == "sign_in"))
        await db.commit()
    return result.rowcount or 0


def main() -> int:
    async def run() -> int:
        try:
            return await reset()
        finally:
            await engine.dispose()

    removed = asyncio.run(run())
    if settings.oidc_issuer_url or settings.oidc_client_id:
        print(
            "The sign-in provider comes from the environment (OIDC_ISSUER_URL, OIDC_CLIENT_ID). "
            "Correct it there, or remove those variables, and restart the backend."
        )
    elif removed:
        print("The saved sign-in provider was removed. Restart the backend: it prints a backup code in its log.")
    else:
        print("No sign-in provider was saved. Restart the backend for a backup code in its log.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
