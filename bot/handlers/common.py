"""עזרים משותפים ל-handlers."""
import re

CANCEL_PATTERN = r"^(?:/cancel|(?:❌\s*)?ביטול$)"
CANCEL_RE = re.compile(CANCEL_PATTERN)

SEARCH_TEXT_HINT = "שלח רחוב או שכונה ועיר מופרדים בפסיק (לדוגמה: <i>הרצל 7, חיפה</i>)"
SEARCH_COORDS_HINT = "שלח קואורדינטות GPS (לדוגמה: <code>32.0853, 34.7818</code>)"


def is_cancel(text: str) -> bool:
    """מחזיר True אם ההודעה היא פקודת או כפתור ביטול."""
    return bool(CANCEL_RE.match(text))


def reset_trip_state(session) -> None:
    """מנקה את מצב הזרימה. מזהי ההודעות לא נוגעים כאן - הם מנוהלים במקום שבו
    מחליטים אם לערוך את ההודעה הקיימת או לפתוח חדשה."""
    session.trip_state = None
    session.trip_destination = None
    session.trip_origin = None
    session.trip_geocode_candidates = []
    session.trip_started_at = None
    session.trip_busy = False
