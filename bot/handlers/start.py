import logging
from telethon import TelegramClient, events

from bot.config import settings
from bot.keyboards.inline import welcome_keyboard
from bot.storage.users_db import ensure_user

logger = logging.getLogger(__name__)

WELCOME_MESSAGE = (
    "⚡ <b>ברוך הבא לבוט עמדות הטעינה של ישראל!</b>\n\n"
    "🔌 המאגר שלנו כולל כ-3,500 אתרי טעינה ברחבי הארץ — מידע מעודכן ממשרד האנרגיה, CelloCharge ומקורות נוספים.\n\n"
    "📍 <b>איך מחפשים?</b>\n"
    "• <b>טקסט:</b> שלח רחוב או שכונה ועיר מופרדים בפסיק (לדוגמה: <i>הרצל 7, חיפה</i>)\n"
    "• <b>קואורדינטות:</b> שלח קואורדינטות GPS (לדוגמה: <code>32.0853, 34.7818</code>)\n"
    "• <b>GPS:</b> שיתוף מיקום GPS, דרך סמל 📎 למטה בימין\n\n"
    "💡 <b>טיפ:</b> דרך ⚙️ <b>הגדרות</b> תוכל לסנן לפי סוג שקע, מהירות טעינה ומחיר מקסימלי."
)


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
            WELCOME_MESSAGE,
            buttons=welcome_keyboard(is_private=event.is_private),
            parse_mode="html",
        )
