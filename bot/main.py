import asyncio
import logging
import os
import sys
from pathlib import Path

from telethon import TelegramClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data"))
import manual_stations  # noqa: E402

from bot.config import settings
from bot.handlers import start, location, callbacks, admin, trip
from bot.handlers import settings as settings_handler
from bot.services import rate_limiter
from bot.services.bot_health import setup_error_tracker
from bot.storage.users_db import cleanup_old_trip_plans, init_users_db


def drop_stale_wal_sidecars(db_path: str) -> list[str]:
    """Remove -wal/-shm sidecars older than the main DB file (e.g. after `git pull`)."""
    if not os.path.exists(db_path):
        return []
    db_mtime_ns = os.stat(db_path).st_mtime_ns
    removed: list[str] = []
    for suffix in ("-wal", "-shm"):
        sidecar = f"{db_path}{suffix}"
        if not os.path.exists(sidecar):
            continue
        if os.stat(sidecar).st_mtime_ns < db_mtime_ns:
            try:
                os.remove(sidecar)
                removed.append(sidecar)
            except FileNotFoundError:
                pass
    if removed:
        logging.warning(
            "Removed stale WAL sidecar(s) older than %s: %s",
            db_path,
            ", ".join(os.path.basename(p) for p in removed),
        )
    return removed


async def main():
    logging.basicConfig(level=logging.DEBUG if settings.debug else logging.INFO)

    # 1. Setup error tracking for health diagnostics
    setup_error_tracker()

    # 1a. Drop stale -wal/-shm sidecars before opening the station DB (e.g. after git pull).
    try:
        drop_stale_wal_sidecars(settings.db_path)
    except Exception:
        logging.exception("Failed to clean up stale WAL sidecars")

    # 1b. A git pull replaces the station DB: bring back stations added through the bot.
    try:
        restored = manual_stations.restore(settings.db_path)
        if restored:
            logging.info("Restored %d manually added station(s) after a database update", restored)
    except Exception:
        logging.exception("Failed to restore manually added stations")

    # 2. Initialise users DB and stats tables
    await init_users_db(settings.users_db_path)

    # 2b. Drop trip plans older than 30 days so the table doesn't grow unbounded.
    #     Run once per startup rather than on a background schedule - cheap DELETE query.
    try:
        deleted = await cleanup_old_trip_plans(settings.users_db_path)
        if deleted:
            logging.info("Cleaned up %d trip plan(s) older than 30 days", deleted)
    except Exception:
        logging.exception("Failed to cleanup old trip plans on startup")

    # 3. Derive session file path from the same directory as users.db so the
    #    session is always co-located with its data, regardless of CWD.
    session_path = os.path.join(os.path.dirname(os.path.abspath(settings.users_db_path)), "bot_session")

    # 4. Create Telethon MTProto client
    client = TelegramClient(session_path, settings.api_id, settings.api_hash)

    # 5. Register rate limiting protection before all other handlers
    rate_limiter.register_handlers(client)

    # 6. Register handlers
    start.register_handlers(client)
    # trip נרשם לפני location: הפילטרים נבדקים לפי סדר הרישום, וכך הודעה שכבר לא
    # שייכת לזרימת נסיעה (זרימה שפגה) נופלת חזרה ל-handler החיפוש הרגיל.
    trip.register_handlers(client)
    location.register_handlers(client)
    settings_handler.register_handlers(client)
    callbacks.register_handlers(client)
    admin.register_handlers(client)

    # 7. Start the bot and wait for updates
    await client.start(bot_token=settings.bot_token)
    logging.info("Bot started successfully with Telethon MTProto!")
    await client.run_until_disconnected()


if __name__ == "__main__":
    asyncio.run(main())
