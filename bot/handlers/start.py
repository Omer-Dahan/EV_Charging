import logging
from pathlib import Path
from typing import Optional

from telethon import TelegramClient, events

from bot.config import settings
from bot.handlers.common import SEARCH_COORDS_HINT, SEARCH_TEXT_HINT
from bot.keyboards.inline import welcome_keyboard
from bot.services.station_search import format_approx_site_count
from bot.storage.users_db import ensure_user

logger = logging.getLogger(__name__)

_DEFAULT_DB_PATH = settings.db_path


def get_welcome_message(db_path: Optional[str] = None) -> str:
    target = db_path if isinstance(db_path, (str, Path)) else _DEFAULT_DB_PATH
    site_count = format_approx_site_count(target)
    return (
        "⚡ <b>ברוך הבא לבוט עמדות הטעינה של ישראל!</b>\n\n"
        f"🔌 המאגר שלנו כולל {site_count} אתרי טעינה ברחבי הארץ — מידע מעודכן ממשרד האנרגיה, CelloCharge ומקורות נוספים.\n\n"
        "📍 <b>איך מחפשים?</b>\n"
        f"• <b>טקסט:</b> {SEARCH_TEXT_HINT}\n"
        f"• <b>קואורדינטות:</b> {SEARCH_COORDS_HINT}\n"
        "• <b>GPS:</b> שיתוף מיקום GPS, דרך סמל 📎 למטה בימין\n\n"
        "💡 <b>טיפ:</b> דרך ⚙️ <b>הגדרות</b> תוכל לסנן לפי סוג שקע, מהירות טעינה ומחיר מקסימלי."
    )


WELCOME_MESSAGE = get_welcome_message(_DEFAULT_DB_PATH)


def register_handlers(client: TelegramClient) -> None:
    @client.on(events.NewMessage(pattern=r'^/(start|help)'))
    async def handle_start(event: events.NewMessage.Event) -> None:
        sender = None
        try:
            sender = await event.get_sender()
        except Exception:
            logger.warning("Could not fetch sender for chat_id=%s", event.chat_id, exc_info=True)

        first_name = getattr(sender, "first_name", "") or ""
        username = getattr(sender, "username", "") or ""
        if event.chat_id is not None:
            await ensure_user(event.chat_id, first_name, username, settings.users_db_path)

        await event.respond(
            get_welcome_message(settings.db_path),
            buttons=welcome_keyboard(is_private=event.is_private),
            parse_mode="html",
        )
