from telethon.tl.custom import Button


def location_request_keyboard(prompt: str = "📍 שתף מיקום נוכחי") -> list:
    """
    מחזיר מקלדת Reply עם כפתור שיתוף מיקום וכפתור ביטול.
    ב-Telethon מעבירים את רשימת השורות לפרמטר buttons של send_message.
    """
    return [
        [Button.request_location(prompt, resize=True, single_use=True)],
        [Button.text("❌ ביטול", resize=True, single_use=True)],
    ]

